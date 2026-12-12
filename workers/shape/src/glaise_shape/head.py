"""The picture laid onto the head of a character only, after the head was drawn again sharp.

On a full-length character the face covers about a hundred pixels of the source picture, so the
projection of the export (`reproject.py`) leaves it blurred. Three jobs make it sharp instead
(ADR 0055):

1. `cut`: a script, not a person, cuts the model into head and body under the chin, remembers
   the seam, finds the camera of the source picture and draws the head alone from it, filling the
   frame (`shape.head_cut`);
2. the image worker draws that drawing again, sharp, its outline and features in place
   (`image.head`);
3. `project`: the redrawn picture is laid with the known camera onto the head's texels only,
   fading to nothing at the seam (`shape.head_project`).

The head stays on the body exactly where it was, and only the texture of the head changes, but
for one thing (ADR 0062): before the projection, the relief that the 3D model gave the eyelashes
is smoothed around the eyes the redrawn picture shows (`eyes.py`), so that the painted lashes do
not fall beside it. The seam never moves.

Where to cut. A horizontal plane is moved down the upper part of the model, and at each height the
length of the section near the axis of the head is measured. Going down from the widest section
of the head, the neck is the narrowest section before the model widens again: into the
shoulders, a high collar or a gorget. Looking from the top rather than for the narrowest section
of all keeps a gorget or a collar that is narrower than the neck out of the head. Above the
plane, only what lies near the axis of the head is the head: the top of a pauldron beside the
helmet stays with the body. Then a piece of the mesh that the cut left floating on one side,
while it was attached to the model before the cut, goes to the other side: a braid or a
ponytail that falls below the neck follows the head, a tip of the collar that rises above it
follows the body.

Conventions: positions are in glTF axes (Y up, the front towards +Z), which are also the display
axes of `camera.py`; pictures are [H, W, C] tensors in 0..1, row 0 at the top.
"""

from __future__ import annotations

import io
import json
import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from . import camera, eyes, glb, reproject, views
from .rasterise import interpolate, rasterise_uv, spread

# The upper part of the model where the neck is looked for, as shares of its height from its
# lowest point, and the step between two sections.
NECK_BAND = (0.55, 0.98)
NECK_STEP = 0.0025
# The axis of the head is the middle of the points above this share of the height.
AXIS_FROM = 0.90
# Only the section within this share of the height from that axis counts: not the arms.
AXIS_RADIUS = 0.10
# The head is widest somewhere in this top share of the height. Going down from there, the neck
# is the narrowest section before the model widens again by more than this share.
HEAD_SPAN = 0.17
RISE = 0.05
# Above the plane, only what lies within this many times the head's own radius from its axis is
# the head: the top of a pauldron or a raised collar beside it stays with the body. The radius is
# a high percentile of the distances of the points above the widest section, so that a few points
# of a tall collar behind the head do not count.
HEAD_REACH = 1.2
HEAD_RADIUS_PERCENTILE = 90
# The cut is this share of the height above the top of the neck, so that it does not run along a
# slice that was measured.
ABOVE_NECK = 0.001
# Vertices closer than this are one point: the export splits them along the seams of the UV
# layout, which would make every chart a piece of its own.
WELD = 1e-6

# The drawing of the head: its side in pixels, and the share of the frame the head fills. 768
# pixels is the most an edit of FLUX 3 Klein INT8 took on an 8 GB card (1024 ran out of memory).
DRAW_SIZE = 768
HEAD_FILL = 0.9
# The redrawn colours fade in over this share of the model's height above the seam.
FADE = 0.012

FORMAT = "glaise3d.head/1"
# The files of the three jobs: the bundle each passes to the next, the seam, the two drawings.
BUNDLE_FILE = "head.json"
CUT_FILE = "head_cut.npz"
RENDER_FILE = "head.png"
SOURCE_FILE = "head_source.png"
PICTURE_FILE = "head_picture.png"


