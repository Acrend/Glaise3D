"""Fit a garment to a rig, or simulate garments on a clip. Runs with Blender as a Python module.

    python cloth_run.py <request.json>
    blender -b -P cloth_run.py -- <request.json>          (the same, with a Blender program)

The request names the command and its files; the answer is written where `report` says, and
the progress is printed as lines `GLAISE_PROGRESS <fraction> <label>` that the worker reads.

  garment    {rig, look, slot, settings, garment, preview, texture, report}
             Cut the garment of `slot` to the collider of `rig` at rest, colour it from the
             generated model `look`, and write it alone to `garment` (a .blend file) with a
             preview of the dressed character at rest (`preview`, GLB).
  simulate   {animation, garments, output, settle, report}
             Drape every garment of `garments` on the character of the clip `animation` with
             Blender's own cloth solver, and write the clip with the garments moving as morph
             targets to `output` (GLB). The settings are those that held on the reference
             mannequin: 12 substeps (24 for long skirts in motion), collision quality 5.

The garments are fitted to the rest pose. Before the clip starts, the skeleton goes from its
rest pose to the first pose of the clip in `settle` frames and holds it as long, so that the
cloth is not dropped onto a character already moving (a frozen start otherwise).
"""

from __future__ import annotations

import json
import math
import os
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy
import cloth_body
import cloth_design
import cloth_layers
import cloth_look
import cloth_motion
import cloth_patterns
import numpy as np
from mathutils.bvhtree import BVHTree

PATTERNS = {"upper", "lower", "back", "head"}
# A clip is written with at most this many morph targets per garment; a longer one keeps one
# frame in two (or three...) and the viewer interpolates between them.
MAX_TARGETS = 150
CUT_SHAPE = "Unloaded cut"
REST_FIT_FRAMES = 96
REST_FIT_LABEL = "Settling the garment under gravity"


def _cut_shape(obj):
    keys = obj.data.shape_keys
    return keys.key_blocks.get(CUT_SHAPE) if keys else None


def _shoulder_supported(obj):
    # The first version stored the rest shape only for a simple strappy top.
    return obj.get("glaise_shoulder_supported", _cut_shape(obj) is not None)


def progress(fraction, label):
    print(f"GLAISE_PROGRESS {fraction:.3f} {label}", flush=True)


def collider_table(obj, evaluated=False):
    mesh = obj.data
    co = cloth_body.world(obj, evaluated=evaluated)
    edges = np.array([e.vertices[:] for e in mesh.edges])
    triangles = np.array([p.vertices[:] for p in mesh.polygons])
    return cloth_patterns.Collider(co, edges, triangles)


def rigid_weights(obj, matrix):
    for group in obj.vertex_groups:
        if group.name.startswith("RigidPanel_"):
            indices = [
                v.index for v in obj.data.vertices if any(g.group == group.index for g in v.groups)
            ]
            if indices:
                bone = matrix[indices].sum(axis=0).argmax()
                matrix[indices] = 0
                matrix[indices, bone] = 1


SKIN = "Skin:"


def save_fitted_skin(obj, pattern):
    """Keep the weights of a fitted cut in the garment file, under names the armature ignores."""
    for column, name in enumerate(pattern.skin_bones):
        rows = np.flatnonzero(pattern.fitted_skin[:, column] > 1e-4)
        if len(rows):
            group = obj.vertex_groups.new(name=SKIN + name)
            for i in rows:
                group.add([int(i)], float(pattern.fitted_skin[i, column]), "REPLACE")


def use_fitted_skin(obj, matrix, bones):
    """Replace the nearest-body weights of the fitted part by those saved when it was cut."""
    saved = {g.index: g.name[len(SKIN) :] for g in obj.vertex_groups if g.name.startswith(SKIN)}
    count = obj.get("glaise_fitted_count", 0)
    if not saved or not count:
        return
    column = {name: k for k, name in enumerate(bones)}
    rows = np.zeros((count, len(bones)))
    for vertex in obj.data.vertices[:count]:
        for g in vertex.groups:
            name = saved.get(g.group)
            if name in column:
                rows[vertex.index, column[name]] = g.weight
    total = rows.sum(axis=1)
    known = total > 1e-6
    fitted = matrix[:count]
    fitted[known] = rows[known] / total[known, None]


def shoulder_skin(obj, matrix, bones, points, surfaces, anatomy):
    """Make the strap supports follow the shoulder skin as the arms move."""
    if not _shoulder_supported(obj):
        return matrix, bones
    pins = obj.vertex_groups["Pins"].index
    support = [v.index for v in obj.data.vertices if any(g.group == pins for g in v.groups)]
    if not support:
        return matrix, bones
    allowed = [name for name in anatomy.head_of if name in surfaces.groups]
    mask = surfaces.masks["body"]
    columns = [surfaces.groups[name] for name in allowed]
    skin = cloth_body._nearest_weights(
        points[support], surfaces.rest[mask], surfaces.table[mask][:, columns]
    )
    extended = list(dict.fromkeys([*bones, *allowed]))
    column = {name: i for i, name in enumerate(extended)}
    weights = np.zeros((len(matrix), len(extended)))
    weights[:, [column[name] for name in bones]] = matrix
    total = skin.sum(axis=1)
    known = total > 1e-6
    held = np.array(support)[known]
    weights[held] = 0
    weights[np.ix_(held, [column[name] for name in allowed])] = skin[known] / total[known, None]
    return weights, extended


FOLLOWS = "Follows:"


def save_parts(obj, pattern):
    """Name the pieces that hang from one part of the body, such as the skirt of a coat."""
    for slot, rows in getattr(pattern, "follows", {}).items():
        obj.vertex_groups.new(name=FOLLOWS + slot).add(list(rows), 1.0, "REPLACE")


