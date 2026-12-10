"""What a `shape.repaint` job does: a finished model painted again from its picture.

TRELLIS.2 colours a model from one picture: what the picture does not show (the back, the sides,
under the arms) is guessed by its texture flow, and is often blurred or wrong. A painter paints
the model from six sides at once, consistent with one another and with the picture: UltraTex
(ADR 0049, non-commercial) or MV-Adapter (ADR 0054, commercial use allowed). The steps:

1. read the model (a GLB of `shape.generate`, `shape.export` or `assembly.merge`);
2. find where the camera of the picture stood around the model (`camera.fit_camera`, as the
   projection of an export does), so that the painter's front view is the picture's;
3. draw the model from the painter's six cameras (its `prepare`: normals for UltraTex,
   positions and normals for MV-Adapter);
4. paint the six views, at the painter's usual size or at a larger one it offers (`view_side`):
   the base colour, then, with UltraTex, the metalness and roughness;
5. lay them onto the model's own UV layout (`repaint.bake`); what no view sees keeps the model's
   colour, brought to the tone of the painting (`repaint.combine`);
6. if asked, project the picture itself where it sees the surface squarely (`reproject.py`), as
   an export does: a view shows the whole model in 768 to 2048 pixels, the picture is sharper;
7. write the GLB with the same mesh, UVs and normal map, and the usual board of views.

The model, its UV layout and its normal map are kept: only the textures change.

`project_glb` is step 6 alone, what a `shape.project` job does: the picture projected onto a
model that exists, with no painter. It lets the projection be a step of its own, after a repaint
or a redrawn head as well as before them.
"""

from __future__ import annotations

import io
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from glaise_worker import Licence, Model, ModelMissing, Need
from glaise_worker.weights import Repo

from . import camera, glb, mvadapter, reproject, ultratex, views
from .rasterise import rasterise_uv, spread
from .repaint import Frame, Rig, bake, combine, frame_for
from .weights import cached_files

ULTRATEX_ID = "ultratex"
ULTRATEX_LICENCE_URL = (
    "https://huggingface.co/black-forest-labs/FLUX.2-klein-9B/blob/main/LICENSE.md"
)
ULTRATEX = Model(
    id=ULTRATEX_ID,
    title="UltraTex",
    role="repaint",
    summary=(
        "Paints a finished model again from its picture, on every side. Built on FLUX.2 klein "
        "base 9B, whose licence forbids commercial use."
    ),
    # The LoRAs and the code are MIT; the 9B model they modify is under the FLUX Non-Commercial
    # License, which also covers what it makes.
    licence=Licence(
        "FLUX Non-Commercial License, with UltraTex under MIT", "forbidden", ULTRATEX_LICENCE_URL
    ),
    # Measured on an RTX 5090 on 2026-12-10, a whole repaint of a knight (488,870 triangles, 4096
    # textures), both passes and the projection of the picture, with PyTorch capped as on a
    # smaller card: it runs under a cap of 13,000 MiB (peak 12,820 MiB allocated) and fails for
    # lack of memory under 12,500. The figure keeps 500 MiB more for larger models (a character of
    # 973,372 triangles took 0.5 GiB more than the knight on 2026-12-09). Before the autoencoder
    # was spared (`ultratex._spare_autoencoder`) it needed 14,000. A card of 16 GB is enough.
    # RAM: 15.1 GiB at the peak, the LoRAs kept in pinned memory included; at rest, the model
    # (9.1 GiB), the autoencoder and the LoRAs.
    vram_mb=13500,
    ram_mb=16000,
    # Larger views, measured the same way: the knight runs under a cap of 18,000 MiB at 1536
    # (17,848 MiB reserved at the peak) and of 24,500 at 2048 (24,289 MiB reserved), with the
    # same margin; RAM stays at 14.5 GiB. They needed 21,000 and 26,500 before.
    needs=(
        Need("view_size", 1536, vram_mb=18500, ram_mb=16000),
        Need("view_size", 2048, vram_mb=25000, ram_mb=16000),
    ),
    parked_ram_mb=14000,
    download_mb=12124,
    repos=(Repo(ultratex.REPO_ID, files=ultratex.FILES, revision=ultratex.REVISION),),
)