@dataclass
class Bundle:
    """What one job of the head passes to the next, as `head.json` (ADR 0055).

    A step of a chain receives one file of its parent (ADR 0022): the bundle names the others.
    Paths are relative to the data directory, like the parameters of a task.
    """

    model: str  # the GLB that was cut
    cut: str  # `head_cut.npz`: the head's triangles and the seam
    render: str  # the head drawn alone from the picture's camera, RGBA
    camera: list[float]  # the six settings of that camera (`camera.py`)
    neck_y: float  # the height of the plane, in glTF units
    picture: str | None = None  # the redrawn head, once the image worker drew it
    source: str | None = None  # the head cut from the source picture, framed as `render`

    def dumps(self) -> str:
        fields = {"format": FORMAT, **self.__dict__}
        return json.dumps({key: value for key, value in fields.items() if value is not None})

    @staticmethod
    def loads(text: str) -> Bundle:
        """Read a bundle. Raises `ValueError` for anything else."""
        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError("it is not JSON") from error
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise ValueError(f"it is not a {FORMAT} bundle")
        try:
            bundle = Bundle(
                model=str(data["model"]),
                cut=str(data["cut"]),
                render=str(data["render"]),
                camera=[float(value) for value in data["camera"]],
                neck_y=float(data["neck_y"]),
                picture=None if data.get("picture") is None else str(data["picture"]),
                source=None if data.get("source") is None else str(data["source"]),
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"it lacks a field or one is wrong: {error}") from error
        if len(bundle.camera) != 6 or not all(math.isfinite(v) for v in bundle.camera):
            raise ValueError("its camera is not six numbers")
        return bundle


def save_cut(cut: Cut, face_count: int) -> bytes:
    """The seam and the head's triangles, as `head_cut.npz`."""
    buffer = io.BytesIO()
    np.savez_compressed(
        buffer,
        face_count=np.int64(face_count),
        neck_y=np.float64(cut.neck_y),
        head_faces=cut.head_faces.astype(np.int32),
        seam_edges=cut.seam_edges.astype(np.int32),
        seam_vertices=cut.seam_vertices.astype(np.int32),
    )
    return buffer.getvalue()


def load_head_faces(data: bytes, face_count: int) -> np.ndarray:
    """The head's triangles from `head_cut.npz`, checked against the model they belong to."""
    with np.load(io.BytesIO(data), allow_pickle=False) as saved:
        if int(saved["face_count"]) != face_count:
            raise ValueError("the cut was made on another model")
        faces = saved["head_faces"].astype(np.int64)
    if len(faces) == 0 or faces.min() < 0 or faces.max() >= face_count:
        raise ValueError("the cut names triangles the model does not have")
    return faces


@dataclass
class Cut:
    """Where the model was cut, in the indices of the model as the GLB stores it."""

    neck_y: float  # height of the plane, in glTF units
    neck_share: float  # the same as a share of the model's height
    head_faces: np.ndarray  # [H] indices of the triangles of the head
    seam_edges: np.ndarray  # [E, 2] edges between the head and the body, on welded points
    seam_vertices: np.ndarray  # every vertex of the model that lies on the seam
    moved_to_head: int  # triangles below the plane that follow the head
    moved_to_body: int  # triangles above it that follow the body
    sections: list[tuple[float, float]] = field(default_factory=list)  # (share, length)


def cut(positions: np.ndarray, triangles: np.ndarray) -> Cut:
    """Cut a character into head and body. Raises `ValueError` for a model with no neck."""
    triangles = triangles.astype(np.int64)
    low, high = positions.min(axis=0), positions.max(axis=0)
    height = float(high[1] - low[1])
    if height <= 0 or len(triangles) == 0:
        raise ValueError("the model is empty or flat")
    top = positions[positions[:, 1] >= low[1] + AXIS_FROM * height]
    axis = np.array([np.median(top[:, 0]), np.median(top[:, 2])])

    shares = np.arange(NECK_BAND[0], NECK_BAND[1] + NECK_STEP / 2, NECK_STEP)
    corners = positions[triangles]  # [F, 3, 3]
    lengths = np.array(
        [
            section_length(corners, float(low[1] + share * height), axis, AXIS_RADIUS * height)
            for share in shares
        ]
    )
    # Going down from the widest section of the head, the neck is the first valley: the narrowest
    # section before the model widens again into the shoulders, a collar or a gorget.
    in_head = np.nonzero(shares >= NECK_BAND[1] - HEAD_SPAN)[0]
    widest = int(in_head[np.argmax(lengths[in_head])])
    if lengths[widest] <= 0:
        raise ValueError("no neck was found: the model does not narrow under a head")
    neck, widens = widest, False
    for index in range(widest - 1, -1, -1):
        if lengths[index] < lengths[neck]:
            neck = index
        elif lengths[index] > (1 + RISE) * lengths[neck]:
            widens = True
            break
    if not widens or lengths[neck] > (1 - RISE) * lengths[widest]:
        raise ValueError("no neck was found: the model does not narrow under a head")
    share = float(shares[neck]) + ABOVE_NECK
    neck_y = float(low[1] + share * height)

    centres = corners.mean(axis=1)
    head_top = positions[positions[:, 1] >= low[1] + float(shares[widest]) * height]
    distances = np.linalg.norm(head_top[:, [0, 2]] - axis, axis=1)
    reach = HEAD_REACH * float(np.percentile(distances, HEAD_RADIUS_PERCENTILE))
    near = np.linalg.norm(centres[:, [0, 2]] - axis, axis=1) <= reach
    above = (centres[:, 1] > neck_y) & near
    welded = _welded(positions)[triangles]
    head, moved_to_head, moved_to_body = _reattach(above, welded)
    if not head.any() or head.all():
        raise ValueError("the cut left nothing on one side")
    edges, on_seam = _seam(welded, head)
    vertices = np.nonzero(np.isin(_welded(positions), on_seam))[0]
    return Cut(
        neck_y=neck_y,
        neck_share=round(share, 4),
        head_faces=np.nonzero(head)[0],
        seam_edges=edges,
        seam_vertices=vertices,
        moved_to_head=moved_to_head,
        moved_to_body=moved_to_body,
        sections=[
            (round(float(s), 4), round(float(n), 5)) for s, n in zip(shares, lengths, strict=True)
        ],
    )


