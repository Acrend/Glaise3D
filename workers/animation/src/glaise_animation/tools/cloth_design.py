"""Version-one garment pieces, fitted in the normalized rest space of the rig."""

import math

import bmesh
import bpy
import cloth_body
import cloth_cut
import cloth_patterns
import numpy as np


def fitted(surfaces, anatomy, design, settings, col, skirt_waist=None):
    """Cut one continuous surface across the shoulders or crotch, opening the cuffs and hems."""
    rest, faces = surfaces.geometry("body")
    obj, mesh = cloth_body._voxel_body(faces, rest, "Pattern shell", 0.022)
    points = np.array([v.co[:] for v in mesh.vertices])
    normals = np.array([v.normal[:] for v in mesh.vertices])
    mask = surfaces.masks["body"]
    arm = cloth_body._nearest_weights(points, rest, surfaces.arm_share[mask, None])[:, 0] > 0.4
    # Weigh the shell before it is pushed out: at the crotch and the armpits, the eased cloth is
    # closer to the other limb than to the skin it was grown from.
    skin = one_sided(
        cloth_body._nearest_weights(points, rest, surfaces.table[mask]), points, anatomy, surfaces
    )
    x, y, z = points.T
    h = anatomy.height
    waist = skirt_waist if skirt_waist is not None else anatomy.hip_z + 0.085 * h
    neck = anatomy.head_of[anatomy.neck_and_head[0]]
    sleeve = design.get("sleeve", 0.92)
    span = np.abs(x - anatomy.centre_x)
    # Project along the arm towards the wrist. World X alone cuts across a relaxed forearm.
    reach = np.zeros(len(points))
    for shoulder in anatomy.upper_arms:
        origin = anatomy.head_of[shoulder]
        side = 1 if origin[0] >= anatomy.centre_x else -1
        ends = [
            anatomy.tail_of[n]
            for n in anatomy.arms
            if (anatomy.tail_of[n][0] - anatomy.centre_x) * side > 0
        ]
        tip = max(ends, key=lambda end: np.linalg.norm(end - origin))
        axis = tip - origin
        on_side = (x - anatomy.centre_x) * side >= 0
        reach[on_side] = (points[on_side] - origin) @ axis / max(axis @ axis, 1e-8)
    cuff = sleeve * 0.81
    hem = waist - (0.02 + 0.11 * settings["length"]) * h
    if skirt_waist is not None:
        # Keep a short overlap at the measured waist, independent of skirt length.
        hem = waist - 0.018 * h
    elif design.get("hem") == "crop":
        hem += 0.052 * h
    elif design.get("hem") == "curved":
        hem += 0.028 * h * np.clip(span / (0.105 * h), 0, 1) ** 2
    opening = cloth_cut.neckline_field(points, neck, h, design.get("neckline"))
    # A horizontal ceiling can punch separate holes through high shoulders.
    # The neckline field already opens the shell above the neck.
    bodice = np.minimum(z - hem, opening)
    bodice = np.where(arm, (cuff - reach) * h, bodice)
    leg_bottom = waist - (0.18 + 0.75 * settings["length"]) * (waist - anatomy.floor)
    trousers = np.minimum(waist - z, z - leg_bottom)
    trousers[arm] = -h
    base = design["base"]
    field = trousers if base == "pants" else bodice
    if base == "suit":
        field = np.maximum(bodice, trousers)
    if design.get("open"):
        field = np.minimum(field, np.maximum(y - neck[1], span - 0.013 * h))
    keep = field >= 0
    allowance = 0.012 + settings["ease_mm"] / 1000 + settings["layer"] * 0.006
    result = cloth_patterns.Pattern()
    coords = points + normals * (allowance + settings["fullness"] * 0.018)
    room = cloth_cut.extra_room(design, anatomy, arm, reach, cuff, z, leg_bottom)
    # Limit spread on the inseam so the legs do not cross the centre plane.
    inward = ~arm & ((x - anatomy.centre_x) * normals[:, 0] < 0)
    room[inward] = np.minimum(room[inward], np.maximum(span[inward] - allowance - 0.012, 0))
    coords[:, :2] += normals[:, :2] * room[:, None]
    coords[arm, 2] += normals[arm, 2] * room[arm]
    # Shape the trim in the same mesh so the collar, waistband and cuffs stay sewn.
    if design.get("belt"):
        band = np.clip(1 - abs(z - waist + 0.02) / 0.025, 0, 1)
        coords += normals * band[:, None] * 0.012
    if design.get("cuffs"):
        at_cuff = arm * np.clip(1 - abs((reach - cuff) * h + 0.018) / 0.025, 0, 1)
        if base in ("pants", "suit"):
            at_cuff = np.maximum(at_cuff, np.clip(1 - abs(z - leg_bottom - 0.018) / 0.025, 0, 1))
        coords += normals * at_cuff[:, None] * 0.012
    if design.get("collar") and base != "pants":
        near_neck = np.linalg.norm(points[:, :2] - neck[:2], axis=1)
        collar = (
            (~arm)
            * np.clip((z - neck[2] + 0.08) / 0.07, 0, 1)
            * np.clip((0.095 * h - near_neck) / 0.04, 0, 1)
        )
        coords[:, 2] += collar * 0.045
    for i in np.flatnonzero(keep):
        location, normal, _, _ = col.tree.find_nearest(coords[i], 0.09)
        if (
            location is not None
            and (cloth_patterns.vector(coords[i]) - location).dot(normal) < 0.008
        ):
            coords[i] = location + normal * 0.009
    result.vertices = coords.tolist()
    result.pins = np.flatnonzero(
        keep & ((z > waist - 0.035) if base == "pants" else (z > neck[2] - 0.08))
    ).tolist()
    # Fitted cloth follows the elbow and knee with a narrow anchored band at each cuff.
    result.pins += np.flatnonzero(
        keep
        & (
            (arm & (reach > cuff - 0.023))
            | ((base in ("pants", "suit")) & (z < leg_bottom + 0.023))
        )
    ).tolist()
    # For the resting fitting, the shoulders or waistband carry the garment.
    # Cuffs guide the moving clip, while the sleeves and legs hang in the fitting.
    supported = keep & (z > neck[2] - 0.08) & (~arm | (reach < 0.10))
    if base == "pants" or (base == "suit" and design.get("belt")):
        at_waist = keep & ~arm & (abs(z - waist) < 0.035)
        supported = at_waist if base == "pants" else supported | at_waist
    rest_pins = set(np.flatnonzero(supported))
    uv = np.column_stack(((x - x.min()) / max(np.ptp(x), 1e-6), (z - z.min()) / h))
    # Clip each boundary face at its interpolated zero crossing. Adjacent faces reuse
    # the same vertex so necklines and hems are continuous even on a coarse voxel grid.
    crossing = {}
    mapped_uv = uv.tolist()
    mapped_skin = list(skin)
    pinned = set(result.pins)
    for poly in mesh.polygons:
        face = []
        ring = list(poly.vertices)
        for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
            if keep[a]:
                face.append(a)
            if keep[a] != keep[b]:
                edge = tuple(sorted((a, b)))
                if edge not in crossing:
                    t = field[a] / (field[a] - field[b])
                    index = len(result.vertices)
                    crossing[edge] = index
                    result.vertices.append((coords[a] + t * (coords[b] - coords[a])).tolist())
                    mapped_uv.append((uv[a] + t * (uv[b] - uv[a])).tolist())
                    mapped_skin.append(skin[a] + t * (skin[b] - skin[a]))
                    if a in pinned or b in pinned:
                        result.pins.append(index)
                    if a in rest_pins or b in rest_pins:
                        rest_pins.add(index)
                face.append(crossing[edge])
        if len(face) >= 3:
            result.faces.append(face)
            result.uvs.append([mapped_uv[v] for v in face])
    used = sorted({v for face in result.faces for v in face})
    result.compact()
    result.rest_pins = [i for i, index in enumerate(used) if index in rest_pins]
    result.fitted_count = len(result.vertices)
    result.fitted_skin = np.array([mapped_skin[i] for i in used])
    result.skin_bones = sorted(surfaces.groups, key=surfaces.groups.get)
    bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.meshes.remove(mesh)
    if not result.faces or not result.pins:
        raise ValueError("The fitted garment has no connected fabric or anchors on this rig")
    return result


