"""The body that clothes are fitted to and simulated on. Runs with Blender as a Python module.

Read by `cloth_run.py`, in the tool's environment, never by the worker itself.

What is here:

  load          a rigged or animated GLB in an empty scene, scaled so that the character is as
                tall as the mannequin the method was measured on (`REFERENCE_HEIGHT`): every
                distance below (ease, voxel size, collision margins) is in that frame.
  anatomy       which bones are the pelvis, the legs, the spine, the arms and the head, read from
                the shape of the skeleton alone: the names of the bones mean nothing.
  collider      A closed low-poly trunk without head or hair, or a head envelope for hoods.
                The trunk is made from the generated mesh itself: voxel
                remesh of 12 mm, without the arms nor the legs below the knee, ~1000 triangles,
                swollen by 3 mm, skinned like the body with the weights of the arms removed, then
                repaired (`collider_repair.py`). The garments are measured on it. The arms are
                left out of it because a sleeve-less garment caught between an arm and the chest
                explodes; the lower legs because no garment goes below the knee.
  arm_collider  the arms down to the fingertips (8 mm voxels), joined to that collider only to
                simulate, so that a cape or a hood does not pass through a hand.
  bone_weights  skin weights for a garment, copied from the nearest points of the collider and
                limited to the bones a garment may follow (the trunk, or the head): pins on the
                collar bones made the cloth explode.
"""

from __future__ import annotations

import math

import bmesh
import bpy
import cloth_cut
import collider_repair
import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree

# Height of the mannequin the method was tuned on, in metres. Every character is simulated at
# this size, then written back at its own: gravity and the margins of the cloth are absolute.
REFERENCE_HEIGHT = 1.537
VOXEL = 0.012
COLLIDER_TRIANGLES = 1300
COLLIDER_SWELL = 0.003
# A point of the collider leaves with the arm, the lower leg, when that much of its weight goes
# to bones of that part.
ARM_CUT = 0.2
LOWER_LEG_CUT = 0.35
# The arms, down to the fingertips, are a finer part of the collider used only while simulating:
# a point is kept with the arm from this share of arm weight, so that arm and trunk overlap.
ARM_VOXEL = 0.008
ARM_TRIANGLES = 1600
ARM_KEEP = 0.1


class NotABody(Exception):
    """The rig is not a standing character with two legs, a spine and a head."""


def world(obj, evaluated=True):
    """Positions of the vertices of `obj` in the world, after its modifiers when `evaluated`."""
    if evaluated:
        graph = bpy.context.evaluated_depsgraph_get()
        holder = obj.evaluated_get(graph)
        mesh = holder.to_mesh()
    else:
        mesh = obj.data
    co = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", co)
    if evaluated:
        holder.to_mesh_clear()
    m = np.array(obj.matrix_world)
    return co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]


def weights(obj):
    """The skin weights of `obj`: one column per vertex group, in the order of the groups."""
    names = [g.name for g in obj.vertex_groups]
    table = np.zeros((len(obj.data.vertices), len(names)))
    for v in obj.data.vertices:
        for g in v.groups:
            table[v.index, g.group] = g.weight
    return table, {name: i for i, name in enumerate(names)}


class Scene:
    """A rig in an empty scene: its armature, its body, and the scale it was brought to."""

    def __init__(self, path, keep_animation=False):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(path))
        self.armature = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
        if self.armature is None:
            raise NotABody("The file has no skeleton.")
        meshes = [
            o
            for o in bpy.data.objects
            if o.type == "MESH" and any(m.type == "ARMATURE" for m in o.modifiers)
        ]
        if not meshes:
            raise NotABody("The file has no skinned mesh.")
        self.body = max(meshes, key=lambda o: len(o.data.vertices))
        if not keep_animation and self.armature.animation_data:
            self.armature.animation_data_clear()
        # Everything hangs from one empty at the origin: scaling it scales the whole character,
        # its animation included, and setting it back to 1 restores the file's own size.
        self.root = bpy.data.objects.new("Glaise_scale", None)
        bpy.context.scene.collection.objects.link(self.root)
        for o in list(bpy.data.objects):
            if o is not self.root and o.parent is None:
                o.parent = self.root
        self.rest(True)
        low, high = self.bounds()
        height = float(high[2] - low[2])
        if height <= 0:
            raise NotABody("The body has no height.")
        self.scale = REFERENCE_HEIGHT / height
        self.root.scale = (self.scale,) * 3
        bpy.context.view_layer.update()

    def rest(self, on):
        """Put the skeleton in its rest pose (`on`), or back in its animated pose."""
        self.armature.data.pose_position = "REST" if on else "POSE"
        bpy.context.view_layer.update()

    def bounds(self):
        points = world(self.body)
        return points.min(0), points.max(0)

    def unscale(self):
        """Back to the size of the file, before it is written."""
        self.root.scale = (1.0, 1.0, 1.0)
        bpy.context.view_layer.update()