def section_length(corners: np.ndarray, y: float, axis: np.ndarray, radius: float) -> float:
    """Length of the section of the triangles `corners` ([F, 3, 3]) by the plane at height `y`,
    counting only the segments whose middle lies within `radius` of `axis` (x, z)."""
    heights = corners[:, :, 1]
    crossing = (heights.min(axis=1) < y) & (heights.max(axis=1) > y)
    tri = corners[crossing]
    if len(tri) == 0:
        return 0.0
    points, found = [], []
    for a, b in ((0, 1), (1, 2), (2, 0)):
        ya, yb = tri[:, a, 1], tri[:, b, 1]
        cuts = (ya - y) * (yb - y) < 0
        t = np.where(cuts, (y - ya) / np.where(cuts, yb - ya, 1.0), 0.0)
        points.append(tri[:, a] + t[:, None] * (tri[:, b] - tri[:, a]))
        found.append(cuts)
    points_by_edge = np.stack(points, axis=1)  # [T, 3, 3]
    found_by_edge = np.stack(found, axis=1)  # [T, 3]
    order = np.argsort(~found_by_edge, axis=1, kind="stable")[:, :2]  # the two crossed edges
    pair = np.take_along_axis(points_by_edge, order[:, :, None], axis=1)  # [T, 2, 3]
    whole = found_by_edge.sum(axis=1) == 2
    start, end = pair[whole, 0][:, [0, 2]], pair[whole, 1][:, [0, 2]]
    middle = (start + end) / 2
    near = np.hypot(middle[:, 0] - axis[0], middle[:, 1] - axis[1]) < radius
    return float(np.linalg.norm(end - start, axis=1)[near].sum())


def _welded(positions: np.ndarray) -> np.ndarray:
    """One index per distinct point: the vertices the UV layout split are joined again."""
    _, index = np.unique(np.round(positions / WELD).astype(np.int64), axis=0, return_inverse=True)
    return index.reshape(-1)