def one_sided(skin, points, anatomy, surfaces):
    """Keep a trouser leg on its own leg and a sleeve on its own arm.

    `skin` has one column per vertex group of the body. A point on one side of the body loses
    the weights of the limb on the other side, below the hips for the legs. Rows left empty
    follow the pelvis.
    """
    offset = points[:, 0] - anatomy.centre_x
    side = np.sign(offset)
    clear = np.abs(offset) > 0.01 * anatomy.height
    below_hips = points[:, 2] < anatomy.hip_z
    legs = set(anatomy.thighs) | anatomy.lower_leg
    for name, column in surfaces.groups.items():
        if name not in anatomy.head_of:
            continue
        if name in legs:
            reach = below_hips
        elif name in anatomy.arms:
            reach = np.ones(len(points), dtype=bool)
        else:
            continue
        bone_side = np.sign(anatomy.head_of[name][0] - anatomy.centre_x)
        skin[reach & clear & (side == -bone_side), column] = 0
    total = skin.sum(axis=1)
    empty = total < 1e-9
    if anatomy.pelvis in surfaces.groups:
        skin[empty, surfaces.groups[anatomy.pelvis]] = 1
        total[empty] = 1
    return skin / np.maximum(total, 1e-9)[:, None]


def panel_frame(region, anatomy):
    """Endpoints of a panel cylinder. Its vertical coordinate follows the selected limb."""
    if region == "body":
        return None
    if region == "head":
        bottom = anatomy.head_of[anatomy.neck_and_head[0]]
        top = bottom.copy()
        top[2] = anatomy.head_top
        return bottom, top
    side = 1 if region.startswith("left") else -1
    if region.endswith("leg"):
        chain = max(anatomy.legs, key=lambda leg: side * anatomy.head_of[leg[0]][0])
        return anatomy.tail_of[chain[-1]], anatomy.head_of[chain[0]]
    shoulder = max(anatomy.upper_arms, key=lambda n: side * anatomy.head_of[n][0])
    top = anatomy.head_of[shoulder]
    tip = max(
        (
            anatomy.tail_of[n]
            for n in anatomy.arms
            if (anatomy.tail_of[n][0] - anatomy.centre_x) * side > 0
        ),
        key=lambda end: np.linalg.norm(end - top),
    )
    return tip, top


