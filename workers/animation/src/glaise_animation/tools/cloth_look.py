"""The colours of a garment, taken from a generated 3D model of it. Runs in Blender.

The generated model is laid over the cut garment, box on box, then its base colour is read texel
by texel along the normal of the garment (a ray against a BVH) into the garment's own UVs. A
Cycles bake from selected to active gave black on a skirt: this does it by hand.
"""

from __future__ import annotations

import bpy
import numpy as np
from cloth_body import world
from mathutils import Vector
from mathutils.bvhtree import BVHTree

TEXTURE = 1024


def _import_look(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH"]
    if not meshes:
        raise ValueError("The generated model of the garment has no mesh.")
    points, triangles, uvs, colour = [], [], [], None
    offset = 0
    for o in meshes:
        mesh = o.data
        mesh.calc_loop_triangles()
        co = world(o, evaluated=False)
        loop_uv = np.empty(len(mesh.loops) * 2)
        if mesh.uv_layers.active is None:
            continue
        mesh.uv_layers.active.data.foreach_get("uv", loop_uv)
        loop_uv = loop_uv.reshape(-1, 2)
        for t in mesh.loop_triangles:
            triangles.append([offset + v for v in t.vertices])
            uvs.append([loop_uv[k] for k in t.loops])
        points.append(co)
        offset += len(co)
        if colour is None:
            colour = _base_colour(mesh)
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)
    if not points or colour is None:
        raise ValueError("The generated model of the garment has no coloured texture.")
    return np.vstack(points), np.array(triangles), np.array(uvs), colour


def _base_colour(mesh):
    for material in mesh.materials:
        if material is None or not material.use_nodes:
            continue
        for node in material.node_tree.nodes:
            if node.type != "TEX_IMAGE" or node.image is None:
                continue
            if any(link.to_socket.name == "Base Color" for link in node.outputs["Color"].links):
                width, height = node.image.size
                pixels = np.array(node.image.pixels[:], np.float32)
                return pixels.reshape(height, width, -1)[..., :4]
    return None


def paint(garment, look_path, roughness, sheen):
    """Give `garment` a material whose colour comes from the model at `look_path`."""
    target = world(garment, evaluated=False)
    points, triangles, uvs, colour = _import_look(look_path)
    # Box on box: the generated garment is centred and stretched onto the cut one.
    low, high = points.min(0), points.max(0)
    glow, ghigh = target.min(0), target.max(0)
    span = np.where(high - low > 1e-9, high - low, 1.0)
    points = glow + (points - low) / span * (ghigh - glow)
    tree = BVHTree.FromPolygons(points.tolist(), triangles.tolist())
    sh, sw = colour.shape[:2]

    mesh = garment.data
    mesh.calc_loop_triangles()
    loop_uv = np.empty(len(mesh.loops) * 2)
    mesh.uv_layers.active.data.foreach_get("uv", loop_uv)
    loop_uv = loop_uv.reshape(-1, 2)
    normals = np.array([v.normal for v in mesh.vertices])
    out = np.zeros((TEXTURE, TEXTURE, 4), np.float32)
    filled = np.zeros((TEXTURE, TEXTURE), bool)
    missed = total = 0
    for tri in mesh.loop_triangles:
        corners = loop_uv[list(tri.loops)] * TEXTURE - 0.5
        vs = list(tri.vertices)
        x0, y0 = np.floor(corners.min(0)).astype(int)
        x1, y1 = np.ceil(corners.max(0)).astype(int)
        xs, ys = np.meshgrid(
            np.arange(max(x0, 0), min(x1, TEXTURE - 1) + 1),
            np.arange(max(y0, 0), min(y1, TEXTURE - 1) + 1),
        )
        texels = np.stack([xs.ravel(), ys.ravel()], 1).astype(float)
        a, b, c = corners
        den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(den) < 1e-12:
            continue
        w0 = ((b[1] - c[1]) * (texels[:, 0] - c[0]) + (c[0] - b[0]) * (texels[:, 1] - c[1])) / den
        w1 = ((c[1] - a[1]) * (texels[:, 0] - c[0]) + (a[0] - c[0]) * (texels[:, 1] - c[1])) / den
        w2 = 1 - w0 - w1
        inside = (w0 >= -0.02) & (w1 >= -0.02) & (w2 >= -0.02)
        bary = np.stack([w0, w1, w2], 1)[inside]
        where = texels[inside].astype(int)
        positions = bary @ target[vs]
        directions = bary @ normals[vs]
        for (px, py), q, n in zip(where, positions, directions, strict=True):
            if filled[py, px]:
                continue
            total += 1
            n = Vector(n).normalized()
            q = Vector(q)
            hit, _, face, _ = tree.ray_cast(q + n * 0.04, -n, 0.12)
            if hit is None:
                hit, _, face, _ = tree.ray_cast(q - n * 0.04, n, 0.2)
            if hit is None:
                hit, _, face, _ = tree.find_nearest(q)
                missed += 1
            if hit is None:
                continue
            pa, pb, pc = (points[k] for k in triangles[face])
            e0, e1, e2 = pb - pa, pc - pa, np.array(hit) - pa
            d00, d01, d11 = e0 @ e0, e0 @ e1, e1 @ e1
            d20, d21 = e2 @ e0, e2 @ e1
            det = d00 * d11 - d01 * d01 or 1e-12
            v = (d11 * d20 - d01 * d21) / det
            w = (d00 * d21 - d01 * d20) / det
            st = (1 - v - w) * uvs[face][0] + v * uvs[face][1] + w * uvs[face][2]
            sx = int(np.clip(st[0] % 1.0 * sw, 0, sw - 1))
            sy = int(np.clip(st[1] % 1.0 * sh, 0, sh - 1))
            out[py, px] = colour[sy, sx]
            filled[py, px] = True
    for _ in range(8):  # a margin around the islands, against seams
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            shifted = np.roll(filled, (dy, dx), (0, 1))
            values = np.roll(out, (dy, dx), (0, 1))
            grow = ~filled & shifted
            out[grow] = values[grow]
            filled |= grow
    out[..., 3] = 1
    image = bpy.data.images.new("Garment colour", TEXTURE, TEXTURE)
    image.pixels.foreach_set(out.ravel())
    image.update()
    image.pack()

    material = bpy.data.materials.new("Garment")
    material.use_nodes = True
    material.use_backface_culling = False
    nodes = material.node_tree.nodes
    shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Roughness"].default_value = float(roughness)
    if "Sheen Weight" in shader.inputs:
        shader.inputs["Sheen Weight"].default_value = float(sheen)
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    material.node_tree.links.new(texture.outputs["Color"], shader.inputs["Base Color"])
    mesh.materials.clear()
    mesh.materials.append(material)
    seen = out.reshape(-1, 4)[filled.ravel(), :3]
    bright = seen[seen.max(1) >= 0.02]
    return {
        "texels": total,
        "missed_rays_pct": round(100 * missed / max(total, 1), 1),
        "mean_colour": [round(float(x), 3) for x in bright.mean(0)] if len(bright) else None,
    }