MV_ADAPTER_ID = "mv-adapter"
MV_ADAPTER = Model(
    id=MV_ADAPTER_ID,
    title="MV-Adapter",
    role="repaint",
    summary=(
        "Paints a finished model again from its picture, on every side, colours only. Built on "
        "Stable Diffusion XL; commercial use is allowed within its licence's use restrictions."
    ),
    # The adapter and its code are Apache-2.0; SDXL is under the CreativeML Open RAIL++-M
    # License, which allows commercial use but forbids a list of uses; the fp16 autoencoder is MIT.
    licence=Licence(
        "CreativeML Open RAIL++-M (SDXL), with MV-Adapter under Apache-2.0",
        "conditional",
        "https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/blob/main/LICENSE.md",
    ),
    # Measured on an RTX 5090 on 2026-12-07 (ADR 0054): the fox repaints under a 14,000 MiB cap
    # (peak 13,822) and not under 13,500; the process peaked at 15.7 GiB of RAM; parked, 8.9 GiB.
    vram_mb=14000,
    ram_mb=17000,
    # Views of 1024, measured on 2026-12-09 as for UltraTex: 20,004 MiB reserved, RAM unchanged.
    needs=(Need("view_size", 1024, vram_mb=20500, ram_mb=17000),),
    parked_ram_mb=9500,
    download_mb=10215,
    repos=(
        Repo(mvadapter.SDXL_REPO, files=mvadapter.SDXL_FILES, revision=mvadapter.SDXL_REVISION),
        Repo(mvadapter.VAE_REPO, files=mvadapter.VAE_FILES, revision=mvadapter.VAE_REVISION),
        Repo(
            mvadapter.ADAPTER_REPO,
            files=(mvadapter.ADAPTER_FILE,),
            revision=mvadapter.ADAPTER_REVISION,
        ),
    ),
)

# The metallic-roughness of a model that has none: rough, not metal (glTF packing, R unused).
NO_MATERIAL = (1.0, 0.5, 0.0)

Report = Callable[[str, str, float], None]  # (stage, label, fraction of the job)
StepReport = Callable[[str, int, int], None]  # (pass, steps done, steps in all)


def ultratex_folder() -> Path:
    """The folder of UltraTex's files. They are downloaded from the Models window only."""
    (repo,) = ULTRATEX.repos
    if (folder := cached_files(repo)) is not None:
        return folder
    raise ModelMissing(
        "Download UltraTex in the Models window after accepting its non-commercial licence."
    )


def mvadapter_folders() -> mvadapter.Folders:
    """The folders of MV-Adapter's three repositories, downloaded from the Models window."""
    folders = [cached_files(repo) for repo in MV_ADAPTER.repos]
    if any(folder is None for folder in folders):
        raise ModelMissing("Download MV-Adapter in the Models window.")
    sdxl, vae, adapter = folders
    return mvadapter.Folders(sdxl=sdxl, vae=vae, adapter=adapter)


class PaintPass(Protocol):
    name: str
    steps: int


class Painter(Protocol):
    """What the job needs of a painter: `ultratex.Painter` and `mvadapter.Painter` are two."""

    rig: Rig
    device: str
    sides: Sequence[int]  # the sides a view can be painted at, the usual one first

    def passes(self, materials: bool) -> Sequence[PaintPass]: ...

    def prepare(
        self, positions: Any, normals: Any, faces: Any, frame: Frame, cut_out: Any, side: int
    ) -> Any: ...

    def paint(
        self, views: Any, which: Any, seed: int, on_step: Callable[[int, int], None] | None
    ) -> Any: ...

    def canvas(self, painted: Any) -> Any: ...


def view_side(painter: Painter, asked: int | None) -> int:
    """The side of the views `painter` paints for a job, in pixels: the one asked for, or the
    painter's usual one.

    Raises `ValueError` when the painter does not paint at the side asked for.
    """
    sides = painter.sides
    if asked is None:
        return sides[0]
    if asked not in sides:
        offered = ", ".join(str(side) for side in sides)
        raise ValueError(f"this painter paints views of {offered} pixels, not {asked}")
    return asked


@dataclass(frozen=True)
class Options:
    seed: int
    materials: bool
    reproject: bool
    view_side: int  # side of a painted view in pixels, one the painter offers (`view_side`)


@dataclass
class Repainted:
    glb: bytes
    views: bytes  # the board, PNG
    painted: bytes  # what the painter painted: the six views in a 2 x 3 canvas, PNG
    facts: dict[str, Any]


