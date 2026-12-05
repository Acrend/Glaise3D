"""Transfer the cleaned intermediate mesh's normals into the exported UV layout."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import numpy as np

NORMAL_OUTLIER = 0.35
# Bound the scratch space of the two barycentric interpolations and BVH query on a 4K atlas.
TEXEL_BATCH = 1 << 18


@dataclass(frozen=True)
class Reference:
    surface: Any  # CuMesh BVH with an unsigned_distance query
    faces: Any
    normals: Any


def face_basis(vertices: Any, faces: Any, uvs: Any) -> tuple[Any, Any]:
    """The tangent and bitangent of each face, from its UV derivatives."""
    import torch

    tri, uv = vertices[faces], uvs[faces]
    e1, e2 = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    d1, d2 = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    det = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    det = torch.where(det.abs() < 1e-20, torch.full_like(det, 1e-20), det)[:, None]
    tangent = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) / det
    # The green channel points up the image, in the direction of decreasing v.
    bitangent = -(e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) / det
    return tangent, bitangent


def tangent_space(high: Any, low: Any, tangent: Any, bitangent: Any) -> tuple[Any, Any]:
    """Project the interpolated high-poly normals into the low-poly texels' tangent frames."""
    import torch
    import torch.nn.functional as F

    high, low = F.normalize(high, dim=1), F.normalize(low, dim=1)
    agreement = (high * low).sum(dim=1, keepdim=True)
    high = torch.where(agreement < 0, -high, high)

    def orthogonal(axis: Any) -> Any:
        return F.normalize(axis - low * (axis * low).sum(dim=1, keepdim=True), dim=1)

    agreement = agreement.squeeze(1).abs()
    projected = torch.stack(
        [(high * orthogonal(axis)).sum(dim=1) for axis in (tangent, bitangent)]
        + [agreement.clamp(min=0.05)],
        dim=1,
    )
    return torch.nan_to_num(F.normalize(projected, dim=1), nan=0.0), agreement


def bake(
    reference: Reference,
    vertices: Any,
    faces: Any,
    normals: Any,
    uvs: Any,
    face_map: Any,
    weight_map: Any,
) -> np.ndarray:
    """Bake the normal PNG's RGB pixels using the same UV hits as the colour texture."""
    import cv2
    import torch

    face_ids = face_map.flatten()
    weights = weight_map.reshape(-1, 3)
    faces = faces.long()
    reference_faces = reference.faces.long()
    tangents, bitangents = face_basis(vertices, faces, uvs)
    image = torch.empty((face_ids.numel(), 3), dtype=torch.uint8, device=vertices.device)
    image[:, :2], image[:, 2] = 128, 255
    bad = torch.zeros_like(face_ids, dtype=torch.bool)
    threshold = float(os.environ.get("GLAISE_NORMAL_OUTLIER", NORMAL_OUTLIER))
    hits = torch.nonzero(face_ids >= 0).flatten()
    for start in range(0, len(hits), TEXEL_BATCH):
        batch = hits[start : start + TEXEL_BATCH]
        ids = face_ids[batch]
        corners = faces[ids]
        bary = weights[batch, :, None]
        points = (vertices[corners] * bary).sum(dim=1)
        low = (normals[corners] * bary).sum(dim=1)
        _, nearest, nearest_bary = reference.surface.unsigned_distance(points, return_uvw=True)
        high = (reference.normals[reference_faces[nearest.long()]] * nearest_bary[:, :, None]).sum(
            dim=1
        )
        projected, agreement = tangent_space(high, low, tangents[ids], bitangents[ids])
        # Round as for the other textures so a neutral x or y encodes to 128.
        image[batch] = ((projected * 0.5 + 0.5) * 255).clamp(0, 255).round().byte()
        if threshold > 0:
            bad[batch] = agreement < threshold

    pixels = image.reshape(*face_map.shape, 3).cpu().numpy()
    holes = (face_map < 0).byte().cpu().numpy()
    outliers = bad.reshape(face_map.shape).byte().cpu().numpy()
    # Near folds, the nearest reference face may be across the fold. Repair those texels
    # from their neighbours inside the chart before padding the seams.
    if outliers.any():
        dilated = cv2.dilate(outliers, np.ones((3, 3), np.uint8))
        pixels = cv2.inpaint(pixels, dilated & (1 - holes), 4, cv2.INPAINT_TELEA)
    if len(hits) and holes.any():
        pixels = cv2.inpaint(pixels, holes, 3, cv2.INPAINT_TELEA)
    return pixels
