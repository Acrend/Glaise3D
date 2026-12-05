"""Convert a GLB file to FBX with Blender as a Python module. Runs in the tool's environment.

    python glb_to_fbx.py <in.glb> <out.fbx>

The textures are embedded in the FBX, and the skeleton keeps the bones the GLB has: no leaf
bones are added, so a game engine finds the same names in both files.
"""

import os
import sys

import bpy

source, target = sys.argv[1], sys.argv[2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=source)
# An image that only exists in Blender's memory is not written by the FBX exporter.
for image in bpy.data.images:
    if image.source == "FILE" and not image.packed_file:
        image.pack()
bpy.ops.export_scene.fbx(
    filepath=target,
    path_mode="COPY",
    embed_textures=True,
    add_leaf_bones=False,
    bake_anim=True,
    bake_anim_use_all_actions=False,
    bake_anim_use_nla_strips=False,
    bake_anim_simplify_factor=0.0,
    mesh_smooth_type="FACE",
)
print("FBX written:", target, flush=True)
# Blender's own shutdown can crash after the file is written: leave without it.
os._exit(0 if os.path.getsize(target) > 0 else 1)
