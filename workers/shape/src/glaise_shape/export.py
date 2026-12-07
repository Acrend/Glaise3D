"""From what TRELLIS.2 decodes to a file a 3D program opens: a textured GLB.

TRELLIS.2 gives a raw mesh of several million triangles and a sparse volume of colours and
material values around it. An export:

1. rebuilds the surface as one clean skin and reduces it towards the requested triangle count;
2. drops the walls no camera can see (`hidden.py`), the loose pieces, and on request closes the
   openings that are left;
3. unfolds it into a UV layout;
4. paints the textures from the raw surface's material volume and the intermediate mesh's normals;
5. lays the cut-out source picture over the colours where it sees the surface well
   (`reproject.py`), before anything turns the model, so that the camera is fitted in the axes
   TRELLIS.2 built the model in;
6. straightens the model and writes the file.

The mesh work runs on the GPU with CuMesh (MIT), the volume is read with FlexGEMM (MIT), and the
texels are found by `rasterise.py`. TRELLIS.2's own export does the same with nvdiffrast, which
may not be used commercially (ADR 0017).

Settings that the prototype measured are kept, each with its reason beside it.
"""

from __future__ import annotations

import io
import math
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from . import glb, hidden, normal_map, reproject, views
from .decimate import decimate
from .rasterise import interpolate, rasterise_uv, spread
from .straighten import straighten_mesh

# stage (a machine name), label (for people), fraction of the export done
Report = Callable[[str, str, float], None]


@dataclass(frozen=True)
class Preset:
    faces: int  # triangles in the file
    texture_size: int  # side of the square textures, in texels
    normal_map: bool = True
    straighten: bool = True
    reproject: bool = True
    # Fine settings, all neutral by default (the prototype's "advanced" options).
    smoothing: int = 0  # Taubin passes on the mesh: removes the grain of the voxels
    sharpness: float = 0.0  # strength of the unsharp mask on the base colour
    crisp_metal: bool = False  # push an undecided metal map to metal or not metal
    # Cleaning. The first two are the prototype's defaults; the third is what a rig asks for.
    remove_hidden_walls: bool = True  # drop the triangles no camera around the model can see
    loose_pieces: float = 0.001  # loose pieces below this share of the surface are removed
    close_openings: bool = False  # fill every opening the cleaning leaves, whatever its size


# The prototype compared the first two on screen and found them indistinguishable at normal
# viewing distance, for files of 72 MB and 18 MB: both are kept, for different uses.
PRESETS = {
    "all_round": Preset(faces=500_000, texture_size=4096),
    "game": Preset(faces=60_000, texture_size=2048),
}
# The prototype needed a separate quadric reducer for budgets below the game preset.
LOW_POLY_LIMIT = PRESETS["game"].faces

# TRELLIS.2 works in a cube of side 1 centred on the origin.
CUBE_LOW, CUBE_HIGH = -0.5, 0.5
# Holes with a perimeter below this (in cube sides) are closed.
HOLE_PERIMETER = 3e-2
# Loose pieces with less surface than this are always removed, in squared cube sides (CuMesh's
# threshold, upstream's value): dust. `Preset.loose_pieces` then removes larger crumbs.
CRUMB_AREA = 1e-5
# "Any opening": CuMesh fills the holes whose perimeter is below this. The prototype's 4.0 cube
# sides left a long rim unfilled (the hem of a skirt, a concave cut).
ANY_PERIMETER = math.inf
# Filling a hole can leave an edge shared by more than two triangles, and repairing that edge
# can open a smaller hole: the prototype went round three times.
CLOSING_ROUNDS = 3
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


def export_glb(
    mesh: Any, grid_size: int, preset: Preset, report: Report, cut_out: Any = None
) -> Exported:
    """Return the GLB file, the PNG board that shows it from several sides, and facts about it.

    `mesh` is what `Trellis2ImageTo3DPipeline.decode_latent` returns for one model: `vertices`,
    `faces`, and the volume as `coords` (voxel indices), `attrs` (values) and `layout` (which
    columns of `attrs` are the base colour, the metalness and the roughness). `grid_size` is the
    resolution of that volume (512, 1024 or 1536). `cut_out` is the RGBA picture the model was
    made from, cut out and cropped on its subject (a Pillow image), or None when it is unknown.

    The same mesh and settings give the same file, byte for byte: see `same_result_every_run`.
    """
    with same_result_every_run():
        return _export_glb(mesh, grid_size, preset, report, cut_out)


