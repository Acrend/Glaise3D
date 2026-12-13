"""Topology shared by NeDO body queries and deformable garment batches."""

from collections import Counter


def triangles_of(objects, *, closed=False):
    """Match the vertex order used to concatenate each frame's positions."""
    triangles = []
    offset = 0
    for obj in objects:
        obj.data.calc_loop_triangles()
        faces = [tuple(tri.vertices) for tri in obj.data.loop_triangles]
        if closed:
            # Ray parity only has a defined interior on closed components.
            edges = Counter(
                (min(a, b), max(a, b))
                for face in faces
                for a, b in zip(face, face[1:] + face[:1], strict=True)
            )
            if not edges or any(count != 2 for count in edges.values()):
                raise ValueError(f"NeDO requires a closed collision volume: {obj.name}")
        triangles.extend(tuple(offset + i for i in face) for face in faces)
        offset += len(obj.data.vertices)
    return triangles