def _pieces(welded: np.ndarray, subset: np.ndarray) -> np.ndarray:
    """The connected piece of every triangle of `subset` (-1 for the others)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    count = int(welded.max()) + 1
    chosen = welded[subset]
    rows = np.concatenate([chosen[:, 0], chosen[:, 1]])
    columns = np.concatenate([chosen[:, 1], chosen[:, 2]])
    graph = coo_matrix((np.ones(len(rows)), (rows, columns)), shape=(count, count))
    _, label = connected_components(graph, directed=False)
    pieces = np.full(len(welded), -1)
    pieces[subset] = label[chosen[:, 0]]
    return pieces


def _reattach(above: np.ndarray, welded: np.ndarray) -> tuple[np.ndarray, int, int]:
    """The head's triangles once the pieces the cut left floating have changed sides.

    A piece is floating when it is not the largest piece of its side. It changes sides only if,
    before the cut, it belonged to the same piece as the main head or the main body: what was
    already loose (a separate earring, dust) stays where the plane put it.
    """
    everything = np.ones(len(welded), dtype=bool)
    whole = _pieces(welded, everything)
    head_pieces, body_pieces = _pieces(welded, above), _pieces(welded, ~above)

    def largest(pieces: np.ndarray, side: np.ndarray) -> int:
        labels, counts = np.unique(pieces[side], return_counts=True)
        return int(labels[np.argmax(counts)]) if len(labels) else -1

    main_head, main_body = largest(head_pieces, above), largest(body_pieces, ~above)
    attached = set(np.unique(whole[(head_pieces == main_head) | (body_pieces == main_body)]))
    head = above.copy()
    moved_to_head = moved_to_body = 0
    for pieces, side, main, to_head in (
        (body_pieces, ~above, main_body, True),
        (head_pieces, above, main_head, False),
    ):
        for label in np.unique(pieces[side]):
            if label == main:
                continue
            piece = pieces == label
            if whole[piece][0] not in attached:
                continue
            head[piece] = to_head
            if to_head:
                moved_to_head += int(piece.sum())
            else:
                moved_to_body += int(piece.sum())
    return head, moved_to_head, moved_to_body


def _seam(welded: np.ndarray, head: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The edges shared by a triangle of the head and one of the body, and their points."""
    edges = np.concatenate([welded[:, [0, 1]], welded[:, [1, 2]], welded[:, [2, 0]]])
    side = np.concatenate([head, head, head])
    keys = np.sort(edges, axis=1)
    code = keys[:, 0] * (int(welded.max()) + 1) + keys[:, 1]
    order = np.argsort(code, kind="stable")
    same = code[order][1:] == code[order][:-1]
    first, second = order[:-1][same], order[1:][same]
    crossing = side[first] != side[second]
    seam = keys[first[crossing]]
    return seam, np.unique(seam)


# ─── The camera and the drawing of the head ────────────────────────────────────────────────────


def surface_of(model: glb.Decoded, device: Any) -> camera.Surface:
    """The model as the camera fit and the projection see it: centred, of size 1, textured."""
    import torch

    positions = torch.from_numpy(model.positions).to(device).float()
    centre, scale = camera.framing(positions)
    texture = torch.from_numpy(model.base_colour[..., :3].copy()).to(device).float() / 255
    return camera.Surface(
        vertices=((positions - centre) * scale).contiguous(),
        faces=torch.from_numpy(model.triangles).to(device).long(),
        uvs=torch.from_numpy(model.uvs).to(device).float(),
        texture=texture.contiguous(),
    )


def head_camera(surface: camera.Surface, settings: Any, head_faces: Any) -> Any:
    """The camera of the picture, zoomed and shifted so that the head fills the frame.

    Only the zoom and the shift change: the head is seen from exactly where the picture saw it.
    """
    import torch

    matrix, _ = camera.camera_matrix(settings)
    points = surface.vertices[torch.unique(surface.faces[head_faces])]
    clip = camera.to_clip(points, matrix)
    ndc = clip[:, :2] / clip[:, 3:4]
    low, high = ndc.min(dim=0).values, ndc.max(dim=0).values
    grow = 2 * HEAD_FILL / float((high - low).max())
    middle = (low + high) / 2
    framed = settings.clone()
    framed[3] = settings[3] + math.log(grow)
    framed[4] = grow * (settings[4] - middle[0])
    framed[5] = grow * (settings[5] - middle[1])
    return framed


def draw_head(surface: camera.Surface, head_faces: Any, settings: Any, size: int = DRAW_SIZE):
    """The head alone, with its texture, from `settings`: a Pillow RGBA picture."""
    import torch
    from PIL import Image

    head = camera.Surface(
        vertices=surface.vertices,
        faces=surface.faces[head_faces],
        uvs=surface.uvs,
        texture=surface.texture,
    )
    drawing = head.draw(settings, size)
    pixels = torch.cat([head.colour(drawing), drawing.covered.float().unsqueeze(-1)], dim=-1)
    return Image.fromarray((pixels.clamp(0, 1) * 255 + 0.5).byte().cpu().numpy(), "RGBA")


def with_silhouette(picture: Any, render: Any) -> Any:
    """The redrawn head cut out with the render's own silhouette.

    The silhouette is exact, since the render was drawn with the very camera the projection
    uses, where a background remover would guess it around the hair.
    """
    from PIL import Image

    alpha = render.convert("RGBA").split()[-1]
    redrawn = picture.convert("RGB")
    redrawn.putalpha(alpha.resize(redrawn.size, Image.Resampling.LANCZOS))
    return redrawn


