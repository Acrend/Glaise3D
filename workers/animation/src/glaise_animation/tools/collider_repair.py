"""Check and repair a cloth collider: a low-poly closed mesh, skinned or not. Runs in Blender.

A cloth catches on the defects of its collider long before its own settings matter: a fin
folded back on a buttock lifted the back hem of a skirt by 30 cm, and no friction or quality
setting changed it. This finds them on the mesh at rest, without modifiers:

  folds          edges whose two faces are back to back (a fin: the cloth hooks onto it)
  non_manifold   edges with more than two faces (pinches) or none (wires)
  borders        edges with one face (a hole: the cloth falls through)
  crushed        faces of no area, or needles
  normals        edges whose two faces turn opposite ways
  intersections  faces that cross each other
  narrow_gaps    two surfaces facing each other closer than 1 cm (reported only)

and repairs what it can: doubles merged, wires and lonely vertices removed, pinched faces
removed and the holes filled, crushed faces dissolved, fins flattened (their tip brought to the
centre of its neighbours, again and again), holes filled, normals turned outwards. Skin weights
are kept; a vertex made to fill a hole takes the mean weights of its neighbours.
"""

from __future__ import annotations

import contextlib

import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree

BLOCKING = ("folds", "non_manifold", "borders", "crushed", "normals", "intersections")
FOLD = -0.3  # dot product of the normals of the two faces of an edge


# The share of the triangles a repair may remove before it is stopped.
MIN_KEPT = 0.85


def _folded(e):
    faces = e.link_faces
    return len(faces) == 2 and faces[0].normal.dot(faces[1].normal) < FOLD


def _crushed(f):
    lengths = [e.calc_length() for e in f.edges]
    area = f.calc_area()
    return area < 1e-7 or (max(lengths) > 0 and area / max(lengths) ** 2 < 0.02)


def measure(bm, narrow=0.010):
    bm.normal_update()
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    found = {
        "folds": sum(1 for e in bm.edges if _folded(e)),
        "non_manifold": sum(1 for e in bm.edges if len(e.link_faces) > 2 or not e.link_faces),
        "borders": sum(1 for e in bm.edges if len(e.link_faces) == 1),
        "crushed": sum(1 for f in bm.faces if _crushed(f)),
        "normals": sum(1 for e in bm.edges if len(e.link_faces) == 2 and not e.is_contiguous),
        "lonely": sum(1 for v in bm.verts if not v.link_faces),
    }
    tree = BVHTree.FromBMesh(bm, epsilon=0.0)
    crossing = set()
    for i, j in tree.overlap(tree):
        shared = {v.index for v in bm.faces[i].verts} & {v.index for v in bm.faces[j].verts}
        if i < j and not shared:
            crossing.update((i, j))
    found["intersections"] = len(crossing)
    gaps = 0
    for f in bm.faces:
        centre = f.calc_center_median()
        hit = tree.ray_cast(centre + f.normal * 1e-4, f.normal, narrow)
        if hit[0] is not None and hit[2] != f.index:
            gaps += 1
    found["narrow_gaps"] = gaps
    found["triangles"] = len(bm.faces)
    return found


def _fill(bm):
    borders = [e for e in bm.edges if len(e.link_faces) == 1]
    if borders:
        made = bmesh.ops.holes_fill(bm, edges=borders, sides=0)
        if made["faces"]:
            bmesh.ops.triangulate(bm, faces=made["faces"])
    borders = [e for e in bm.edges if len(e.link_faces) == 1]
    for _ in range(20):
        # A hole whose outline is not simple: a fan around the centre of the outline.
        if not borders:
            break
        loop, v = [borders[0].verts[0]], borders[0].verts[1]
        previous = borders[0]
        while v is not loop[0] and len(loop) < 200:
            loop.append(v)
            following = [e for e in v.link_edges if len(e.link_faces) == 1 and e is not previous]
            if not following:
                break
            previous = following[0]
            v = previous.other_vert(v)
        if v is not loop[0] or len(loop) < 3:
            break
        centre = bm.verts.new(sum((x.co for x in loop), Vector()) / len(loop))
        for a, b in zip(loop, loop[1:] + loop[:1], strict=True):
            with contextlib.suppress(ValueError):  # the face exists already
                bm.faces.new((b, a, centre))
        borders = [e for e in bm.edges if len(e.link_faces) == 1]


def _strip(bm):
    bmesh.ops.delete(bm, geom=[e for e in bm.edges if not e.link_faces], context="EDGES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")


def _one_pass(bm):
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
    _strip(bm)
    for _ in range(4):
        pinched = [e for e in bm.edges if len(e.link_faces) > 2]
        if not pinched:
            break
        faces = list({f for e in pinched for f in e.link_faces})
        bmesh.ops.delete(bm, geom=faces, context="FACES_ONLY")
        _strip(bm)
        _fill(bm)
    bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=bm.edges[:])
    for _ in range(12):
        bm.normal_update()
        folds = [e for e in bm.edges if _folded(e)]
        crushed = [f for f in bm.faces if _crushed(f)]
        if not folds and not crushed:
            break
        tips = set()
        for e in folds:
            for f in e.link_faces:
                tips.update(v for v in f.verts if v not in e.verts)
        for f in crushed:
            tips.update(f.verts)
        for v in sorted(tips, key=lambda x: x.index):
            around = [e.other_vert(v).co for e in v.link_edges]
            if around:
                v.co = sum(around, Vector()) / len(around)
        bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=bm.edges[:])
    for _ in range(5):
        # A fin that stays: its folded edge collapses.
        bm.normal_update()
        folds = [e for e in bm.edges if _folded(e)]
        if not folds:
            break
        bmesh.ops.collapse(bm, edges=folds, uvs=False)
        bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=bm.edges[:])
        _strip(bm)
        _fill(bm)
    _fill(bm)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def _defects(bm):
    bm.normal_update()
    edges = sum(1 for e in bm.edges if _folded(e) or len(e.link_faces) != 2 or not e.is_contiguous)
    return edges + sum(1 for f in bm.faces if _crushed(f))


def _weigh_new_vertices(bm):
    layer = bm.verts.layers.deform.active
    if layer is None:
        return 0
    filled = 0
    for _ in range(10):
        empty = [v for v in bm.verts if not v[layer]]
        if not empty:
            break
        for v in empty:
            total, count = {}, 0
            for e in v.link_edges:
                w = e.other_vert(v)[layer]
                if w:
                    count += 1
                    for g, x in w.items():
                        total[g] = total.get(g, 0.0) + x
            if count:
                for g, x in total.items():
                    v[layer][g] = x / count
                filled += 1
    return filled


def repair(obj, passes=6):
    """Repair the mesh of `obj` in place. Returns the defects before and after, and a verdict."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    before = measure(bm)
    start = len(bm.faces)
    best, best_defects = bm.copy(), _defects(bm)
    for _ in range(passes):
        _one_pass(bm)
        # A pass that cannot close what it opened eats the mesh a little more each time (seen
        # with Blender 4.0 on one body: 1300 triangles down to 431). Keep the best state that
        # still holds most of the body.
        if len(bm.faces) < MIN_KEPT * start:
            break
        defects = _defects(bm)
        if defects < best_defects:
            best.free()
            best, best_defects = bm.copy(), defects
        if defects == 0:
            break
    bm.free()
    bm = best
    weighed = _weigh_new_vertices(bm)
    after = measure(bm)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    verdict = "ok" if all(after[k] == 0 for k in BLOCKING) else "defects_left"
    return {"verdict": verdict, "before": before, "after": after, "weights_copied": weighed}