# ─── The skeleton read from its shape ────────────────────────────────────────────────────────


class Anatomy:
    """Bones by role. Built at rest; positions are in the world (scaled scene)."""

    def __init__(self, scene):
        arm = scene.armature
        bones = arm.data.bones
        m = arm.matrix_world
        self.head_of = {b.name: np.array(m @ b.head_local) for b in bones}
        self.tail_of = {b.name: np.array(m @ b.tail_local) for b in bones}
        parent = {b.name: b.parent.name if b.parent else None for b in bones}
        children = {b.name: [c.name for c in b.children] for b in bones}
        body = world(scene.body)
        centre_x = float(np.median(body[:, 0]))
        height = float(body[:, 2].max() - body[:, 2].min())
        self.floor = float(body[:, 2].min())
        self.height = height

        def up(name):
            path = []
            while name is not None:
                path.append(name)
                name = parent[name]
            return path

        def end_z(name):
            return min(self.head_of[name][2], self.tail_of[name][2])

        leaves = [b.name for b in bones if not b.children]
        left = [n for n in leaves if self.tail_of[n][0] > centre_x]
        right = [n for n in leaves if self.tail_of[n][0] < centre_x]
        if not left or not right:
            raise NotABody("No pair of legs was found in the skeleton.")
        foot_left = min(left, key=end_z)
        foot_right = min(right, key=end_z)
        low_line = self.floor + 0.2 * height
        if end_z(foot_left) > low_line or end_z(foot_right) > low_line:
            raise NotABody("The skeleton has no feet near the ground.")
        path_left, path_right = up(foot_left), up(foot_right)
        common = [n for n in path_left if n in set(path_right)]
        if not common:
            raise NotABody("The legs are not joined by a pelvis.")
        self.pelvis = common[0]
        self.legs = []
        for path in (path_left, path_right):
            below = path[: path.index(self.pelvis)][::-1]  # pelvis' child first, foot last
            if len(below) < 2:
                raise NotABody("A leg has fewer than two bones.")
            self.legs.append(below)
        self.thighs = [leg[0] for leg in self.legs]
        self.hip_z = float(np.mean([self.head_of[t][2] for t in self.thighs]))
        self.knee_z = float(np.mean([self.head_of[leg[1]][2] for leg in self.legs]))
        lower_leg = set()
        for leg in self.legs:
            lower_leg.update(self._subtree(leg[1], children))
        self.lower_leg = lower_leg
        leg_bones = set(lower_leg) | set(self.thighs)

        # The spine leads from the pelvis to the highest end of the skeleton: the top of the head.
        others = [n for n in leaves if n not in leg_bones]
        top = max(others, key=lambda n: max(self.head_of[n][2], self.tail_of[n][2]))
        top_path = up(top)
        below_pelvis = set(up(self.pelvis))
        spine = []
        for name in top_path:  # head first
            if name in below_pelvis:
                break
            spine.append(name)
        spine.reverse()  # first spine bone first, head last
        if len(spine) < 2:
            raise NotABody("The skeleton has no spine above the pelvis.")
        on_chain = set(spine) | below_pelvis | leg_bones

        # Vertex density can bias the provisional median by several centimetres.
        # Once the spine is known, use the same anatomical midline for every cut.
        centre_x = cloth_cut.spine_centre([self.head_of[n] for n in [self.pelvis, *spine]])

        # Arms: the branches of the spine that reach far to the side.
        self.arms = set()
        self.upper_arms = []
        self.collars = set()
        shoulder = None
        for index, name in enumerate(spine):
            branches = {}
            for child in children[name]:
                if child in on_chain:
                    continue
                branch = self._subtree(child, children)
                reach = max(abs(self.tail_of[n][0] - centre_x) for n in branch)
                if reach > 0.18 * height:
                    branches[child] = branch
            # Keep collar bones with the trunk so the collider retains the upper chest.
            offsets = {child: self.tail_of[child][0] - centre_x for child in branches}
            self.collars.update(cloth_cut.collar_roots(offsets, height))
            for child, branch in branches.items():
                if child in self.collars:
                    branch = branch[1:]
                self.arms.update(branch)
                self.upper_arms.extend(n for n in branch if parent[n] not in branch)
                shoulder = index
        if shoulder is None:
            raise NotABody("No arm was found on the spine.")
        self.trunk = up(self.pelvis) + spine[: shoulder + 1]
        self.neck_and_head = spine[shoulder + 1 :]
        if not self.neck_and_head:
            # The arms hang from the last bone: the head is that bone.
            self.neck_and_head = spine[-1:]
        self.head = set()
        for name in self.neck_and_head:
            self.head.add(name)
            for child in children[name]:
                if child not in on_chain:
                    self.head.update(self._subtree(child, children))
        self.spine = spine
        self.shoulder = spine[shoulder]
        self.shoulder_z = float(self.head_of[self.shoulder][2])
        self.head_top = float(body[:, 2].max())
        self.centre_x = centre_x

    @staticmethod
    def _subtree(name, children):
        found, stack = [], [name]
        while stack:
            n = stack.pop()
            found.append(n)
            stack.extend(children[n])
        return found

    def followed_by(self, slot):
        """The bones a garment of `slot` may follow: its pins move with them only."""
        if slot == "head":
            return list(self.neck_and_head)
        below = self.trunk[: self.trunk.index(self.pelvis) + 2]  # the pelvis and its parent
        if slot == "lower":
            return [*dict.fromkeys(below), *self.spine[:1]]
        # The chest: the spine up to the shoulders, and the neck when there is one.
        neck = self.neck_and_head[:1] if len(self.neck_and_head) > 1 else []
        return [self.pelvis, *self.spine[: self.spine.index(self.shoulder) + 1], *neck]

    def describe(self):
        return {
            "pelvis": self.pelvis,
            "thighs": self.thighs,
            "spine": self.spine,
            "shoulder": self.shoulder,
            "head": sorted(self.neck_and_head),
            "arm_bones": len(self.arms),
            "collars": sorted(self.collars),
            "hip_z": round(self.hip_z, 3),
            "knee_z": round(self.knee_z, 3),
            "shoulder_z": round(self.shoulder_z, 3),
        }


