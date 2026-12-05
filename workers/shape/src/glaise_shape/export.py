"""From what TRELLIS.2 decodes to a file a 3D program opens: a textured GLB.

TRELLIS.2 gives a raw mesh of several million triangles and a sparse volume of colours and
material values around it. An export:

1. rebuilds the surface as one clean skin and reduces it to the number of triangles asked for;
2. unfolds it into a UV layout;
3. paints the textures: for each texel, the point of the raw surface it stands for, and the value
   of the volume there;
4. writes the file.

The mesh work runs on the GPU with CuMesh (MIT), the volume is read with FlexGEMM (MIT), and the
texels are found by `rasterise.py`. TRELLIS.2's own export does the same with nvdiffrast, which
may not be used commercially (ADR 0017).

Settings that the prototype measured are kept, each with its reason beside it. Its other
refinements (hidden walls removed, normal map, the source picture projected onto the texture) are
not ported yet: see the roadmap.
"""

from __future__ import annotations

import io
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from . import glb, views
from .rasterise import interpolate, rasterise_uv, spread

# stage (a machine name), label (for people), fraction of the export done
Report = Callable[[str, str, float], None]


@dataclass(frozen=True)
class Preset:
    faces: int  # triangles in the file
    texture_size: int  # side of the square textures, in texels


# The prototype compared the first two on screen and found them indistinguishable at normal
# viewing distance, for files of 72 MB and 18 MB: both are kept, for different uses.
PRESETS = {
    "all_round": Preset(faces=500_000, texture_size=4096),
    "game": Preset(faces=60_000, texture_size=2048),
}

# TRELLIS.2 works in a cube of side 1 centred on the origin.
CUBE_LOW, CUBE_HIGH = -0.5, 0.5
# Holes with a perimeter below this (in cube sides) are closed.
HOLE_PERIMETER = 3e-2
# Loose pieces with less surface than this are removed (CuMesh's threshold, upstream's value).
CRUMB_AREA = 1e-5
# The surface is rebuilt on the grid of the generation, but never on a finer one than this. On
# a 1536 grid the rebuilding alone needed 15.8 GB of VRAM, more than the model itself, for a
# surface that is then reduced to 500,000 triangles at most; on a 1024 grid it needs 7.5 GB and
# the result lies 0.0003 cube side further from the raw surface (measured on one model). The
# colours are unaffected: they are read from the full volume.
REMESH_GRID_LIMIT = 1024
# The first reduction stops well above the target, so that the cleaning between the two
# reductions works on a mesh that still has its detail.
INTERMEDIATE_FACES = 1_500_000
# The UV layout is cut on a smoothed copy of the mesh (same triangles, grain removed): the
# prototype measured 25 % fewer charts for the same result.
UV_SMOOTHING_PASSES = 30
UV_CHARTS = {
    "threshold_cone_half_angle_rad": math.radians(90.0),
    "refine_iterations": 0,
    "global_iterations": 1,
    "smooth_strength": 1,
}


@dataclass(frozen=True)
class Exported:
    """What an export gives: the GLB file, the board of views of it, and a few facts."""

    glb: bytes
    views: bytes
    facts: dict[str, Any]