def repaint_glb(
    source: bytes,
    cut_out: Any,
    painter: Painter,
    options: Options,
    report: Report,
    on_step: StepReport,
    simplify: camera.Simplify | None = None,
) -> Repainted:
    """Paint the model of a GLB again from its cut-out picture (a Pillow RGBA image).

    Raises `ValueError` when the GLB is not one model with a UV layout and a base colour.
    """
    import torch

    device = painter.device
    model = glb.decode(source)
    positions = torch.from_numpy(model.positions).to(device)
    normals = torch.from_numpy(model.normals).to(device)
    uvs = torch.from_numpy(model.uvs).to(device)
    faces = torch.from_numpy(model.triangles).to(device)
    size = max(model.base_colour.shape[:2])
    own_colour = _texture(model.base_colour, size, device)

    report("preparing", "Finding where the picture was taken from", 0.02)
    centre, scale = camera.framing(positions)
    surface = camera.Surface(
        vertices=((positions - centre) * scale).float().contiguous(),
        faces=faces.long(),
        uvs=uvs.float(),
        texture=own_colour,
    )
    rgba = reproject.picture_tensor(cut_out, device)
    fit = camera.fit_camera(surface, rgba, simplify=simplify)
    azimuth = float(fit.settings[0])
    frame = frame_for(positions, azimuth, painter.rig)

    report("preparing", "Drawing the model from six sides", 0.08)
    shown = painter.prepare(positions, normals, faces, frame, cut_out, options.view_side)
    del surface, rgba
    torch.cuda.empty_cache()

    painted = []
    for which in painter.passes(options.materials):
        painted.append(
            painter.paint(
                shown,
                which,
                options.seed,
                lambda done, total, name=which.name: on_step(name, done, total),
            )
        )
    albedo, material = painted[0], (painted[1] if len(painted) > 1 else None)
    torch.cuda.empty_cache()

    report("baking", "Laying the views onto the texture", 0.8)
    rig = painter.rig
    baked, face_map, weight_map = bake(positions, normals, faces, uvs, frame, albedo, size, rig=rig)
    covered = face_map >= 0
    colours = combine(own_colour[covered], baked, tone=True)
    facts: dict[str, Any] = {
        "azimuth_degrees": round(math.degrees(azimuth), 1),
        "elevation_degrees": round(math.degrees(float(fit.settings[1])), 1),
        "picture_iou": round(fit.iou, 3),
        "coverage": round(float((baked.weights > 0).float().mean()), 3),
    }
    del baked

    if options.reproject:
        report("texturing", "Projecting the source picture", 0.88)
        texture = torch.zeros_like(own_colour)
        texture[covered] = colours
        texel_positions = _interpolate(positions, faces, face_map, weight_map)
        texel_normals = _interpolate(normals, faces, face_map, weight_map)
        colours, facts["reprojection"] = reproject.reproject(
            _to_trellis(positions),
            faces,
            uvs,
            texture,
            _to_trellis(texel_positions),
            _to_trellis(texel_normals),
            colours,
            cut_out,
            simplify=simplify,
            known=fit,
        )
        del texture, texel_positions, texel_normals
    else:
        facts["reprojection"] = reproject.skipped("turned_off")

    report("writing", "Writing the file", 0.94)
    spread_by = max(4, size // 128)
    base_colour = torch.zeros_like(own_colour)
    base_colour[covered] = colours.clamp(0, 1)
    base_colour = spread(base_colour, covered, texels=spread_by)
    if material is not None:
        own_material = (
            _texture(model.metallic_roughness, size, device)
            if model.metallic_roughness is not None
            else torch.tensor(NO_MATERIAL, device=device).expand(size, size, 3)
        )
        baked_material, _, _ = bake(positions, normals, faces, uvs, frame, material, size, rig=rig)
        packed = torch.zeros_like(own_colour)
        packed[covered] = combine(own_material[covered], baked_material, tone=False).clamp(0, 1)
        packed = spread(packed, covered, texels=spread_by)
        packed[..., 0] = 1.0  # red is free in glTF's packing; the export leaves it at "none"
        material_png = _png(packed)
        del baked_material
    else:
        material_png = _own_material_png(model, size, device)

    written = glb.Model(
        positions=model.positions,
        normals=model.normals,
        uvs=model.uvs,
        triangles=model.triangles,
        base_colour_png=_png(base_colour),
        metallic_roughness_png=material_png,
        double_sided=model.double_sided,
        normal_png=model.normal_png,
    )
    board = views.board(positions, normals, uvs, faces, base_colour)
    facts.update(
        texture_size=size,
        view_size=options.view_side,
        face_count=int(model.triangles.shape[0]),
        materials=material is not None,
    )
    return Repainted(
        glb=glb.encode(written),
        views=board,
        painted=_canvas_png(painter.canvas(albedo)),
        facts=facts,
    )


@dataclass
class Projected:
    glb: bytes
    views: bytes  # the board, PNG
    facts: dict[str, Any]


def project_glb(
    source: bytes,
    cut_out: Any,
    device: Any,
    report: Report,
    simplify: camera.Simplify | None = None,
) -> Projected:
    """Project the cut-out picture (a Pillow RGBA image) onto the model of a GLB.

    Nothing is painted. As in an export, the picture is laid where it faces the surface, and
    the rest of the texture keeps its detail (that of a generation, a repaint, a redrawn head)
    while its colours are brought towards the palette of the picture
    (`reproject.match_palette`), so that the sides agree with the front. Raises `ValueError`
    when the GLB is not one model with a UV layout and a base colour.

    A picture that does not fit the model closely enough is left out, as it is in an export: the
    model is written with the texture it had and the facts say why (`reprojection.skipped`), so
    that the steps chained after this one still run. An error of the projection itself is raised
    as it is: it is the whole job.
    """
    import torch

    model = glb.decode(source)
    positions = torch.from_numpy(model.positions).to(device).float()
    normals = torch.from_numpy(model.normals).to(device).float()
    uvs = torch.from_numpy(model.uvs).to(device).float()
    faces = torch.from_numpy(model.triangles).to(device).long()
    size = max(model.base_colour.shape[:2])
    own_colour = _texture(model.base_colour, size, device)

    report("preparing", "Finding where the picture was taken from", 0.05)
    centre, scale = camera.framing(positions)
    surface = camera.Surface(
        vertices=((positions - centre) * scale).contiguous(),
        faces=faces,
        uvs=uvs,
        texture=own_colour,
    )
    fit = camera.fit_camera(surface, reproject.picture_tensor(cut_out, device), simplify=simplify)
    del surface
    torch.cuda.empty_cache()

    report("texturing", "Projecting the source picture", 0.5)
    face_map, weight_map = rasterise_uv(uvs, faces, size)
    covered = face_map >= 0
    colours, projection = reproject.reproject(
        _to_trellis(positions),
        faces,
        uvs,
        own_colour,
        _to_trellis(_interpolate(positions, faces, face_map, weight_map)),
        _to_trellis(_interpolate(normals, faces, face_map, weight_map)),
        own_colour[covered],
        cut_out,
        simplify=simplify,
        known=fit,
        required=True,
    )

    report("writing", "Writing the file", 0.9)
    base_colour = torch.zeros_like(own_colour)
    base_colour[covered] = colours.clamp(0, 1)
    base_colour = spread(base_colour, covered, texels=max(4, size // 128))
    written = glb.Model(
        positions=model.positions,
        normals=model.normals,
        uvs=model.uvs,
        triangles=model.triangles,
        base_colour_png=_png(base_colour),
        metallic_roughness_png=_own_material_png(model, size, device),
        double_sided=model.double_sided,
        normal_png=model.normal_png,
    )
    return Projected(
        glb=glb.encode(written),
        views=views.board(positions, normals, uvs, faces, base_colour),
        facts={
            "azimuth_degrees": round(math.degrees(float(fit.settings[0])), 1),
            "elevation_degrees": round(math.degrees(float(fit.settings[1])), 1),
            "picture_iou": round(fit.iou, 3),
            "reprojection": projection,
            "texture_size": size,
            "face_count": int(model.triangles.shape[0]),
        },
    )


def _own_material_png(model: Any, size: int, device: Any) -> bytes:
    """The metalness and roughness the model came with, or those of a model that has none."""
    import torch

    if model.metallic_roughness is not None:
        return _png(_texture(model.metallic_roughness, size, device))
    return _png(torch.tensor(NO_MATERIAL, device=device).expand(size, size, 3))


def _texture(pixels: Any, size: int, device: Any) -> Any:
    """[H, W, 3] bytes to [size, size, 3] floats in 0..1, on the device (resized if not square)."""
    import torch
    import torch.nn.functional as F

    texture = torch.from_numpy(pixels[..., :3].copy()).to(device).float() / 255
    if texture.shape[0] != size or texture.shape[1] != size:
        texture = F.interpolate(
            texture.permute(2, 0, 1).unsqueeze(0), (size, size), mode="bilinear"
        )[0].permute(1, 2, 0)
    return texture.contiguous()


def _interpolate(values: Any, faces: Any, face_map: Any, weight_map: Any) -> Any:
    from .rasterise import interpolate

    return interpolate(values.float(), faces, face_map, weight_map)


def _to_trellis(points: Any) -> Any:
    """glTF axes to TRELLIS.2's, which the projection takes: the inverse of `camera.to_display`."""
    import torch

    return torch.stack([points[:, 0], -points[:, 2], points[:, 1]], dim=1)


def _png(image: Any) -> bytes:
    """[H, W, 3] floats in 0..1 to PNG bytes."""
    from PIL import Image

    pixels = (image.clamp(0, 1) * 255 + 0.5).byte().cpu().numpy()
    buffer = io.BytesIO()
    Image.fromarray(pixels, "RGB").save(buffer, format="PNG")
    return buffer.getvalue()


def _canvas_png(canvas: Any) -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.fromarray(canvas, "RGB").save(buffer, format="PNG")
    return buffer.getvalue()