# ─── The collider ────────────────────────────────────────────────────────────────────────────


def _nearest_weights(points, sources, table, count=8):
    """Skin weights at `points`, by inverse distance to the `count` nearest `sources`."""
    tree = KDTree(len(sources))
    for i, p in enumerate(sources):
        tree.insert(p, i)
    tree.balance()
    out = np.zeros((len(points), table.shape[1]))
    for i, p in enumerate(points):
        total = np.zeros(table.shape[1])
        # A partial table (arm share alone, for example) need not sum to one.
        # Normalize by distance weights so small influences stay small.
        mass = 0.0
        for _, j, d in tree.find_n(p, count):
            weight = 1 / (d + 0.003)
            mass += weight
            total += table[j] * weight
        out[i] = total / max(mass, 1e-9)
    return out


class Surfaces:
    """Select the fitting geometry before voxelization can weld hair onto the shoulders."""

    def __init__(self, scene, anatomy):
        body = scene.body
        self.rest = world(body)
        self.table, self.groups = weights(body)
        self.faces = [tuple(p.vertices) for p in body.data.polygons]
        z = self.rest[:, 2]
        neck = anatomy.head_of[anatomy.neck_and_head[0]][2]
        skull = anatomy.head_of[anatomy.neck_and_head[-1]][2]
        split = (neck + skull) / 2
        # The rig may have one mesh but still contain the original assembly pieces. UV seams
        # duplicate points, so find connected components using welded positions.
        _, vertex = np.unique(self.rest.round(6), axis=0, return_inverse=True)
        parent = list(range(int(vertex.max()) + 1))

        def root(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for edge in body.data.edges:
            i, j = edge.vertices
            parent[root(vertex[i])] = root(vertex[j])
        component = np.array([root(i) for i in vertex])
        head_share = self.share(anatomy.head)
        # A separate piece mostly attached to the head follows it in its entirety, including
        # long locks weighted to the chest. The connected torso is split at the neck instead.
        count = np.bincount(component)
        high = np.bincount(component, weights=(z > split) | (head_share > 0.5))
        hair = high[component] > count[component] * 0.5
        arms = self.share(anatomy.arms)
        cranial = (arms < ARM_CUT) & ((z > split) | (head_share > 0.6))
        self.masks = {"body": ~(hair | cranial), "head": hair | cranial}
        self.arm_share = arms

    def share(self, names):
        columns = [self.groups[n] for n in names if n in self.groups]
        return self.table[:, columns].sum(1)

    def geometry(self, region):
        mask = self.masks[region]
        index = np.cumsum(mask) - 1
        faces = [tuple(index[i] for i in face) for face in self.faces if all(mask[i] for i in face)]
        if not faces:
            raise NotABody(f"The rig has no usable {region} surface.")
        return self.rest[mask], faces


def collider(scene, anatomy, surfaces, region):
    """Build and skin the collider of just the selected part at rest."""
    surface_region = "body" if region == "fitted" else region
    rest, faces = surfaces.geometry(surface_region)
    mask = surfaces.masks[surface_region]
    table, group_of = surfaces.table[mask], surfaces.groups
    bm = bmesh.new()
    if region == "head":
        voxels = bpy.data.meshes.new("Collider_head")
        obj = bpy.data.objects.new("Collider_head", voxels)
        bpy.context.scene.collection.objects.link(obj)
        for point in np.unique(rest, axis=0):
            bm.verts.new(point)
        # A hood spans the outer locks. Include detached locks and bridge the empty space
        # between them instead of allowing the cloth to catch on internal hair surfaces.
        bmesh.ops.convex_hull(bm, input=bm.verts[:])
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    else:
        obj, voxels = _voxel_body(faces, rest, "Collider_body", VOXEL)
        bm.from_mesh(voxels)
        points = np.array([v.co for v in voxels.vertices])
        at = _nearest_weights(
            points, rest, np.c_[surfaces.arm_share[mask], surfaces.share(anatomy.lower_leg)[mask]]
        )
        if region != "fitted":
            cut = (at[:, 0] > ARM_CUT) | (at[:, 1] > LOWER_LEG_CUT)
            bm.verts.ensure_lookup_table()
            bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(cut)[0]], context="VERTS")
            _keep_largest_piece(bm)
            bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(voxels)
    bm.free()
    obj.data = voxels

    # 3. Down to about a thousand triangles, then swollen by 3 mm.
    low = _reduce_and_swell(obj, 4500 if region == "fitted" else COLLIDER_TRIANGLES)

    # 4. Skinned like the body, without the arms: the flank must not follow the arm.
    co = np.array([v.co for v in low.vertices])
    skin = _nearest_weights(co, rest, table)
    for name in anatomy.arms:
        if region != "fitted" and name in group_of:
            skin[:, group_of[name]] = 0
    skin /= np.maximum(skin.sum(1, keepdims=True), 1e-9)
    for name, column in sorted(group_of.items(), key=lambda item: item[1]):
        group = obj.vertex_groups.new(name=name)
        for vi in np.nonzero(skin[:, column] > 1e-4)[0]:
            group.add([int(vi)], float(skin[vi, column]), "REPLACE")
    # 5. Repaired: a fin folded on a buttock lifted the hem of a skirt by 30 cm.
    report = collider_repair.repair(obj)
    obj.modifiers.new("Armature", "ARMATURE").object = scene.armature
    obj.hide_render = True
    obj.parent = scene.root
    obj.matrix_parent_inverse = scene.root.matrix_world.inverted()
    return obj, report