def source_head(surface: camera.Surface, settings: Any, head_faces: Any, picture: Any) -> Any:
    """The head cut from the source picture, framed as `draw_head` frames it, `DRAW_SIZE` square.

    `settings` is the camera of the picture itself. The head's points are seen from it, and the
    square that `head_camera` would make fill the frame is cut from the picture and enlarged:
    the crop lies over the render, feature on feature, with the picture's own colours and detail.
    """
    import torch
    from PIL import Image

    matrix, _ = camera.camera_matrix(settings)
    points = surface.vertices[torch.unique(surface.faces[head_faces])]
    clip = camera.to_clip(points, matrix)
    ndc = (clip[:, :2] / clip[:, 3:4]).cpu()
    low, high = ndc.min(dim=0).values, ndc.max(dim=0).values
    half = float((high - low).max()) / 2 / HEAD_FILL
    middle = (low + high) / 2
    width, height = picture.size
    left = (float(middle[0]) - half + 1) / 2 * width
    right = (float(middle[0]) + half + 1) / 2 * width
    top = (1 - (float(middle[1]) + half)) / 2 * height
    bottom = (1 - (float(middle[1]) - half)) / 2 * height
    box = tuple(round(value) for value in (left, top, right, bottom))
    crop = picture.convert("RGBA").crop(box)  # outside the picture comes transparent
    return crop.resize((DRAW_SIZE, DRAW_SIZE), Image.Resampling.LANCZOS)


@dataclass
class Prepared:
    cut: Cut
    camera: list[float]  # the six settings of the head's camera
    render: Any  # the head drawn alone from that camera, a Pillow RGBA picture
    source: Any  # the head cut from the source picture, framed as the render
    facts: dict[str, Any]


def prepare(
    model: glb.Decoded, cut_out: Any, device: Any, simplify: camera.Simplify | None = None
) -> Prepared:
    """Cut `model`, find the camera of its cut-out source picture and draw the head from it."""
    import torch

    found = cut(model.positions, model.triangles)
    surface = surface_of(model, device)
    fit = camera.fit_camera(surface, reproject.picture_tensor(cut_out, device), simplify=simplify)
    faces = torch.from_numpy(found.head_faces).to(device).long()
    settings = head_camera(surface, fit.settings, faces)
    render = draw_head(surface, faces, settings)
    return Prepared(
        cut=found,
        camera=[float(value) for value in settings.cpu()],
        render=render,
        source=source_head(surface, fit.settings, faces, cut_out),
        facts={
            "neck_share": found.neck_share,
            "head_face_count": len(found.head_faces),
            "face_count": len(model.triangles),
            "moved_to_head": found.moved_to_head,
            "moved_to_body": found.moved_to_body,
            "seam_edge_count": len(found.seam_edges),
            "camera_iou": round(float(fit.iou), 4),
        },
    )


# ─── The projection ─────────────────────────────────────────────────────────────────────────────


@dataclass
class Projected:
    glb: bytes
    views: bytes
    facts: dict[str, Any]