@contextmanager
def same_result_every_run() -> Iterator[None]:
    """Run PyTorch's deterministic kernels for the time of the block.

    An export repeated with the same settings must give the same file: to compare two exports
    that differ by one setting, and to test outputs. Several steps add floats in an order the GPU
    chooses (`index_add_` in `smooth` and `vertex_normals`, with atomic additions): each run
    rounds differently, and the UV layout cut on the smoothed mesh changes. PyTorch has an
    ordered version of these kernels, a little slower, which it uses only when asked. Kernels
    without one keep running and log a warning (`warn_only`), instead of failing the export.
    CuMesh, which sums floats in the same way, is patched in the image (shape.Dockerfile).

    What this does not cover is the latent's decoding: FlexGEMM tunes its kernels once per process
    and may pick another tile after a restart, which changes the decoded mesh (ADR 0046).
    """
    import torch

    before = torch.are_deterministic_algorithms_enabled()
    warn_only = torch.is_deterministic_algorithms_warn_only_enabled()
    torch.use_deterministic_algorithms(True, warn_only=True)
    try:
        yield
    finally:
        torch.use_deterministic_algorithms(before, warn_only=warn_only)


def _export_glb(
    mesh: Any, grid_size: int, preset: Preset, report: Report, cut_out: Any
) -> Exported:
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
    centre = raw_vertices.new_zeros(3)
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
    stats: dict[str, Any] = {
        "raw_face_count": int(raw_faces.shape[0]),
        "requested_face_count": preset.faces,
    }

    report("meshing", "Reducing the mesh", 0.2)
    torch.cuda.empty_cache()
    work.simplify(max(preset.faces * 3, INTERMEDIATE_FACES))
    _clean(work)
    if preset.smoothing > 0:
        # Before the reference of the normal map is taken, so that the grain leaves both. A new
        # CuMesh: the vertices change, and one object serves one mesh.
        grainy_vertices, grainy_faces = work.read()
        work = cumesh.CuMesh()
        work.init(smooth(grainy_vertices, grainy_faces, preset.smoothing), grainy_faces)
        del grainy_vertices, grainy_faces
    if preset.remove_hidden_walls:
        report("meshing", "Removing the hidden walls", 0.25)
        torch.cuda.empty_cache()
        work, stats["hidden_face_count"] = _without_hidden_walls(work)
    # Measured now, on a mesh that still has its detail and has lost its hidden walls: a crumb
    # is small beside what is seen of the model.
    crumb_area = max(CRUMB_AREA, preset.loose_pieces * _surface_area(*work.read()))
    reference = None
    if preset.normal_map:
        # The raw mesh has voxel facets. The cleaned intermediate retains the detail without them.
        ref_vertices, ref_faces = work.read()
        reference = normal_map.Reference(
            faces=ref_faces,
            normals=vertex_normals(ref_vertices, ref_faces),
            surface=cumesh.cuBVH(ref_vertices, ref_faces),
        )

    report("meshing", "Reducing the mesh", 0.3)
    low_poly = preset.faces < LOW_POLY_LIMIT
    if low_poly:
        _clean(work, crumb_area)
        work.simplify(max(150_000, 10 * preset.faces))
        _clean(work, crumb_area)
        points, triangles, overlap = decimate(*work.read(), preset.faces)
        stats["decimation_silhouette_iou"] = round(overlap, 3)
        # Start a new CuMesh so the previous geometry's adjacency cannot be reused.
        work = cumesh.CuMesh()
        work.init(points, triangles)
        del points, triangles
    else:
        _clean(work, crumb_area)
        work.simplify(preset.faces)
        _clean(work, crumb_area)
    if preset.close_openings:
        # What is seen of the model stays as it is; only the openings are filled (a wrist, a
        # collar, the underside of a skirt): skin weights leak through them, and a printer needs
        # a volume.
        before = int(work.num_faces)
        for _ in range(CLOSING_ROUNDS):
            work.fill_holes(max_hole_perimeter=ANY_PERIMETER)
            work.repair_non_manifold_edges()
        # CuMesh winds each new triangle by the order of its vertex numbers, not like the
        # surface around it: a viewer that draws one side only would lose half of a cap. Each
        # piece takes the orientation of its first triangle, which belongs to the surface (the
        # caps come after it).
        work.unify_face_orientations()
        stats["closing_face_count"] = int(work.num_faces) - before
    work.remove_unreferenced_vertices()

    report("unwrapping", "Unfolding the surface", 0.4)
    torch.cuda.empty_cache()
    real_vertices, real_faces = work.read()
    del work
    # Smoothing a sparse mesh moves its vertices far enough to distort the layout.
    smoothed = real_vertices if low_poly else smooth(real_vertices, real_faces, UV_SMOOTHING_PASSES)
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
    # Measured on the triangles written, by the vertices of the mesh before its layout: the
    # unwrapping may drop a triangle and open a rim, and its seams are not openings.
    written = vertex_of[faces.long()]
    stats["open_edge_count"] = hidden.open_edge_count(written)
    # A back face can be seen through an opening, or where two neighbours disagree on which
    # side is outside (a hole filled by the cleaning is wound by vertex numbers).
    double_sided = bool(stats["open_edge_count"] or hidden.misoriented_edge_count(written))
    vertices = real_vertices[vertex_of].contiguous()
    normals = vertex_normals(real_vertices, real_faces)[vertex_of]

    report("texturing", "Painting the textures", 0.6)
    torch.cuda.empty_cache()
    size = preset.texture_size
    face_map, weight_map = rasterise_uv(uvs, faces, size)
    covered = face_map >= 0
    normal_png = None
    if reference is not None:
        pixels = normal_map.bake(reference, vertices, faces, normals, uvs, face_map, weight_map)
        normal_png = _rgb_png(pixels)
        del reference, ref_vertices, ref_faces, pixels
        torch.cuda.empty_cache()
    # Each texel stands for a point of the reduced mesh. The volume is exact on the raw surface
    # only, so the colour is read at the nearest point of the raw mesh.
    on_reduced = interpolate(vertices, faces, face_map, weight_map)
    _, nearest_face, nearest_weights = raw_surface.unsigned_distance(on_reduced, return_uvw=True)
    on_raw = (
        raw_vertices[raw_faces[nearest_face.long()].long()] * nearest_weights.unsqueeze(-1)
    ).sum(dim=1)
    values = _sample_volume(mesh, grid_size, on_raw).float()
    del nearest_face, nearest_weights, on_raw

    painted = torch.zeros((size, size, values.shape[1]), device=values.device)
    painted[covered] = values
    layout = mesh.layout
    if not preset.reproject:
        stats["reprojection"] = reproject.skipped("turned_off")
    elif cut_out is None:
        stats["reprojection"] = reproject.skipped("no_cut_out")
    else:
        report("texturing", "Projecting the source picture", 0.7)
        torch.cuda.empty_cache()
        colour = layout["base_color"]
        texel_normals = interpolate(normals, faces, face_map, weight_map)
        colours, stats["reprojection"] = reproject.reproject(
            vertices,
            faces,
            uvs,
            painted[..., colour],
            on_reduced,
            texel_normals,
            values[:, colour],
            cut_out,
            simplify=_simplified,
        )
        values[:, colour] = colours
        painted[covered] = values
        del texel_normals, colours
    del on_reduced, face_map, weight_map, values
    # The texels no triangle covers take the colours of their neighbours (after the projection,
    # so that they carry the projected colours).
    painted = spread(painted.clamp(0, 1), covered, texels=max(4, size // 128))
    base_colour = painted[..., layout["base_color"]]
    metallic = painted[..., layout["metallic"]]
    roughness = painted[..., layout["roughness"]]
    if preset.sharpness > 0:
        base_colour = sharpen(base_colour, preset.sharpness)
    if preset.crisp_metal:
        metallic = decide_metal(metallic)
    stats["uv_coverage"] = round(float(covered.float().mean()), 3)
    stats["texture_size"] = size
    stats["smoothing"] = preset.smoothing
    stats["sharpness"] = preset.sharpness
    stats["crisp_metal"] = preset.crisp_metal
    stats["remove_hidden_walls"] = preset.remove_hidden_walls
    stats["loose_pieces"] = preset.loose_pieces
    stats["close_openings"] = preset.close_openings

    report("writing", "Writing the file", 0.9)
    # glTF packs roughness in green and metalness in blue; red is free (often ambient occlusion,
    # so it is left at "none").
    packed = torch.cat([torch.ones_like(roughness), roughness, metallic], dim=-1)
    positions, normals = _to_gltf_axes(vertices), _to_gltf_axes(normals)
    positions_np, normals_np = positions.cpu().numpy(), normals.cpu().numpy()
    faces_np = faces.cpu().numpy()
    yaw = 0.0
    if preset.straighten:
        positions_np, normals_np, yaw = straighten_mesh(positions_np, normals_np, faces_np)
        # Use the same placement and orientation for the review board as for the GLB.
        positions = torch.from_numpy(positions_np).to(positions.device)
        normals = torch.from_numpy(normals_np).to(normals.device)
    model = glb.Model(
        positions=positions_np,
        normals=normals_np,
        uvs=uvs.cpu().numpy(),
        triangles=faces_np,
        base_colour_png=_png(base_colour),
        metallic_roughness_png=_png(packed),
        # A closed skin never shows its back. Through an opening it would: a viewer that draws
        # one side only would show a hole there.
        double_sided=double_sided,
        normal_png=normal_png,
    )
    stats.update(
        face_count=int(faces.shape[0]),
        vertex_count=int(vertices.shape[0]),
        texture_size=size,
        yaw_degrees=round(math.degrees(yaw), 1),
    )
    # The board is drawn from the very data of the file: what it shows is what was written.
    board = views.board(positions, normals, uvs, faces, base_colour)
    del painted, base_colour, metallic, roughness, packed, raw_surface
    torch.cuda.empty_cache()
    return Exported(glb=glb.encode(model), views=board, facts=stats)


def sharpen(colours: Any, strength: float) -> Any:
    """Unsharp mask on a square texture (side, side, channels), values from 0 to 1.

    The colours read from the volume are softer than the texture can hold: the difference with
    a blurred copy is added back, `strength` times. The blur widens with the texture, as in the
    prototype (one texel at 1400, three at 4096).
    """
    import torch
    import torch.nn.functional as F

    sigma = max(1.0, colours.shape[0] / 1400)
    radius = math.ceil(3 * sigma)
    offsets = torch.arange(-radius, radius + 1, device=colours.device, dtype=colours.dtype)
    kernel = torch.exp(-(offsets**2) / (2 * sigma**2))
    kernel = kernel / kernel.sum()
    channels = colours.shape[-1]
    image = colours.permute(2, 0, 1).unsqueeze(0)  # (1, channels, side, side)
    across = kernel.view(1, 1, 1, -1).repeat(channels, 1, 1, 1)
    down = kernel.view(1, 1, -1, 1).repeat(channels, 1, 1, 1)
    blurred = F.conv2d(
        F.pad(image, (radius, radius, 0, 0), mode="replicate"), across, groups=channels
    )
    blurred = F.conv2d(
        F.pad(blurred, (0, 0, radius, radius), mode="replicate"), down, groups=channels
    )
    sharp = image + strength * (image - blurred)
    return sharp.clamp(0, 1).squeeze(0).permute(1, 2, 0)


def decide_metal(metallic: Any) -> Any:
    """Push an undecided metal map to one side: below 0.65 not metal, above 0.90 metal.

    A material is a metal or it is not. On stylised subjects TRELLIS.2 hesitates and answers
    about 0.5 everywhere, skin and hair included: white turns grey and everything shines like
    chrome. The prototype measured this and applied the same curve.
    """
    x = ((metallic - 0.65) / 0.25).clamp(0, 1)
    return x * x * (3 - 2 * x)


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


def _simplified(vertices: Any, faces: Any, target: int) -> tuple[Any, Any]:
    """A copy of a mesh reduced to about `target` triangles, by CuMesh (on the GPU)."""
    import cumesh

    work = cumesh.CuMesh()
    work.init(vertices.contiguous(), faces.int().contiguous())
    work.simplify(target)
    return work.read()


def _clean(work: Any, crumb_area: float = CRUMB_AREA) -> None:
    work.remove_duplicate_faces()
    work.repair_non_manifold_edges()
    work.remove_small_connected_components(_crumb_limit(work, crumb_area))
    work.fill_holes(max_hole_perimeter=HOLE_PERIMETER)


def _crumb_limit(work: Any, crumb_area: float) -> float:
    """`crumb_area`, lowered so that the largest piece of the mesh always stays."""
    import torch

    vertices, faces = work.read()
    if not len(faces):
        return crumb_area
    work.get_connected_components()
    _, pieces = work.read_connected_components()
    a, b, c = (vertices[faces.long()[:, corner]] for corner in range(3))
    areas = torch.linalg.cross(b - a, c - a).norm(dim=1) / 2
    return hidden.loose_piece_limit(areas, pieces, crumb_area)


def _without_hidden_walls(work: Any) -> tuple[Any, int]:
    """The mesh without the triangles no camera sees, and how many they were.

    Returns a new CuMesh when triangles go (one object serves one mesh). A mesh of which
    nothing would be left is returned whole: the search failed, the model did not vanish.
    """
    import cumesh

    vertices, faces = work.read()
    seen = hidden.visible_faces(vertices, faces)
    hidden_count = int((~seen).sum())
    if not 0 < hidden_count < len(faces):
        return work, 0
    kept = cumesh.CuMesh()
    kept.init(vertices, faces[seen].contiguous())
    kept.remove_unreferenced_vertices()
    return kept, hidden_count


def _surface_area(vertices: Any, faces: Any) -> float:
    """The area of a mesh, in squared cube sides."""
    import torch

    a, b, c = (vertices[faces.long()[:, corner]] for corner in range(3))
    return float(torch.linalg.cross(b - a, c - a).norm(dim=1).sum() / 2)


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
    return _rgb_png((image.clamp(0, 1) * 255).round().byte().cpu().numpy())


def _rgb_png(pixels: Any) -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.fromarray(pixels, "RGB").save(buffer, format="PNG")
    return buffer.getvalue()