def arm_collider(scene, anatomy, surfaces, include_legs=False):
    """The arms of the body down to the fingertips, as a collider of their own, skinned to the arms.

    The body collider leaves the arms out (see `collider`), so a cape or a hood went through a
    hand or a forearm. The arms are made the same way, finer (fingers are about 15 mm thick), and
    overlap the trunk a little at the shoulder so that no gap opens there. Returns the object, or
    None when the body has no arm to speak of. `join` makes the two one collider afterwards: the
    measures of the garments are taken on the trunk alone.
    """
    rest, faces = surfaces.geometry("body")
    table, group_of = surfaces.table[surfaces.masks["body"]], surfaces.groups
    limbs = anatomy.arms | (anatomy.lower_leg if include_legs else set())
    columns = [group_of[n] for n in limbs if n in group_of]
    if not columns:
        return None
    obj, voxels = _voxel_body(faces, rest, "Collider_arms", ARM_VOXEL)
    points = np.array([v.co for v in voxels.vertices])
    share = _nearest_weights(points, rest, table)[:, columns].sum(1)
    bm = bmesh.new()
    bm.from_mesh(voxels)
    bm.verts.ensure_lookup_table()
    away = np.nonzero(share <= ARM_KEEP)[0]
    bmesh.ops.delete(bm, geom=[bm.verts[i] for i in away], context="VERTS")
    if not bm.verts:
        bm.free()
        bpy.data.objects.remove(obj, do_unlink=True)
        return None
    # Left open at the shoulder: a cap there would sit inside the trunk, facing nowhere useful.
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(voxels)
    bm.free()
    obj.data = voxels
    segments = np.array(
        [(anatomy.head_of[n], anatomy.tail_of[n]) for n in limbs if n in anatomy.head_of]
    )
    low = _reduce_and_swell(obj, ARM_TRIANGLES, outward=lambda bm: _face_away(bm, segments))
    co = np.array([v.co for v in low.vertices])
    skin = _nearest_weights(co, rest, table)
    for name, column in sorted(group_of.items(), key=lambda item: item[1]):
        group = obj.vertex_groups.new(name=name)
        for vi in np.nonzero(skin[:, column] > 1e-4)[0]:
            group.add([int(vi)], float(skin[vi, column]), "REPLACE")
    obj.modifiers.new("Armature", "ARMATURE").object = scene.armature
    obj.hide_render = True
    obj.parent = scene.root
    obj.matrix_parent_inverse = scene.root.matrix_world.inverted()
    return obj


