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
             mannequin: quality 12, collision quality 5, pins following the trunk or the head.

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
import cloth_look
import cloth_patterns
import numpy as np

PATTERNS = {"upper", "lower", "back", "head"}
# A clip is written with at most this many morph targets per garment; a longer one keeps one
# frame in two (or three...) and the viewer interpolates between them.
MAX_TARGETS = 150


def progress(fraction, label):
    print(f"GLAISE_PROGRESS {fraction:.3f} {label}", flush=True)


def collider_table(obj):
    mesh = obj.data
    co = cloth_body.world(obj, evaluated=False)
    edges = np.array([e.vertices[:] for e in mesh.edges])
    triangles = np.array([p.vertices[:] for p in mesh.polygons])
    return cloth_patterns.Collider(co, edges, triangles)


def body_shares(scene, anatomy):
    body = cloth_body.world(scene.body)
    table, group_of = cloth_body.weights(scene.body)

    def share(names):
        columns = [group_of[n] for n in names if n in group_of]
        return table[:, columns].sum(1) if columns else np.zeros(len(table))

    return body, share(anatomy.arms), share(anatomy.head)


# ─── garment ─────────────────────────────────────────────────────────────────────────────────


def garment(request):
    started = time.monotonic()
    slot = request["slot"]
    settings = request["settings"]
    progress(0.02, "Reading the rig")
    scene = cloth_body.Scene(request["rig"])
    anatomy = cloth_body.Anatomy(scene)
    progress(0.08, "Building the collider")
    col_obj, repair = cloth_body.collider(scene, anatomy)
    col = collider_table(col_obj)
    progress(0.20, "Cutting the garment to the body")
    if slot == "upper":
        pattern = cloth_patterns.upper(col, anatomy, body_shares(scene, anatomy), settings)
    elif slot == "lower":
        pattern = cloth_patterns.lower(col, anatomy, settings)
    elif slot == "back":
        pattern = cloth_patterns.back(col, anatomy, settings)
    else:
        pattern = cloth_patterns.head(col, anatomy, settings)
    mesh = bpy.data.meshes.new("Garment")
    mesh.from_pydata(pattern.vertices, [], pattern.faces)
    mesh.update()
    layer = mesh.uv_layers.new(name="UVMap")
    flat = [corner for face in pattern.uvs for corner in face]
    layer.data.foreach_set("uv", np.array(flat, np.float32).ravel())
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    obj = bpy.data.objects.new(f"Garment_{slot}", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.vertex_groups.new(name="Pins").add(pattern.pins, 1.0, "REPLACE")
    clearance = col.clearance(np.array(pattern.vertices))

    progress(0.30, "Painting the garment from its model")
    look = cloth_look.paint(obj, request["look"], settings["roughness"], settings["sheen"])
    nodes = obj.data.materials[0].node_tree.nodes
    image = next(n.image for n in nodes if n.type == "TEX_IMAGE")
    image.filepath_raw = request["texture"]
    image.file_format = "PNG"
    image.save()

    progress(0.85, "Writing the garment")
    low, high = scene.bounds()
    obj["glaise_slot"] = slot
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
    kept["glaise_collider"] = repair["verdict"]
    bpy.data.libraries.write(request["garment"], {obj, kept}, fake_user=True, compress=True)
    bpy.data.objects.remove(kept, do_unlink=True)

    # The preview: the character at rest, the garment skinned to the bones it follows.
    matrix, bones = cloth_body.bone_weights(
        np.array(pattern.vertices), col_obj, anatomy.followed_by(slot)
    )
    cloth_body.skin_to(obj, matrix, bones, scene.armature)
    obj.parent = scene.root
    obj.matrix_parent_inverse = scene.root.matrix_world.inverted()
    bpy.data.objects.remove(col_obj, do_unlink=True)
    scene.rest(False)
    scene.unscale()
    _export(request["preview"], animated=False)
    return {
        "slot": slot,
        "vertices": len(pattern.vertices),
        "faces": len(pattern.faces),
        "pinned": len(pattern.pins),
        "inside_collider": int((clearance < 0).sum()),
        "clearance_mm": {
            "min": round(float(clearance.min()) * 1000, 1),
            "median": round(float(np.median(clearance)) * 1000, 1),
        },
        "measures": pattern.report,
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


def _fcurves(obj):
    """The F-curves of the action of `obj`, whether actions are layered (Blender 4.4+) or not."""
    data = obj.animation_data
    action = data.action
    if getattr(action, "layers", None) and len(action.layers):
        from bpy_extras import anim_utils

        bag = anim_utils.action_get_channelbag_for_slot(action, data.action_slot)
        return list(bag.fcurves) if bag else []
    return list(action.fcurves)


def _rest_value(path, index):
    if path.endswith("rotation_quaternion"):
        return 1.0 if index == 0 else 0.0
    if path.endswith("scale"):
        return 1.0
    if path.endswith(("location", "rotation_euler")):
        return 0.0
    return None


def _settle(armature, settle):
    """Start the clip from the rest pose: `settle` frames to reach its first pose, as many to
    hold it while the cloth comes to rest, then the clip. Returns the original action, the one
    played, the range of the clip and the number of frames before it."""
    data = armature.animation_data
    original = data.action
    working = original.copy()
    data.action = working
    start, end = (round(x) for x in original.frame_range)
    before = 2 * settle
    for curve in _fcurves(armature):
        first = curve.evaluate(start)
        for point in curve.keyframe_points:
            point.co.x += before
            point.handle_left.x += before
            point.handle_right.x += before
        rest = _rest_value(curve.data_path, curve.array_index)
        if curve.data_path.startswith("pose.bones") and rest is not None:
            curve.keyframe_points.insert(start, rest, options={"FAST"})
        curve.keyframe_points.insert(start + settle, first, options={"FAST"})
        for point in curve.keyframe_points:
            point.interpolation = "LINEAR" if point.co.x < start + before else point.interpolation
        curve.update()
    return original, working, start, end, before


def _apply_cloth(obj, settings, slot):
    cloth = obj.modifiers.new("Cloth", "CLOTH")
    s = cloth.settings
    pleated = slot == "lower" and settings.get("pleats", 0) > 0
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
    return cloth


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
    co = low + (co - was_low) / span * (high - low)
    mesh.vertices.foreach_set("co", co.ravel())
    mesh.update()
    return co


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


def simulate(request):
    started = time.monotonic()
    settle = int(request.get("settle", 16))
    progress(0.02, "Reading the clip")
    scene = cloth_body.Scene(request["animation"], keep_animation=True)
    armature = scene.armature
    if not armature.animation_data or not armature.animation_data.action:
        raise cloth_body.NotABody("The file has no clip.")
    anatomy = cloth_body.Anatomy(scene)
    progress(0.06, "Building the collider")
    low, high = scene.bounds()
    loaded = [_append_garment(path) for path in request["garments"]]
    col_obj = None
    for obj, kept in loaded:
        if col_obj is None:
            col_obj = _kept_collider(kept, scene, low, high, obj)
            if col_obj is not None:
                repair = {"verdict": kept["glaise_collider"], "after": {}}
                repair["after"]["triangles"] = len(col_obj.data.polygons)
                continue
        if kept is not None:
            bpy.data.objects.remove(kept, do_unlink=True)
    if col_obj is None:
        col_obj, repair = cloth_body.collider(scene, anatomy)
    garments = []
    for obj, _ in loaded:
        slot = obj["glaise_slot"]
        settings = json.loads(obj["glaise_settings"])
        # The garment was cut on the rig; the clip carries the same body, maybe moved.
        co = _realign(obj, low, high)
        for group in list(obj.vertex_groups):
            if group.name != "Pins":
                obj.vertex_groups.remove(group)
        matrix, bones = cloth_body.bone_weights(co, col_obj, anatomy.followed_by(slot))
        cloth_body.skin_to(obj, matrix, bones, armature)
        obj.parent = scene.root
        obj.matrix_parent_inverse = scene.root.matrix_world.inverted()
        garments.append((obj, slot, settings))

    # The garments were weighted on the trunk; the cloth collides with the arms as well.
    progress(0.08, "Adding the arms to the collider")
    cloth_body.join(col_obj, cloth_body.arm_collider(scene, anatomy))
    collision = col_obj.modifiers.new("Collision", "COLLISION")
    del collision
    col_obj.collision.thickness_outer = 0.005
    col_obj.collision.thickness_inner = 0.003
    col_obj.collision.cloth_friction = 0.5
    col_obj.collision.damping = 0.1

    original, working, start, end, before = _settle(armature, settle)
    count = end - start + 1
    last = start + before + count - 1
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = start, last
    for obj, slot, settings in garments:
        cloth = _apply_cloth(obj, settings, slot)
        cloth.point_cache.frame_start = start
        cloth.point_cache.frame_end = last
    scene.rest(False)

    step = max(1, math.ceil(count / MAX_TARGETS))
    kept = list(range(0, count, step))
    if kept[-1] != count - 1:
        kept.append(count - 1)
    frames = {id(obj): [] for obj, _, _ in garments}
    timings = []
    for frame in range(start, last + 1):
        tick = time.perf_counter()
        bpy.context.scene.frame_set(frame)
        timings.append(time.perf_counter() - tick)
        index = frame - start - before
        if index >= 0 and index in kept:
            for obj, _, _ in garments:
                frames[id(obj)].append(cloth_body.world(obj))
        if (frame - start) % 5 == 0:
            done = (frame - start + 1) / (last - start + 1)
            progress(0.10 + 0.75 * done, f"Simulating the cloth, frame {frame - start + 1}")

    progress(0.88, "Writing the clip")
    armature.animation_data.action = original
    bpy.data.actions.remove(working)
    inside = {}
    col = collider_table(col_obj)
    for obj, slot, _ in garments:
        positions = frames[id(obj)]
        inside[obj.name] = int(max((col.clearance(p[::7]) < -0.003).sum() for p in positions[-3:]))
        _to_morph_targets(obj, positions, [start + k for k in kept], scene)
        obj.name = f"Garment_{slot}"
    bpy.data.objects.remove(col_obj, do_unlink=True)
    scene.unscale()
    _export(request["output"], animated=True)
    seconds = np.array(timings)
    return {
        "garments": [slot for _, slot, _ in garments],
        "frames": count,
        "settle_frames": before,
        "morph_targets": len(kept),
        "ms_per_frame": round(float(seconds.mean()) * 1000, 1),
        "inside_collider_end": inside,
        "collider": {"verdict": repair["verdict"], "triangles": repair["after"]["triangles"]},
        "seconds": round(time.monotonic() - started, 1),
    }


def _to_morph_targets(obj, positions, frames, scene):
    """Replace the cloth of `obj` by one shape key per kept frame, keyed in turn."""
    for modifier in list(obj.modifiers):
        obj.modifiers.remove(modifier)
    for group in list(obj.vertex_groups):
        obj.vertex_groups.remove(group)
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