def panels(col, anatomy, design, settings, surfaces):
    """Map two-dimensional panel outlines onto body sections, then join the designated edges."""
    result = cloth_patterns.Pattern()
    parts, seams = design["panels"], design.get("seams", [])
    bm = bmesh.new()
    pin = bm.verts.layers.float.new("pin")
    rigid_parts = bm.faces.layers.int.new("rigid_part")
    panel_ids = bm.faces.layers.int.new("panel_id")
    outlines = []
    frames = []
    for panel in parts:
        frames.append(panel_frame(panel.get("region", "body"), anatomy))
        outline = []
        for index, (u, v) in enumerate(panel["points"]):
            vert = bm.verts.new((u, v, 0))
            vert[pin] = float(panel.get("rigid", False) or index in panel.get("pins", []))
            outline.append(vert)
        outlines.append(outline)
        face = bm.faces.new(outline)
        face[panel_ids] = len(outlines) - 1
        face[rigid_parts] = len(outlines) if panel.get("rigid") else 0
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=4, use_grid_fill=True)
    bm.verts.index_update()
    centre = np.array([anatomy.centre_x, anatomy.head_of[anatomy.pelvis][1]])
    sections = {}
    for vert in bm.verts:
        u, v, _ = vert.co
        z = anatomy.floor + v * anatomy.height
        band = round(z / 0.008)
        if band not in sections:
            sections[band] = cloth_patterns.hull2d(col.cut(2, band * 0.008)[:, :2])
        hull = sections[band]
        theta = (u - 0.5) * math.tau
        direction = np.array([math.sin(theta), -math.cos(theta)])
        radius = (
            cloth_patterns.ray_hull(hull, centre, [direction])[0]
            if len(hull) >= 3
            else 0.16 * anatomy.height
        )
        panel_index = vert.link_faces[0][panel_ids]
        frame = frames[panel_index]
        if frame is None:
            xy = centre + direction * (radius + 0.015 + settings["ease_mm"] / 1000)
            position = (*xy, z)
        else:
            bottom, top = frame
            axis = top - bottom
            axis /= max(np.linalg.norm(axis), 1e-8)
            right = np.cross([0, 1, 0], axis)
            right /= max(np.linalg.norm(right), 1e-8)
            front = np.cross(right, axis)
            origin = bottom * (1 - v) + top * v
            band_key = (panel_index, round(v * 100))
            if band_key not in sections:
                relative = surfaces.rest - origin
                near = relative[
                    (np.abs(relative @ axis) < 0.02)
                    & (np.linalg.norm(relative, axis=1) < 0.17 * anatomy.height)
                ]
                sections[band_key] = cloth_patterns.hull2d(
                    np.column_stack((near @ right, near @ front))
                )
            section = sections[band_key]
            ray = np.array([math.sin(theta), math.cos(theta)])
            extent = (
                cloth_patterns.ray_hull(section, np.zeros(2), [ray])[0]
                if len(section) >= 3
                else 0.035
            )
            position = origin + (right * ray[0] + front * ray[1]) * (
                max(0.012, extent) + 0.012 + settings["ease_mm"] / 1000
            )
        result.vertices.append(position)
        if vert[pin] > 0.65:
            result.pins.append(vert.index)
    # Match the subdivided vertices of the two edges in opposite order. Use the same
    # mesh index on both sides so a seam carries tension across the entire edge.
    parent = list(range(len(result.vertices)))

    def root(index):
        while parent[index] != index:
            index = parent[index]
        return index

    def border(panel, edge):
        coords = parts[panel]["points"]
        a, b = np.array(coords[edge]), np.array(coords[(edge + 1) % len(coords)])
        ab = b - a
        found = []
        for vertex in bm.verts:
            if vertex.link_faces[0][panel_ids] != panel:
                continue
            delta = np.array(vertex.co[:2]) - a
            t = float(delta @ ab / (ab @ ab))
            if -1e-5 <= t <= 1.00001 and np.linalg.norm(delta - t * ab) < 1e-5:
                found.append((t, vertex.index))
        return [index for _, index in sorted(found)]

    for a, i, b, j in seams:
        for first, second in zip(border(a, i), reversed(border(b, j)), strict=True):
            left, right = root(first), root(second)
            result.vertices[left] = (np.array(result.vertices[left]) + result.vertices[right]) * 0.5
            parent[right] = left
    result.pins = [root(v) for v in result.pins]
    groups = {}
    for face in bm.faces:
        if face[rigid_parts]:
            groups.setdefault(face[rigid_parts], set()).update(root(v.index) for v in face.verts)
        result.faces.append(tuple(root(v.index) for v in face.verts))
        result.uvs.append([(v.co.x, v.co.y) for v in face.verts])
    used = sorted({v for face in result.faces for v in face})
    mapping = {old: new for new, old in enumerate(used)}
    result.compact()
    result.rigid = [sorted(mapping[v] for v in group) for group in groups.values()]
    _support_panels(result)
    bm.free()
    return result