def join(collider_obj, arms_obj):
    """Make the arms part of the one collider of the body; their vertex groups merge by name."""
    if arms_obj is None:
        return collider_obj
    with bpy.context.temp_override(
        active_object=collider_obj,
        object=collider_obj,
        selected_objects=[collider_obj, arms_obj],
        selected_editable_objects=[collider_obj, arms_obj],
    ):
        bpy.ops.object.join()
    return collider_obj


def _voxel_body(faces, rest, name, size):
    """A new object holding the body at rest, and the mesh of its voxel remesh at `size`."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(rest.tolist(), [], faces)
    # Seal the cut at the neck before the volume remesh. An open torso can voxelize
    # to a sliver inside the pelvis. Weld the glTF UV seams before filling the rim.
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
    bmesh.ops.holes_fill(bm, edges=[edge for edge in bm.edges if edge.is_boundary], sides=0)
    bmesh.ops.triangulate(bm, faces=[face for face in bm.faces if len(face.verts) > 3])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    remesh = obj.modifiers.new("Voxel", "REMESH")
    remesh.mode = "VOXEL"
    remesh.voxel_size = size
    graph = bpy.context.evaluated_depsgraph_get()
    voxels = bpy.data.meshes.new_from_object(obj.evaluated_get(graph))
    obj.modifiers.clear()
    return obj, voxels


def _face_away(bm, segments):
    """Turn every face of `bm` away from the nearest bone of `segments` (pairs of points).

    The arms cut from the body are not one closed volume where the hand touches the thigh, so
    `recalc_face_normals` cannot tell their outside; the bones inside them can.
    """
    a, b = segments[:, 0], segments[:, 1]
    ab = b - a
    length = np.maximum((ab * ab).sum(1), 1e-12)
    flip = []
    for face in bm.faces:
        c = np.array(face.calc_center_median())
        t = np.clip(((c - a) * ab).sum(1) / length, 0.0, 1.0)
        near = a + t[:, None] * ab
        nearest = near[np.argmin(((near - c) ** 2).sum(1))]
        if np.dot(np.array(face.normal), c - nearest) < 0:
            flip.append(face)
    bmesh.ops.reverse_faces(bm, faces=flip)
    bm.normal_update()


def _reduce_and_swell(obj, triangles, outward=None):
    """Decimate the mesh of `obj` to about `triangles`, then swell it by `COLLIDER_SWELL`.

    `outward(bm)` turns the faces outward when the mesh is not one closed volume.
    """
    decimate = obj.modifiers.new("Reduce", "DECIMATE")
    decimate.decimate_type = "COLLAPSE"
    decimate.ratio = min(1.0, triangles / max(1, len(obj.data.polygons)))
    graph = bpy.context.evaluated_depsgraph_get()
    low = bpy.data.meshes.new_from_object(obj.evaluated_get(graph))
    obj.modifiers.clear()
    bm = bmesh.new()
    bm.from_mesh(low)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()
    if outward:
        outward(bm)
    for v in bm.verts:
        v.co += v.normal * COLLIDER_SWELL
    bm.to_mesh(low)
    bm.free()
    obj.data = low
    return low


def _keep_largest_piece(bm):
    seen, best = set(), []
    for v in bm.verts:
        if v in seen:
            continue
        piece, stack = [], [v]
        seen.add(v)
        while stack:
            x = stack.pop()
            piece.append(x)
            for e in x.link_edges:
                y = e.other_vert(x)
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        if len(piece) > len(best):
            best = piece
    keep = set(best)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v not in keep], context="VERTS")


def bone_weights(points, collider_obj, allowed):
    """Skin weights for garment `points` (world, rest pose), on the `allowed` bones only."""
    co = world(collider_obj, evaluated=False)
    table, group_of = weights(collider_obj)
    allowed = [b for b in allowed if b in group_of]
    if not allowed:
        raise NotABody("None of the bones a garment follows is in the collider.")
    columns = table[:, [group_of[b] for b in allowed]]
    tree = KDTree(len(co))
    for i, p in enumerate(co):
        tree.insert(p, i)
    tree.balance()
    out = np.zeros((len(points), len(allowed)))
    for i, p in enumerate(points):
        total = np.zeros(len(allowed))
        for _, j, d in tree.find_n(p, 8):
            total += columns[j] / (d + 0.005)
        if total.sum() > 0:
            out[i] = total / total.sum()
        else:
            out[i, min(1, len(allowed) - 1)] = 1.0
    return out, allowed


def skin_to(obj, matrix, bones, armature):
    """Give `obj` vertex groups from `matrix` (vertices x bones) and an Armature modifier."""
    for column, name in enumerate(bones):
        group = obj.vertex_groups.get(name) or obj.vertex_groups.new(name=name)
        for vi in np.nonzero(matrix[:, column] > 1e-4)[0]:
            group.add([int(vi)], float(matrix[vi, column]), "REPLACE")
    modifier = obj.modifiers.new("Armature", "ARMATURE")
    modifier.object = armature
    return modifier


def angle_dirs(count, start=-math.pi, end=math.pi, closed=True):
    """`count` unit directions in the ground plane, from angle `start` to `end`."""
    if closed:
        a = start + (np.arange(count) + 0.5) / count * (end - start)
    else:
        a = np.linspace(start, end, count)
    return a, np.stack([np.cos(a), np.sin(a)], 1)


def vector(p):
    return Vector(tuple(float(x) for x in p))
