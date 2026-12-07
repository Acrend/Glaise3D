"""What a `shape.repaint` job does: a finished model painted again from its picture (ADR 0049).

TRELLIS.2 colours a model from one picture: what the picture does not show (the back, the sides,
under the arms) is guessed by its texture flow, and is often blurred or wrong. UltraTex paints
the model from six sides at once, consistent with one another and with the picture. The steps:

1. read the model (a GLB of `shape.generate`, `shape.export` or `assembly.merge`);
2. find where the camera of the picture stood around the model (`camera.fit_camera`, as the
   projection of an export does), so that UltraTex's front view is the picture's;
3. draw the model's normals from the six sides (`repaint.render_normals`);
4. paint the six views with UltraTex: the base colour, then the metalness and roughness;
5. lay them onto the model's own UV layout (`repaint.bake`); what no view sees keeps the model's
   colour, brought to the tone of the painting (`repaint.combine`);
6. project the picture itself where it sees the surface squarely (`reproject.py`), as an export
   does: UltraTex paints at 1024 pixels a side, the picture is sharper where it looks;
7. write the GLB with the same mesh, UVs and normal map, and the usual board of views.

The model, its UV layout and its normal map are kept: only the textures change.
"""

from __future__ import annotations

import io
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from glaise_worker import Licence, Model, ModelMissing
from glaise_worker.weights import Repo

from . import camera, glb, reproject, ultratex, views
from .rasterise import spread
from .repaint import bake, combine, frame_for, reference, render_normals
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
    # Measured on an RTX 5090 on 2026-12-07, a whole repaint of the fox of ADR 0045 (496,165
    # triangles, 4096 textures) with PyTorch capped as on a smaller card: it runs under a cap of
    # 14,000 MiB (peak 13,715 MiB allocated) and fails for lack of memory under 13,500, in the
    # autoencoder. A card of 16 GB is enough. RAM: 15.1 GiB at the peak, the LoRAs kept in
    # pinned memory included; at rest, the model (9.1 GiB), the autoencoder and the LoRAs.
    vram_mb=14000,
    ram_mb=16000,
    parked_ram_mb=14000,
    download_mb=12124,
    repos=(Repo(ultratex.REPO_ID, files=ultratex.FILES, revision=ultratex.REVISION),),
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


@dataclass(frozen=True)
class Options:
    seed: int
    materials: bool
    reproject: bool


@dataclass
class Repainted:
    glb: bytes
    views: bytes  # the board, PNG
    painted: bytes  # what UltraTex painted: the six views in its 2 x 3 canvas, PNG
    facts: dict[str, Any]


def repaint_glb(
    source: bytes,
    cut_out: Any,
    painter: ultratex.Painter,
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
    frame = frame_for(positions, azimuth)

    report("preparing", "Drawing the model from six sides", 0.08)
    shown = ultratex.Views(
        render_normals(positions, normals, faces, frame), reference(cut_out.convert("RGBA"))
    )
    del surface, rgba
    torch.cuda.empty_cache()

    albedo = painter.paint(
        shown,
        ultratex.ALBEDO,
        options.seed,
        lambda done, total: on_step(ultratex.ALBEDO.name, done, total),
    )
    material = None
    if options.materials:
        material = painter.paint(
            shown,
            ultratex.MATERIAL,
            options.seed,
            lambda done, total: on_step(ultratex.MATERIAL.name, done, total),
        )
    torch.cuda.empty_cache()

    report("baking", "Laying the views onto the texture", 0.8)
    baked, face_map, weight_map = bake(positions, normals, faces, uvs, frame, albedo, size)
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
        baked_material, _, _ = bake(positions, normals, faces, uvs, frame, material, size)
        packed = torch.zeros_like(own_colour)
        packed[covered] = combine(own_material[covered], baked_material, tone=False).clamp(0, 1)
        packed = spread(packed, covered, texels=spread_by)
        packed[..., 0] = 1.0  # red is free in glTF's packing; the export leaves it at "none"
        material_png = _png(packed)
        del baked_material
    elif model.metallic_roughness is not None:
        material_png = _png(_texture(model.metallic_roughness, size, device))
    else:
        material_png = _png(torch.tensor(NO_MATERIAL, device=device).expand(size, size, 3))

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
        face_count=int(model.triangles.shape[0]),
        materials=material is not None,
    )
    return Repainted(
        glb=glb.encode(written),
        views=board,
        painted=_canvas_png(albedo),
        facts=facts,
    )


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


def _canvas_png(painted: Any) -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.fromarray(ultratex.canvas(list(painted)), "RGB").save(buffer, format="PNG")
    return buffer.getvalue()