def export_glb(mesh: Any, grid_size: int, preset: Preset, report: Report) -> Exported:
    """Return the GLB file, the PNG board that shows it from several sides, and facts about it.

    `mesh` is what `Trellis2ImageTo3DPipeline.decode_latent` returns for one model: `vertices`,
    `faces`, and the volume as `coords` (voxel indices), `attrs` (values) and `layout` (which
    columns of `attrs` are the base colour, the metalness and the roughness). `grid_size` is the
    resolution of that volume (512, 1024 or 1536).
    """
    import cumesh
    import torch

    report("meshing", "Rebuilding the surface", 0.0)
    # CuMesh allocates GPU memory by itself: it cannot reuse what PyTorch keeps in its cache, and
    # ran out of memory in the prototype while PyTorch held gigabytes it no longer needed.
    torch.cuda.empty_cache()
    # A CuMesh object serves one mesh, here and below. Given a second mesh, it keeps what it
    # worked out about the first (which triangles meet at each vertex) and later reads the new
    # mesh with it: beyond the end of its memory when the new mesh is the larger one.
    raw = cumesh.CuMesh()
    raw.init(mesh.vertices.cuda(), mesh.faces.cuda())
    raw.fill_holes(max_hole_perimeter=HOLE_PERIMETER)
    raw_vertices, raw_faces = raw.read()
    del raw
    raw_surface = cumesh.cuBVH(raw_vertices, raw_faces)  # answers "nearest point of the raw mesh"

    # One closed skin, rebuilt on the grid of the generation: the raw mesh has open sheets and
    # inner walls that neither a UV layout nor a renderer handle well.
    centre = torch.zeros(3, device="cuda")
    remesh_grid = min(grid_size, REMESH_GRID_LIMIT)
    work = cumesh.CuMesh()
    work.init(
        *cumesh.remeshing.remesh_narrow_band_dc(
            raw_vertices,
            raw_faces,
            center=centre,
            scale=(remesh_grid + 3) / remesh_grid * (CUBE_HIGH - CUBE_LOW),
            resolution=remesh_grid,
            band=1,
            project_back=0,
            bvh=raw_surface,
        )
    )
    stats: dict[str, Any] = {"raw_face_count": int(raw_faces.shape[0])}

    report("meshing", "Reducing the mesh", 0.2)
    torch.cuda.empty_cache()
    work.simplify(max(preset.faces * 3, INTERMEDIATE_FACES))
    _clean(work)
    work.simplify(preset.faces)
    _clean(work)
    work.remove_unreferenced_vertices()

    report("unwrapping", "Unfolding the surface", 0.4)
    torch.cuda.empty_cache()
    real_vertices, real_faces = work.read()
    del work
    smoothed = smooth(real_vertices, real_faces, UV_SMOOTHING_PASSES)
    layout = cumesh.CuMesh()
    layout.init(smoothed, real_faces)
    unfolded, faces, uvs = layout.uv_unwrap(compute_charts_kwargs=dict(UV_CHARTS))
    del layout
    faces, uvs = faces.cuda(), uvs.cuda()
    # The layout was cut on the smoothed copy; positions and normals are those of the real mesh.
    # A vertex on a seam appears once per chart, and the unwrapping first drops the triangles
    # with no area, which renumbers the vertices: each vertex of the layout is recognised by
    # where it is on the smoothed copy.
    vertex_of = rows_in(smoothed, unfolded.cuda())
    vertices = real_vertices[vertex_of].contiguous()
    normals = vertex_normals(real_vertices, real_faces)[vertex_of]

    report("texturing", "Painting the textures", 0.6)
    torch.cuda.empty_cache()
    size = preset.texture_size
    face_map, weight_map = rasterise_uv(uvs, faces, size)
    covered = face_map >= 0
    # Each texel stands for a point of the reduced mesh. The volume is exact on the raw surface
    # only, so the colour is read at the nearest point of the raw mesh.
    on_reduced = interpolate(vertices, faces, face_map, weight_map)
    _, nearest_face, nearest_weights = raw_surface.unsigned_distance(on_reduced, return_uvw=True)
    on_raw = (
        raw_vertices[raw_faces[nearest_face.long()].long()] * nearest_weights.unsqueeze(-1)
    ).sum(dim=1)
    values = _sample_volume(mesh, grid_size, on_raw)
    del on_reduced, nearest_face, nearest_weights, on_raw, face_map, weight_map

    painted = torch.zeros((size, size, values.shape[1]), device="cuda")
    painted[covered] = values.float()
    painted = spread(painted.clamp(0, 1), covered, texels=max(4, size // 128))
    layout = mesh.layout
    base_colour = painted[..., layout["base_color"]]
    metallic = painted[..., layout["metallic"]]
    roughness = painted[..., layout["roughness"]]
    stats["uv_coverage"] = round(float(covered.float().mean()), 3)

    report("writing", "Writing the file", 0.9)
    # glTF packs roughness in green and metalness in blue; red is free (often ambient occlusion,
    # so it is left at "none").
    packed = torch.cat([torch.ones_like(roughness), roughness, metallic], dim=-1)
    positions, normals = _to_gltf_axes(vertices), _to_gltf_axes(normals)
    model = glb.Model(
        positions=positions.cpu().numpy(),
        normals=normals.cpu().numpy(),
        uvs=uvs.cpu().numpy(),
        triangles=faces.cpu().numpy(),
        base_colour_png=_png(base_colour),
        metallic_roughness_png=_png(packed),
        # The remeshed surface is closed and consistently oriented: back faces are never seen.
        double_sided=False,
    )
    stats.update(
        face_count=int(faces.shape[0]), vertex_count=int(vertices.shape[0]), texture_size=size
    )
    # The board is drawn from the very data of the file: what it shows is what was written.
    board = views.board(positions, normals, uvs, faces, base_colour)
    del painted, base_colour, metallic, roughness, packed, raw_surface
    torch.cuda.empty_cache()
    return Exported(glb=glb.encode(model), views=board, facts=stats)


def smooth(
    vertices: Any, faces: Any, passes: int, shrink: float = 0.5, inflate: float = -0.53
) -> Any:
    """Taubin smoothing: a step that smooths, then a step that swells back.

    The grain of the surface goes, the volume stays. Each step moves every vertex towards (or
    away from) the mean of its neighbours.
    """
    import torch

    faces = faces.long()
    edges = torch.cat([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    edges = torch.cat([edges, edges.flip(1)])  # both directions
    ones = torch.ones(edges.shape[0], device=vertices.device)
    degree = torch.zeros(vertices.shape[0], device=vertices.device).index_add_(0, edges[:, 0], ones)
    degree = degree.clamp(min=1).unsqueeze(1)
    for _ in range(passes):
        for step in (shrink, inflate):
            neighbours = torch.zeros_like(vertices).index_add_(
                0, edges[:, 0], vertices[edges[:, 1]]
            )
            vertices = vertices + step * (neighbours / degree - vertices)
    return vertices


def vertex_normals(vertices: Any, faces: Any) -> Any:
    """The unit normal of each vertex: the mean of the normals of its triangles, by their area.

    `vertices` is [V, 3] and `faces` [F, 3]. A vertex that no triangle with an area uses gets
    (0, 0, 0).
    """
    import torch
    import torch.nn.functional as F

    faces = faces.long()
    # In double precision: a reduced mesh has slivers whose area single precision rounds to
    # nothing, and the vertices that only they use would be left without a normal.
    a, b, c = (vertices.double()[faces[:, corner]] for corner in range(3))
    # The cross product of two edges points along the normal and is twice the area long, so
    # summing it weighs each triangle by its area and leaves out those that have none.
    by_face = torch.linalg.cross(b - a, c - a)
    summed = torch.zeros((len(vertices), 3), dtype=torch.float64, device=vertices.device)
    for corner in range(3):
        summed.index_add_(0, faces[:, corner], by_face)
    return F.normalize(summed, dim=1, eps=1e-100).to(vertices.dtype)


def rows_in(table: Any, wanted: Any) -> Any:
    """For each row of `wanted`, the index of the row of `table` that holds the same values.

    Both are [N, C] tensors. Where several rows of `table` are equal, the first one is given.
    A row of `wanted` that `table` does not hold is an error: the caller would otherwise go on
    with a mesh whose vertices are mixed up.
    """
    import torch

    # Equal rows get the same group number, whichever tensor they come from.
    _, group = torch.unique(torch.cat([table, wanted]), dim=0, return_inverse=True)
    in_table, in_wanted = group[: len(table)], group[len(table) :]
    absent = len(table)
    # There are at most as many groups as rows in all.
    first = torch.full((len(group),), absent, dtype=torch.long, device=table.device)
    first.scatter_reduce_(0, in_table, torch.arange(len(table), device=table.device), reduce="amin")
    found = first[in_wanted]
    if bool((found == absent).any()):
        missing = int((found == absent).sum())
        raise ValueError(f"{missing} of {len(wanted)} rows are not in the table")
    return found


def _clean(work: Any) -> None:
    work.remove_duplicate_faces()
    work.repair_non_manifold_edges()
    work.remove_small_connected_components(CRUMB_AREA)
    work.fill_holes(max_hole_perimeter=HOLE_PERIMETER)


def _sample_volume(mesh: Any, grid_size: int, points: Any) -> Any:
    """The values of the sparse volume at `points` ([N, 3], in the cube), trilinear: [N, C]."""
    import torch
    from flex_gemm.ops.grid_sample import grid_sample_3d

    attrs = mesh.attrs.cuda()
    coords = mesh.coords.cuda()
    channels = attrs.shape[1]
    sampled = grid_sample_3d(
        attrs,
        torch.cat([torch.zeros_like(coords[:, :1]), coords], dim=-1),  # a batch index of 0 first
        shape=torch.Size([1, channels, grid_size, grid_size, grid_size]),
        grid=((points - CUBE_LOW) * grid_size).reshape(1, -1, 3),
        mode="trilinear",
    )
    return sampled.reshape(-1, channels)


def _to_gltf_axes(vectors: Any) -> Any:
    """TRELLIS.2 has Z up; glTF has Y up and looks down -Z: (x, y, z) becomes (x, z, -y)."""
    import torch

    return torch.stack([vectors[:, 0], vectors[:, 2], -vectors[:, 1]], dim=1).contiguous()


def _png(image: Any) -> bytes:
    """[H, W, 3] floats in 0..1 to the bytes of a PNG file."""
    from PIL import Image

    pixels = (image.clamp(0, 1) * 255).round().byte().cpu().numpy()
    buffer = io.BytesIO()
    Image.fromarray(pixels, "RGB").save(buffer, format="PNG")
    return buffer.getvalue()