def _support_panels(pattern):
    """Keep authored pins and support every unpinned sewn piece at its upper edge."""
    adjacent = [set() for _ in pattern.vertices]
    for face in pattern.faces:
        for a, b in zip(face, face[1:] + face[:1], strict=True):
            adjacent[a].add(b)
            adjacent[b].add(a)
    remaining = set(range(len(adjacent)))
    pinned = set(pattern.pins)
    while remaining:
        start = remaining.pop()
        piece, stack = [start], [start]
        while stack:
            for other in adjacent[stack.pop()] & remaining:
                remaining.remove(other)
                stack.append(other)
                piece.append(other)
        if pinned.isdisjoint(piece):
            high = sorted(piece, key=lambda i: (-pattern.vertices[i][2], i))
            crown = pattern.vertices[high[0]][2]
            count = min(
                max(3, len(piece) // 8), sum(pattern.vertices[i][2] >= crown - 0.012 for i in high)
            )
            pattern.pins.extend(high[: max(1, count)])


def append(target, part, follows=None):
    """Add `part` to `target`. `follows` names the slot whose bones the part hangs from."""
    offset = len(target.vertices)
    pins = list(getattr(target, "rest_pins", target.pins))
    pins.extend(offset + i for i in getattr(part, "rest_pins", part.pins))
    target.rest_pins = pins
    target.vertices.extend(part.vertices)
    target.faces.extend(tuple(offset + i for i in face) for face in part.faces)
    target.pins.extend(offset + i for i in part.pins)
    target.uvs.extend(part.uvs)
    target.rigid = getattr(target, "rigid", []) + [
        [offset + i for i in group] for group in getattr(part, "rigid", [])
    ]
    if follows:
        target.follows = getattr(target, "follows", {})
        target.follows.setdefault(follows, []).extend(range(offset, len(target.vertices)))


def build(design, col, anatomy, surfaces, settings, trunk):
    base = design["base"]
    if base == "custom":
        return panels(col, anatomy, design, settings, surfaces)
    if base in ("upper", "lower", "back", "head", "hat"):
        if base == "upper":
            mask = surfaces.masks["body"]
            # Measure the trunk without arms, but clear both shoulders before
            # sewing on optional panels. Arm weights can extend onto the chest.
            pattern = cloth_patterns.upper(
                trunk, anatomy, (surfaces.rest[mask], surfaces.arm_share[mask]), settings
            )
            for i, point in enumerate(pattern.vertices):
                hit, normal, _, _ = col.tree.find_nearest(point, 0.06)
                if hit is not None and (cloth_patterns.vector(point) - hit).dot(normal) < 0.006:
                    pattern.vertices[i] = tuple(hit + normal * 0.006)
            return pattern
        if base == "back":
            return cloth_patterns.back(col, anatomy, surfaces.geometry("body"), settings)
        return getattr(cloth_patterns, base)(col, anatomy, settings)
    skirt = cloth_patterns.lower(trunk, anatomy, settings) if base in ("dress", "coat") else None
    waist = skirt.vertices[0][2] if skirt is not None else None
    result = fitted(surfaces, anatomy, design, settings, col, waist)
    if skirt is not None:
        if design.get("open"):
            # Split the front seam from waist to hem.
            faces, uvs = [], []
            for face, uv in zip(skirt.faces, skirt.uvs, strict=True):
                pts = np.array([skirt.vertices[i] for i in face])
                if (
                    pts[:, 1].mean() < anatomy.head_of[anatomy.pelvis][1]
                    and np.min(abs(pts[:, 0] - anatomy.centre_x)) < 0.012
                ):
                    continue
                faces.append(face)
                uvs.append(uv)
            skirt.faces, skirt.uvs = faces, uvs
            skirt.compact()
        append(result, skirt, follows="lower")
    return result