def use_part_bones(obj, matrix, bones, co, body, anatomy):
    """A skirt hangs from the hips and a hood from the head, whatever bones lie nearest.

    Weighted to the nearest bones, the long skirt of a coat followed the legs and was thrown up
    by each step.
    """
    column = {name: k for k, name in enumerate(bones)}
    for group in obj.vertex_groups:
        if not group.name.startswith(FOLLOWS):
            continue
        rows = [v.index for v in obj.data.vertices if any(g.group == group.index for g in v.groups)]
        if not rows:
            continue
        slot = group.name[len(FOLLOWS) :]
        part, kept = cloth_body.bone_weights(co[rows], body, anatomy.followed_by(slot))
        matrix[rows] = 0
        for k, name in enumerate(kept):
            if name in column:
                matrix[rows, column[name]] = part[:, k]


def region_of(slot):
    return "head" if slot in ("head", "hat") else "body"


def _clip_collider_region(obj):
    # A shoulder-supported top needs one continuous surface across the shoulders and arms.
    if _shoulder_supported(obj):
        return "fitted"
    return obj.get("glaise_region", region_of(obj["glaise_slot"]))


def garment(request):
    started = time.monotonic()
    slot = request["slot"]
    settings = request["settings"]
    progress(0.02, "Reading the rig")
    scene = cloth_body.Scene(request["rig"])
    anatomy = cloth_body.Anatomy(scene)
    progress(0.08, "Building the collider")
    surfaces = cloth_body.Surfaces(scene, anatomy)
    design = settings.get("pattern")
    region = region_of(slot)
    cut = design or {"base": slot}
    if cut["base"] in ("upper", "shirt", "pants", "suit", "coat", "dress") or any(
        p.get("region", "body") not in ("head", "body") for p in cut.get("panels", [])
    ):
        region = "fitted"
    col_obj, repair = cloth_body.collider(scene, anatomy, surfaces, region)
    col = collider_table(col_obj)
    progress(0.20, "Cutting the garment to the body")
    head_collider = None
    trunk = col
    if cut["base"] in ("upper", "coat", "dress"):
        torso, _ = cloth_body.collider(scene, anatomy, surfaces, "body")
        trunk = collider_table(torso)
        bpy.data.objects.remove(torso, do_unlink=True)
    pattern = cloth_design.build(cut, col, anatomy, surfaces, settings, trunk)
    if cut.get("panels") and cut["base"] != "custom":
        cloth_design.append(pattern, cloth_design.panels(col, anatomy, cut, settings, surfaces))
    if cut.get("hood"):
        head_collider, _ = cloth_body.collider(scene, anatomy, surfaces, "head")
        cloth_design.append(
            pattern,
            cloth_patterns.head(collider_table(head_collider), anatomy, settings),
            follows="head",
        )
    mesh = bpy.data.meshes.new("Garment")
    mesh.from_pydata(pattern.vertices, [], pattern.faces)
    mesh.update()
    layer = mesh.uv_layers.new(name="UVMap")
    flat = [corner for face in pattern.uvs for corner in face]
    layer.data.foreach_set("uv", np.array(flat, np.float32).ravel())
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    obj = bpy.data.objects.new(f"Garment_{slot}", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj["glaise_shoulder_supported"] = pattern.shoulder_supported and not (
        design and (design.get("panels") or design.get("hood"))
    )
    pins = obj.vertex_groups.new(name="Pins")
    pins.add(pattern.pins, 1.0, "REPLACE")
    for index, indices in enumerate(getattr(pattern, "rigid", [])):
        obj.vertex_groups.new(name=f"RigidPanel_{index}").add(indices, 1, "REPLACE")
    if hasattr(pattern, "fitted_count"):
        obj["glaise_fitted_count"] = pattern.fitted_count
        save_fitted_skin(obj, pattern)
    save_parts(obj, pattern)
    if design and request["look"]:
        # Pack islands for the complete garment after assembling its pieces. The fitted front
        # and back need distinct texels, as do an attached hood and the fabric underneath.
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(island_margin=0.012)
        bpy.ops.object.mode_set(mode="OBJECT")

    progress(0.30, "Painting the garment from its model")
    if request["look"]:
        look = cloth_look.paint(obj, request["look"], settings["roughness"], settings["sheen"])
        nodes = obj.data.materials[0].node_tree.nodes
        image = next(n.image for n in nodes if n.type == "TEX_IMAGE")
    else:
        material = bpy.data.materials.new("Pattern preview")
        material.diffuse_color = (0.25, 0.48, 0.67, 1)
        obj.data.materials.append(material)
        image = bpy.data.images.new("Pattern preview", 1, 1)
        image.pixels[:] = material.diffuse_color[:]
        look = {"preview": True}
    image.filepath_raw = request["texture"]
    image.file_format = "PNG"
    image.save()

    progress(0.70, REST_FIT_LABEL)
    temporary = []
    contact = [(col_obj, slice(None))]
    if head_collider is not None:
        temporary.append(head_collider)
        # The hood encloses the hair. The coat can sit underneath the hair at its collar.
        contact.append((head_collider, pattern.follows["head"]))
    if slot == "head" or (slot in ("lower", "back") and region == "body"):
        extra, _ = cloth_body.collider(scene, anatomy, surfaces, "fitted")
        temporary.append(extra)
        if slot == "head":
            contact.append((extra, slice(None)))
        else:
            contact[0] = (extra, slice(None))
    fitted_points, rest_fit = _fit_at_rest(
        obj,
        contact,
        settings,
        slot,
        getattr(pattern, "rest_pins", None) or pattern.pins,
        getattr(pattern, "rigid", []),
    )
    clearance = np.full(len(fitted_points), np.inf)
    for body, rows in contact:
        local = collider_table(body).clearance(fitted_points[rows])
        clearance[rows] = np.minimum(clearance[rows], local)
    for collider in temporary:
        bpy.data.objects.remove(collider, do_unlink=True)

    progress(0.85, "Writing the garment")
    low, high = scene.bounds()
    obj["glaise_slot"] = slot
    obj["glaise_region"] = region
    obj["glaise_settings"] = json.dumps(settings)
    obj["glaise_body_low"] = [float(x) for x in low]
    obj["glaise_body_high"] = [float(x) for x in high]
    # The repaired collider of the rig travels with the garment: the clip carries the same body,
    # and a repair made again on another export of it did not always succeed (Blender 4.0).
    kept = col_obj.copy()
    kept.data = col_obj.data.copy()
    kept.modifiers.clear()
    kept.parent = None
    kept.name = "Glaise_collider"
    kept["glaise_region"] = region
    kept["glaise_collider"] = repair["verdict"]
    bpy.data.libraries.write(request["garment"], {obj, kept}, fake_user=True, compress=True)
    bpy.data.objects.remove(kept, do_unlink=True)

    # The preview: the character at rest, the garment skinned to the bones it follows.
    matrix, bones = cloth_body.bone_weights(
        fitted_points,
        scene.body if design else col_obj,
        list(anatomy.head_of) if design else anatomy.followed_by(slot),
    )
    use_fitted_skin(obj, matrix, bones)
    use_part_bones(obj, matrix, bones, np.array(pattern.vertices), scene.body, anatomy)
    matrix, bones = shoulder_skin(obj, matrix, bones, fitted_points, surfaces, anatomy)
    rigid_weights(obj, matrix)
    cloth_body.skin_to(obj, matrix, bones, scene.armature)
    obj.parent = scene.root
    obj.matrix_parent_inverse = scene.root.matrix_world.inverted()
    bpy.data.objects.remove(col_obj, do_unlink=True)
    scene.rest(False)
    scene.unscale()
    _clear_cut_shape(obj)
    _export(request["preview"], animated=False)
    return {
        "slot": slot,
        "vertices": len(pattern.vertices),
        "faces": len(pattern.faces),
        "triangles": sum(len(face) - 2 for face in pattern.faces),
        "pinned": len(pattern.pins),
        "inside_collider": int((clearance < 0).sum()),
        "clearance_mm": {
            "min": round(float(clearance.min()) * 1000, 1),
            "median": round(float(np.median(clearance)) * 1000, 1),
        },
        "measures": pattern.report,
        "rest_fit": rest_fit,
        "anatomy": anatomy.describe(),
        "collider": {
            "verdict": repair["verdict"],
            "triangles": repair["after"]["triangles"],
            "repaired": {k: repair["before"][k] for k in cloth_body.collider_repair.BLOCKING},
            "narrow_gaps": repair["after"]["narrow_gaps"],
        },
        "look": look,
        "seconds": round(time.monotonic() - started, 1),
    }


# ─── simulate ────────────────────────────────────────────────────────────────────────────────


def _apply_cloth(obj, settings, slot, fitting=False):
    cloth = obj.modifiers.new("Cloth", "CLOTH")
    s = cloth.settings
    base = settings.get("pattern", {}).get("base", slot)
    cut = _cut_shape(obj)
    pleated = settings.get("pleats", 0) > 0 and (
        slot == "lower" or (base in ("dress", "coat") and (fitting or cut is not None))
    )
    stiff = settings["stiffness"] - 0.5
    s.quality = 12
    s.mass = 0.3 * 3 ** (2 * (settings["weight"] - 0.5))
    s.air_damping = 0.5
    s.tension_stiffness = s.compression_stiffness = 40.0 * 2 ** (2 * stiff)
    s.shear_stiffness = 20.0 * 2 ** (2 * stiff)
    # Heat-set pleats are stiff in bending; a plain fabric is not.
    s.bending_stiffness = (5.0 if pleated else 0.5) * 10 ** (2 * stiff)
    s.tension_damping = s.compression_damping = s.shear_damping = 15.0
    s.bending_damping = 1.0
    s.vertex_group_mass = "Pins"
    s.pin_stiffness = 2.0
    c = cloth.collision_settings
    c.use_collision = True
    c.distance_min = 0.004
    c.collision_quality = 5
    c.use_self_collision = False
    if cut is not None:
        s.rest_shape_key = cut
    if _shoulder_supported(obj):
        # A woven top keeps its shape across the side seams and narrow straps.
        s.bending_stiffness *= 8
        c.distance_min = 0.002
        c.use_self_collision = True
        c.self_distance_min = 0.003
    return cloth


def _body_contact(collider):
    collider.modifiers.new("Collision", "COLLISION")
    collider.collision.thickness_outer = 0.005
    collider.collision.thickness_inner = 0.003
    collider.collision.cloth_friction = 0.5
    collider.collision.damping = 0.1


def _fit_at_rest(obj, colliders, settings, slot, support, rigid):
    """Settle a cut before export and keep its unloaded lengths for the clip solver."""
    initial = cloth_body.world(obj, evaluated=False)
    support = sorted(set(support))
    if len(support) == len(initial):
        # A rigid hat seats as a whole; fully anchored custom panels keep their mounts.
        if settings.get("pattern", {}).get("base") == "hat":
            head = collider_table(colliders[0][0]).tree
            hits = [head.ray_cast(point, (0, 0, -1), 0.15)[3] for point in initial]
            drop = min((distance for distance in hits if distance is not None), default=0.0)
            initial[:, 2] -= max(0.0, drop - 0.007)
            _set_rest(obj, initial)
        return initial, {"frames": 0, "settled": True, "rigid": True, "supports": len(initial)}
    scene = bpy.context.scene
    scene.render.fps = 24
    scene.gravity = (0, 0, -9.81)
    scene.frame_start, scene.frame_end = 1, REST_FIT_FRAMES
    group = bpy.data.collections.new("Fitting contact")
    scene.collection.children.link(group)
    for collider, _ in colliders:
        group.objects.link(collider)
        _body_contact(collider)
    anchors = obj.vertex_groups.new(name="Rest fitting supports")
    anchors.add(support, 1.0, "REPLACE")
    cloth = _apply_cloth(obj, settings, slot, fitting=True)
    cloth.settings.vertex_group_mass = anchors.name
    # Air damping shortens the fitting pass without adding a pull towards the body.
    cloth.settings.air_damping = 4.0
    cloth.collision_settings.use_self_collision = True
    cloth.collision_settings.self_distance_min = 0.003
    cloth.collision_settings.collection = group
    cloth.point_cache.frame_start, cloth.point_cache.frame_end = 1, REST_FIT_FRAMES
    points = initial
    quiet = 0
    for frame in range(1, REST_FIT_FRAMES + 1):
        scene.frame_set(frame)
        fitted = cloth_body.world(obj)
        step = np.linalg.norm(fitted - points, axis=1).max()
        quiet = quiet + 1 if step < 0.00025 else 0
        points = fitted
        if frame % 12 == 0:
            progress(0.70 + 0.14 * frame / REST_FIT_FRAMES, REST_FIT_LABEL)
        if frame >= 24 and quiet >= 5:
            break
    obj.modifiers.remove(cloth)
    obj.vertex_groups.remove(anchors)
    bpy.data.collections.remove(group)
    scene.frame_set(1)
    if not np.isfinite(points).all():
        raise ValueError("The rest fitting produced invalid vertex positions.")
    count = obj.get("glaise_fitted_count", 0)
    if count:
        points[:count] = cloth_layers.release_fold(
            initial[:count], points[:count], [e.vertices[:] for e in obj.data.edges]
        )
    # Remove shallow crossings left by the solver at edges, without changing rigid panels.
    flexible = np.ones(len(points), dtype=bool)
    for panel in rigid:
        flexible[panel] = False
    vertices = np.arange(len(points))
    for collider, rows in colliders:
        indices = vertices[rows]
        indices = indices[flexible[indices]]
        corrected = points[indices]
        _push_out(corrected, collider_table(collider))
        points[indices] = corrected
    _set_rest(obj, points)
    obj.shape_key_add(name="Basis", from_mix=False)
    cut = obj.shape_key_add(name=CUT_SHAPE, from_mix=False)
    cut.data.foreach_set("co", initial.ravel())
    return points, {
        "frames": frame,
        "settled": quiet >= 5,
        "last_step_mm": round(float(step) * 1000, 2),
        "supports": len(support),
    }


def _clear_cut_shape(obj):
    if _cut_shape(obj) is not None:
        obj.shape_key_clear()


def _append_garment(path):
    """The garment of a `.blend`, linked to the scene, and the collider it was cut on, if kept."""
    with bpy.data.libraries.load(str(path), link=False) as (source, target):
        target.objects = list(source.objects)
    loaded = [o for o in target.objects if o is not None]
    found = [o for o in loaded if "glaise_slot" in o]
    if not found:
        raise ValueError(f"No garment in {Path(path).name}.")
    obj = found[0]
    bpy.context.scene.collection.objects.link(obj)
    collider = next((o for o in loaded if "glaise_collider" in o), None)
    return obj, collider


def _realign(obj, low, high):
    """Move a mesh made on the rig onto the body of the clip: the same body, maybe moved."""
    mesh = obj.data
    co = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    was_low = np.array(obj["glaise_body_low"])
    was_high = np.array(obj["glaise_body_high"])
    span = np.where(was_high - was_low > 1e-6, was_high - was_low, 1.0)
    scale = (high - low) / span
    aligned = low + (co - was_low) * scale
    _set_rest(obj, aligned, cut_scale=scale)
    # Older saved fittings can already have an upturned hem. Recover from the
    # unloaded shape before fitting the layers, keeping that shape unchanged.
    count = obj.get("glaise_fitted_count", 0)
    if count and (cut := _cut_shape(obj)) is not None:
        original = np.empty_like(co)
        cut.data.foreach_get("co", original.ravel())
        aligned[:count] = cloth_layers.release_fold(
            original[:count], aligned[:count], [e.vertices[:] for e in mesh.edges]
        )
        mesh.shape_keys.reference_key.data.foreach_set("co", aligned.ravel())
        mesh.vertices.foreach_set("co", aligned.ravel())
        mesh.update()
    return aligned


def _kept_collider(kept, scene, low, high, garment):
    """The collider cut with a garment, skinned to the clip, or None when it does not fit it."""
    bones = {b.name for b in scene.armature.data.bones}
    if kept is None or not {g.name for g in kept.vertex_groups} <= bones:
        return None
    kept["glaise_body_low"] = garment["glaise_body_low"]
    kept["glaise_body_high"] = garment["glaise_body_high"]
    _realign(kept, low, high)
    bpy.context.scene.collection.objects.link(kept)
    kept.modifiers.new("Armature", "ARMATURE").object = scene.armature
    kept.hide_render = True
    kept.parent = scene.root
    kept.matrix_parent_inverse = scene.root.matrix_world.inverted()
    return kept


def _fit_over_skirt(top, skirt, start, release):
    """Give the rest pattern enough circumference to fall over the waistband and pleats."""
    shell = collider_table(skirt)
    points = cloth_body.world(top, evaluated=False)
    low, high = shell.points[:, 2].min(), shell.points[:, 2].max()
    centre = (shell.points[:, :2].min(axis=0) + shell.points[:, :2].max(axis=0)) / 2
    step = cloth_patterns.RING
    for band in np.unique(np.floor(points[:, 2] / step).astype(int)):
        z = (band + 0.5) * step
        if z < low - step or z > high + 0.04:
            continue
        sample = np.clip(z, low + 0.0001, high - 0.0001)
        hull = cloth_patterns.hull2d(shell.cut(2, sample)[:, :2])
        if len(hull) < 3:
            continue
        indices = np.flatnonzero(np.floor(points[:, 2] / step) == band)
        delta = points[indices, :2] - centre
        radius = np.linalg.norm(delta, axis=1)
        directions = delta / np.maximum(radius[:, None], 1e-8)
        outside = cloth_patterns.ray_hull(hull, centre, directions) + 0.014
        fade = 1 - cloth_patterns.smoothstep((points[indices, 2] - high) / 0.04)
        points[indices, :2] += directions * (fade * np.maximum(outside - radius, 0))[:, None]
    _set_rest(top, points)
    moved = (points[:, 2] >= low) & (points[:, 2] < high + 0.03)
    weight = 0.68 * cloth_patterns.smoothstep((high + 0.03 - points[:, 2]) / 0.05)
    _guide_over(top, moved, weight, start, release)


def _set_rest(obj, points, cut_scale=1.0):
    """Write world `points` back as the rest shape of `obj`, which is also its pin goal."""
    inverse = np.array(obj.matrix_world.inverted())
    local = (points @ inverse[:3, :3].T + inverse[:3, 3]).ravel()
    mesh = obj.data
    if (cut := _cut_shape(obj)) is not None:
        basis = mesh.shape_keys.reference_key
        previous = np.empty(len(local))
        original = np.empty(len(local))
        basis.data.foreach_get("co", previous)
        cut.data.foreach_get("co", original)
        delta = (original - previous).reshape(-1, 3) * cut_scale
        cut.data.foreach_set("co", local + delta.ravel())
        basis.data.foreach_set("co", local)
    mesh.vertices.foreach_set("co", local)
    obj.data.update()


def _lay_over(outer, inner, body, gap=cloth_patterns.LAYER_GAP):
    """Fit the outer rest mesh against the actual lower panel, including loose hems."""
    lower = cloth_body.world(inner, evaluated=False)
    shell = BVHTree.FromPolygons(lower.tolist(), [p.vertices[:] for p in inner.data.polygons])
    original = cloth_body.world(outer, evaluated=False)
    base = json.loads(inner["glaise_settings"]).get("pattern", {}).get("base", inner["glaise_slot"])
    edges = [e.vertices[:] for e in outer.data.edges]
    if base == "lower" and outer["glaise_slot"] == "upper":
        # A fitted hem spans several pleats. Leave clearance for their peaks
        # between the vertices sampled by the radial casts.
        gap = max(gap, 0.012)
    points = cloth_layers.fit(original, edges, lower, shell, body.tree, base == "lower", gap)
    moved = np.linalg.norm(points - original, axis=1) > 1e-6
    if moved.any():
        _set_rest(outer, points)
    return moved


def _push_out(positions, shell):
    """Keep local cloth crossings outside a repaired body surface."""
    for i, point in enumerate(positions):
        hit, normal, _, _ = shell.tree.find_nearest(point, 0.025)
        if hit is not None and (cloth_patterns.vector(point) - hit).dot(normal) < 0:
            positions[i] = hit + normal * 0.002


def _guide_over(obj, moved, weight, start, release):
    """Hold the moved points on their laid-over shape while the cloth settles.

    A weaker spring during playback lets the garment ride up and recover towards that shape.
    """
    pins = obj.vertex_groups["Pins"]
    guide = obj.vertex_groups.get("Layer fitting") or obj.vertex_groups.new(name="Layer fitting")
    for i in np.flatnonzero(moved & (weight > 0)):
        vertex = obj.data.vertices[int(i)]
        if any(g.group == pins.index and g.weight >= 1 for g in vertex.groups):
            continue
        guide.add([int(i)], float(weight[i]), "ADD")
    if any(m.type == "VERTEX_WEIGHT_MIX" for m in obj.modifiers):
        return
    blend = obj.modifiers.new("Elastic recovery of the laid-over shape", "VERTEX_WEIGHT_MIX")
    blend.vertex_group_a = pins.name
    blend.vertex_group_b = guide.name
    blend.mix_set = "B"
    blend.mix_mode = "MAX"
    blend.driver_add(
        "mask_constant"
    ).driver.expression = (
        f"0.55 + 0.45 * min(1, max(0, ({release} - frame) / {max(1, release - start)}))"
    )


def _clear_pleats(obj, points, edges, free, skirt, lower):
    """Clear moving pleats even when a peak falls between two hem vertices."""
    # Keep the exported diagonals when a moving quad twists.
    surface = BVHTree.FromPolygons(
        lower.tolist(), [p.vertices[:] for p in skirt.data.loop_triangles], all_triangles=True
    )
    clear = cloth_layers.fit(points, edges, lower, surface, None, True, 0.006)
    points[free] = clear[free]
    faces = [p.vertices[:] for p in obj.data.loop_triangles]
    centre = (lower.max(axis=0) + lower.min(axis=0)) / 2
    axis = points - centre
    axis[:, 2] = 0
    axis /= np.maximum(np.linalg.norm(axis, axis=1, keepdims=True), 1e-8)
    src, dst = np.concatenate((edges, edges[:, ::-1])).T
    # Spread the local correction into neighbouring fabric to avoid spikes.
    for _ in range(8):
        hits = BVHTree.FromPolygons(points.tolist(), faces, all_triangles=True).overlap(surface)
        if not hits:
            break
        offset = np.zeros(len(points))
        for face, _ in hits:
            offset[list(faces[face])] = 0.006
        for _ in range(6):
            np.maximum.at(offset, dst, offset[src] * 0.7)
        points[free] += axis[free] * offset[free, None]


def _motion_guides(obj, settings, matrix, bones, anatomy):
    """Rebuild soft pins at playback time, including on previously saved cuts."""
    count = obj.get("glaise_fitted_count", 0)
    guided = np.zeros(len(obj.data.vertices), dtype=bool)
    if not count:
        return guided
    pins = obj.vertex_groups["Pins"]
    weights = np.zeros(count)
    for vertex in obj.data.vertices[:count]:
        for group in vertex.groups:
            if group.group == pins.index:
                weights[vertex.index] = group.weight
    guided[:count] = cloth_motion.motion_guides(
        settings.get("pattern", {}).get("base"), matrix[:count], bones, anatomy.arms, weights
    )
    old = np.flatnonzero((weights > 0) & (weights <= 0.5))
    if old.size:
        pins.remove(old.tolist())
    if guided.any():
        pins.add(np.flatnonzero(guided).tolist(), 0.32, "REPLACE")
    return guided


def simulate(request):
    started = time.monotonic()
    settle = int(request.get("settle", 16))
    progress(0.02, "Reading the clip")
    method = request.get("method", "blender")
    rest_preview = request.get("rest_preview", False)
    scene = cloth_body.Scene(request["animation"], keep_animation=not rest_preview)
    armature = scene.armature
    if not rest_preview and (not armature.animation_data or not armature.animation_data.action):
        raise cloth_body.NotABody("The file has no clip.")
    anatomy = cloth_body.Anatomy(scene)
    progress(0.06, "Building the collider")
    low, high = scene.bounds()
    loaded = [_append_garment(path) for path in request["garments"]]
    surfaces = cloth_body.Surfaces(scene, anatomy)
    colliders, reports = {}, {}
    for obj, kept in loaded:
        region = obj.get("glaise_region", region_of(obj["glaise_slot"]))
        if kept is None:
            continue
        if region not in colliders and kept.get("glaise_region") == region:
            collider = _kept_collider(kept, scene, low, high, obj)
            if collider is not None:
                colliders[region] = collider
                reports[region] = {
                    "verdict": kept["glaise_collider"],
                    "triangles": len(kept.data.polygons),
                }
                continue
        bpy.data.objects.remove(kept, do_unlink=True)
    has_hood = any(
        json.loads(obj["glaise_settings"]).get("pattern", {}).get("hood") for obj, _ in loaded
    )
    for region in {
        "body",
        *(["head"] if has_hood else []),
        *(["fitted"] if method == "nedo" else []),
        *(_clip_collider_region(obj) for obj, _ in loaded),
    }:
        if region not in colliders:
            collider, repair = cloth_body.collider(scene, anatomy, surfaces, region)
            colliders[region] = collider
            reports[region] = {
                "verdict": repair["verdict"],
                "triangles": repair["after"]["triangles"],
            }
    garments = []
    guides = {}
    for obj, _ in loaded:
        slot = obj["glaise_slot"]
        settings = json.loads(obj["glaise_settings"])
        # The garment was cut on the rig; the clip carries the same body, maybe moved.
        co = _realign(obj, low, high)
        for group in list(obj.vertex_groups):
            if group.name != "Pins" and not group.name.startswith(("RigidPanel_", SKIN, FOLLOWS)):
                obj.vertex_groups.remove(group)
        matrix, bones = cloth_body.bone_weights(
            co,
            scene.body if settings.get("pattern") else colliders[region_of(slot)],
            list(anatomy.head_of) if settings.get("pattern") else anatomy.followed_by(slot),
        )
        use_fitted_skin(obj, matrix, bones)
        guides[id(obj)] = _motion_guides(obj, settings, matrix, bones, anatomy)
        use_part_bones(obj, matrix, bones, co, scene.body, anatomy)
        matrix, bones = shoulder_skin(obj, matrix, bones, co, surfaces, anatomy)
        rigid_weights(obj, matrix)
        cloth_body.skin_to(obj, matrix, bones, armature)
        obj.parent = scene.root
        obj.matrix_parent_inverse = scene.root.matrix_world.inverted()
        garments.append((obj, slot, settings))

    collections = {}
    if method == "blender":
        # The garments were weighted on the trunk; the cloth collides with the arms as well.
        progress(0.08, "Adding the arms to the collider")
        cloth_body.join(
            colliders["body"],
            cloth_body.arm_collider(
                scene, anatomy, surfaces, include_legs=any(s.get("pattern") for _, _, s in garments)
            ),
        )
        for region, collider in colliders.items():
            group = bpy.data.collections.new(f"Cloth collisions {region}")
            bpy.context.scene.collection.children.link(group)
            group.objects.link(collider)
            if region == "head":
                group.objects.link(colliders["body"])
            collections[region] = group
            _body_contact(collider)

    if rest_preview:
        start, end, before = 1, 73, 2 * settle
        if method == "blender":
            bpy.ops.object.effector_add(type="WIND", rotation=(0, math.radians(78), 0))
            breeze = bpy.context.object
            for frame in range(start, end + before + 1):
                breeze.field.strength = 100 + 65 * math.sin(
                    (frame - before - start) * math.tau / 48
                )
                breeze.field.keyframe_insert(data_path="strength", frame=frame)
    else:
        original, working, start, end, before = cloth_motion.settle_clip(armature, settle)
    count = end - start + 1
    last = start + before + count - 1
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = start, last

    # Start with the innermost garments so outer pieces can be laid over them.
    def layer_of(item):
        _, slot, settings = item
        return settings.get("layer", cloth_patterns.SLOT_LAYER[slot])

    ordered = sorted(
        garments, key=lambda item: (layer_of(item), cloth_patterns.SLOT_LAYER[item[1]])
    )
    body_shell = collider_table(colliders["fitted" if method == "nedo" else "body"])
    solver = None
    if method == "nedo":
        # NeDO captures CUDA graphs using a memory pool incompatible with UniMate's allocator.
        os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:False"
        # The container mounts /tmp with noexec. Triton loads its compiled helper from cache.
        os.environ["TRITON_CACHE_DIR"] = "/models/nedo/triton"
        import cloth_nedo

        net = cloth_nedo.network()
        render = bpy.context.scene.render
    laid_over = {}
    references = {}
    under_skirts = {}
    for index, item in enumerate(ordered):
        obj, slot, settings = item
        earlier = ordered[:index]
        below = [other for other in earlier if layer_of(other) < layer_of(item)]
        skirts = [
            surface
            for surface, other_slot, other_settings in below
            if other_settings.get("pattern", {}).get("base", other_slot) == "lower"
        ]
        if skirts and settings.get("pattern", {}).get("base") == "shirt":
            pins = obj.vertex_groups["Pins"].index
            free = np.array([all(g.group != pins for g in v.groups) for v in obj.data.vertices])
            edges = np.array([e.vertices[:] for e in obj.data.edges])
            under_skirts[id(obj)] = (skirts, edges, free)
        if slot == "upper" and not settings.get("pattern"):
            for skirt in skirts:
                _fit_over_skirt(obj, skirt, start, start + before // 2)
        for surface, _, _ in below:
            moved = _lay_over(obj, surface, body_shell)
            key = f"Garment_{slot}"
            laid_over[key] = laid_over.get(key, 0) + int(moved.sum())
        guided = guides[id(obj)]
        if guided.any():
            reference = obj.copy()
            reference.name = "Fitted rest surface"
            bpy.context.scene.collection.objects.link(reference)
            references[id(obj)] = (reference, guided)
        if method == "nedo":
            continue
        region = _clip_collider_region(obj)
        group = collections[region].copy()
        bpy.context.scene.collection.children.link(group)
        if settings.get("pattern", {}).get("hood") and region != "head":
            group.objects.link(colliders["head"])
        for surface, _, _ in earlier:
            group.objects.link(surface)
        cloth = _apply_cloth(obj, settings, slot)
        # A swinging shin can cross the contact margin in one solver step. Only
        # skirts reaching below the knee need finer steps during a moving clip.
        base = settings.get("pattern", {}).get("base", slot)
        if (
            not rest_preview
            and base in ("lower", "dress", "coat")
            and cloth_body.world(obj, evaluated=False)[:, 2].min() < anatomy.knee_z
        ):
            cloth.settings.quality = 24
        if (slot == "upper" and skirts) or base in (
            "shirt",
            "pants",
            "suit",
            "coat",
            "dress",
        ):
            cloth.collision_settings.use_self_collision = True
            cloth.collision_settings.self_distance_min = 0.003
        cloth.collision_settings.collection = group
        cloth.point_cache.frame_start = start
        cloth.point_cache.frame_end = last
        if obj != ordered[-1][0]:
            obj.modifiers.new("Outer garment contact", "COLLISION")
            obj.collision.thickness_outer = 0.003
            obj.collision.thickness_inner = 0.003
            obj.collision.use_culling = False
            if slot == "lower":
                obj.collision.cloth_friction = 0.5
    if method == "nedo":
        # NeDO signs distances by ray parity. Only closed volumes belong in the body
        # query. Blender's cut-off limbs and open cloth panels produce false interiors.
        volumes = [colliders["fitted"]]
        if "head" in colliders:
            volumes.append(colliders["head"])
        solver = cloth_nedo.Outfit(ordered, volumes, net, render.fps / render.fps_base, guides)
    scene.rest(rest_preview)

    step = max(1, math.ceil(count / MAX_TARGETS))
    kept = list(range(0, count, step))
    if kept[-1] != count - 1:
        kept.append(count - 1)
    frames = {id(obj): [] for obj, _, _ in garments}
    inside = {}
    timings = []
    for frame in range(start, last + 1):
        tick = time.perf_counter()
        bpy.context.scene.frame_set(frame)
        index = frame - start - before
        simulated = {}
        if solver:
            # Remove global travel from both the contact mesh and the moving pins.
            # Keep vertical motion and rotations, and restore travel on every export frame.
            hip = armature.matrix_world @ armature.pose.bones[anatomy.pelvis].head
            travel = np.array(hip) - anatomy.head_of[anatomy.pelvis]
            travel[2] = 0
            simulated = solver.advance(index if rest_preview else None, travel)
        timings.append(time.perf_counter() - tick)
        if index >= 0 and index in kept:
            fitted_shell = (
                collider_table(colliders["fitted"], evaluated=True)
                if "fitted" in colliders
                else None
            )
            for obj, _, _ in ordered:
                positions = simulated[id(obj)] if solver else cloth_body.world(obj)
                if id(obj) in references:
                    reference, guided = references[id(obj)]
                    fitted = cloth_body.world(reference)[guided]
                    positions[guided] = cloth_motion.fitted_positions(positions[guided], fitted)
                region = _clip_collider_region(obj)
                if solver and region != "head":
                    region = "fitted"
                if region == "fitted" and fitted_shell is not None:
                    _push_out(positions, fitted_shell)
                if id(obj) in under_skirts:
                    skirts, edges, free = under_skirts[id(obj)]
                    for skirt in skirts:
                        _clear_pleats(obj, positions, edges, free, skirt, frames[id(skirt)][-1])
                    if fitted_shell is not None:
                        _push_out(positions, fitted_shell)
                # Measure the last exported frames against the body in the same pose.
                # A walking clip can end metres away from the rest collider.
                if index >= kept[-3:][0]:
                    shell = (
                        fitted_shell
                        if region == "fitted"
                        else collider_table(colliders[region], evaluated=True)
                    )
                    crossings = int((shell.clearance(positions[::7]) < -0.003).sum())
                    inside[obj.name] = max(inside.get(obj.name, 0), crossings)
                frames[id(obj)].append(positions)
        if (frame - start) % 5 == 0:
            done = (frame - start + 1) / (last - start + 1)
            progress(0.10 + 0.75 * done, f"Simulating the cloth, frame {frame - start + 1}")

    progress(0.88, "Writing the clip")
    if rest_preview:
        if method == "blender":
            bpy.data.objects.remove(breeze, do_unlink=True)
    else:
        armature.animation_data.action = original
        bpy.data.actions.remove(working)
    for reference, _ in references.values():
        bpy.data.objects.remove(reference, do_unlink=True)
    for obj, slot, _ in garments:
        positions = frames[id(obj)]
        _to_morph_targets(obj, positions, [start + k for k in kept], scene)
        obj.name = f"Garment_{slot}"
    for collider in colliders.values():
        bpy.data.objects.remove(collider, do_unlink=True)
    scene.unscale()
    _export(request["output"], animated=True)
    seconds = np.array(timings)
    return {
        "method": method,
        "garments": [slot for _, slot, _ in garments],
        "frames": count,
        "settle_frames": before,
        "morph_targets": len(kept),
        "ms_per_frame": round(float(seconds.mean()) * 1000, 1),
        "inside_collider_end": inside,
        "laid_over": laid_over,
        "collider": reports["fitted" if solver else "body"],
        "colliders": reports,
        "seconds": round(time.monotonic() - started, 1),
    }


def _to_morph_targets(obj, positions, frames, scene):
    """Replace the cloth of `obj` by one shape key per kept frame, keyed in turn."""
    for modifier in list(obj.modifiers):
        if modifier.type == "VERTEX_WEIGHT_MIX":
            modifier.driver_remove("mask_constant")
        obj.modifiers.remove(modifier)
    for group in list(obj.vertex_groups):
        obj.vertex_groups.remove(group)
    _clear_cut_shape(obj)
    # The keys are in the frame of the object, whose parent is the scaling empty.
    inverse = np.array(obj.matrix_world.inverted())

    def local(p):
        return p @ inverse[:3, :3].T + inverse[:3, 3]

    mesh = obj.data
    mesh.vertices.foreach_set("co", local(positions[0]).ravel())
    mesh.update()
    obj.shape_key_add(name="Basis", from_mix=False)
    keys = []
    for k, p in enumerate(positions):
        key = obj.shape_key_add(name=f"f{k:04d}", from_mix=False)
        key.data.foreach_set("co", local(p).ravel())
        keys.append(key)
    for k, key in enumerate(keys):
        for frame, value in (
            (frames[k - 1] if k else None, 0.0),
            (frames[k], 1.0),
            (frames[k + 1] if k + 1 < len(frames) else None, 0.0),
        ):
            if frame is None:
                continue
            key.value = value
            key.keyframe_insert("value", frame=frame)
        key.value = 0.0
    del scene


def _export(path, animated):
    bpy.ops.object.select_all(action="SELECT")
    options = {
        "filepath": str(path),
        "export_format": "GLB",
        "use_selection": True,
        "export_apply": False,
        "export_skins": True,
        "export_morph": True,
        "export_morph_normal": True,
        "export_animations": animated,
    }
    if animated:
        options.update(export_force_sampling=True, export_morph_animation=True)
        mode = bpy.ops.export_scene.gltf.get_rna_type().properties.get("export_animation_mode")
        if mode is not None:
            options["export_animation_mode"] = "ACTIVE_ACTIONS"
    bpy.ops.export_scene.gltf(**options)


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    request = json.loads(Path(argv[0]).read_text())
    report = {}
    code = 0
    try:
        if request["command"] == "garment":
            if request["slot"] not in PATTERNS:
                raise ValueError(f"unknown slot {request['slot']!r}")
            report = {"ok": True, **garment(request)}
        elif request["command"] == "simulate":
            report = {"ok": True, **simulate(request)}
        else:
            raise ValueError(f"unknown command {request['command']!r}")
    except cloth_body.NotABody as error:
        report = {"ok": False, "kind": "not_a_body", "message": str(error)}
        code = 3
    except Exception as error:
        traceback.print_exc()
        report = {"ok": False, "kind": "internal", "message": str(error)}
        code = 1
    Path(request["report"]).write_text(json.dumps(report, indent=2))
    sys.stdout.flush()
    # Blender's own shutdown can crash after the files are written: leave without it.
    os._exit(code)


if __name__ == "__main__":
    main()