def project(
    model: glb.Decoded,
    head_faces: np.ndarray,
    neck_y: float,
    settings: Any,
    picture: Any,
    device: Any,
    simplify: camera.Simplify | None = None,
    smooth_eyes: bool = False,
    detector: eyes.Detector | None = None,
) -> Projected:
    """Lay `picture` (the redrawn head, a Pillow RGBA picture seen from the camera `settings`, six
    numbers) onto the head's texels of `model`, and write the model again with that texture.

    With `smooth_eyes`, the eyelids are smoothed first, where `detector` finds the eyes on the
    picture: the projection then sees the smoothed surface."""
    import torch

    eyelids = _eyelids(model, head_faces, settings, picture, device, smooth_eyes, detector)
    positions = torch.from_numpy(eyelids.positions).to(device).float()
    normals = torch.from_numpy(eyelids.normals).to(device).float()
    faces = torch.from_numpy(model.triangles).to(device).long()
    uvs = torch.from_numpy(model.uvs).to(device).float()
    size = max(model.base_colour.shape[:2])
    own = _texture(model.base_colour, size, device)
    head = torch.from_numpy(head_faces).to(device).long()

    face_map, weight_map = rasterise_uv(uvs, faces, size)
    covered = face_map >= 0
    is_head = torch.zeros(len(faces), dtype=torch.bool, device=device)
    is_head[head] = True
    on_head = is_head[face_map[covered]]
    texel_positions = interpolate(positions, faces, face_map, weight_map)[on_head]
    texel_normals = interpolate(normals, faces, face_map, weight_map)[on_head]
    texel_colours = own[covered][on_head]

    redrawn, facts = reproject.reproject(
        _to_trellis(positions),
        faces[head],
        uvs,
        own,
        _to_trellis(texel_positions),
        _to_trellis(texel_normals),
        texel_colours,
        picture,
        simplify=simplify,
        known=camera.Fit(
            settings=torch.as_tensor(settings, dtype=torch.float32, device=device), iou=1.0
        ),
        # An export keeps its baked colours when the projection fails. Here the projection is
        # the job: the same model written again would pass for a new version of it.
        required=True,
    )
    height = float(positions[:, 1].max() - positions[:, 1].min())
    fade = ((texel_positions[:, 1] - neck_y) / (FADE * height)).clamp(0, 1).unsqueeze(1)
    fade = fade * fade * (3 - 2 * fade)  # smoothstep: no step in the colours at the seam
    colours = own[covered].clone()
    colours[on_head] = texel_colours + fade * (redrawn - texel_colours)
    base_colour = torch.zeros_like(own)
    base_colour[covered] = colours.clamp(0, 1)
    base_colour = spread(base_colour, covered, texels=max(4, size // 128))

    written = glb.Model(
        positions=eyelids.positions,
        normals=eyelids.normals,
        uvs=model.uvs,
        triangles=model.triangles,
        base_colour_png=_png(base_colour),
        metallic_roughness_png=_material_png(model),
        double_sided=model.double_sided,
        normal_png=eyelids.normal_png,
    )
    board = views.board(positions, normals, uvs, faces, base_colour)
    return Projected(
        glb=glb.encode(written),
        views=board,
        facts={
            "reprojection": facts,
            "head_texel_count": int(on_head.sum()),
            "texture_size": size,
            "face_count": len(faces),
            "eyes": eyelids.facts,
        },
    )


def _eyelids(
    model: glb.Decoded,
    head_faces: np.ndarray,
    settings: Any,
    picture: Any,
    device: Any,
    smooth_eyes: bool,
    detector: eyes.Detector | None,
) -> eyes.Result:
    """The mesh with its eyelids smoothed (ADR 0062), or as it was and why."""
    if not smooth_eyes:
        return eyes.unchanged(model, "turned_off")
    if detector is None:
        return eyes.unchanged(model, "no_detector")
    return eyes.smooth_eyes(
        model,
        head_faces,
        _welded(model.positions),
        settings,
        np.asarray(picture.convert("RGB")),
        detector,
        device,
    )


def _texture(pixels: np.ndarray, size: int, device: Any) -> Any:
    """[H, W, 3] bytes to [size, size, 3] floats in 0..1 (resized if not square)."""
    import torch
    import torch.nn.functional as F

    texture = torch.from_numpy(pixels[..., :3].copy()).to(device).float() / 255
    if texture.shape[0] != size or texture.shape[1] != size:
        texture = F.interpolate(
            texture.permute(2, 0, 1).unsqueeze(0), (size, size), mode="bilinear"
        )[0].permute(1, 2, 0)
    return texture.contiguous()


def _to_trellis(points: Any) -> Any:
    """glTF axes to TRELLIS.2's, which the projection takes: the inverse of `camera.to_display`."""
    import torch

    return torch.stack([points[:, 0], -points[:, 2], points[:, 1]], dim=1)


def _png(image: Any) -> bytes:
    from PIL import Image

    pixels = (image.clamp(0, 1) * 255 + 0.5).byte().cpu().numpy()
    buffer = io.BytesIO()
    Image.fromarray(pixels, "RGB").save(buffer, format="PNG")
    return buffer.getvalue()


def _material_png(model: glb.Decoded) -> bytes:
    """The model's own metallic-roughness image, or a rough non-metal one if it has none."""
    from PIL import Image

    pixels = (
        model.metallic_roughness[..., :3]
        if model.metallic_roughness is not None
        else np.full((8, 8, 3), (255, 128, 0), dtype=np.uint8)
    )
    buffer = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(pixels), "RGB").save(buffer, format="PNG")
    return buffer.getvalue()
