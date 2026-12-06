"""Moving the source picture onto the features the 3D model has built.

The model builds eyes, brows and mouth a few pixels away from where the picture draws them. A head
drawn a little turned comes out with them 2 or 3 % of the picture away: copying the picture as it
is would lay a second face beside the first. The prototype's "ample" alignment, kept here, finds
the shift with a wide-window optical flow (OpenCV's Farneback), in two passes.

Only numpy and OpenCV: the arrays come from the GPU and go back to it in `reproject.py`.
"""

from __future__ import annotations

from typing import Any

MAX_SHIFT = 0.05  # of the picture's side
PASSES = 2


def local_align(
    image_rgb: Any,
    image_alpha: Any,
    render_rgb: Any,
    render_alpha: Any,
    max_shift: float = MAX_SHIFT,
    passes: int = PASSES,
) -> Any:
    """The field that brings the picture's features onto those the model has built.

    The field is searched on coarse features (eyes, brows, mouth, edges of armour plates) with a
    wide-window optical flow, counts only where both the picture and the model carry features
    and the flow there and back agrees, and fades out elsewhere: an emblem the model did not
    build does not move.

    The four arrays are [H, W(, 3)] float32 in 0..1. Returns [H, W, 2] in pixels (x, y): the
    render at p matches the picture at p + field(p).
    """
    import cv2
    import numpy as np

    h, w = image_alpha.shape
    both = ((image_alpha > 0.9) & (render_alpha > 0.9)).astype(np.float32)
    luma = np.array([0.299, 0.587, 0.114], dtype=np.float32)
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    blur = 0.012 * h

    def features(gray: Any) -> tuple[Any, Any]:
        """Local contrast as bytes for the flow, and the local deviation."""
        mean = cv2.GaussianBlur(gray, (0, 0), blur)
        deviation = np.sqrt(cv2.GaussianBlur((gray - mean) ** 2, (0, 0), blur))
        scaled = np.clip((gray - mean) / (deviation + 0.03) * 48 + 128, 0, 255).astype(np.uint8)
        return scaled, deviation

    def flow(a: Any, b: Any) -> Any:
        return cv2.calcOpticalFlowFarneback(a, b, None, 0.5, 5, window, 5, 7, 1.5, 0)

    render_features, render_deviation = features((render_rgb @ luma).astype(np.float32) * both)
    image_gray = (image_rgb @ luma).astype(np.float32) * both
    field = np.zeros((h, w, 2), dtype=np.float32)
    window = int(0.06 * h) | 1  # odd
    smoothing = 0.02 * h
    for _ in range(passes):
        warped = _remap(image_gray, xs + field[..., 0], ys + field[..., 1])
        image_features, image_deviation = features(warped)
        forward = flow(render_features, image_features)
        backward = flow(image_features, render_features)
        back = _remap(backward, xs + forward[..., 0], ys + forward[..., 1])
        marked = np.clip((np.minimum(render_deviation, image_deviation) - 0.02) / 0.03, 0, 1)
        sure = both * (np.linalg.norm(forward + back, axis=-1) < 3.0) * marked
        sure = sure * (np.linalg.norm(field + forward, axis=-1) < max_shift * h)
        # Smoothed, weighed by the confidence: a sure feature drags its close neighbourhood, not
        # the rest of the face.
        density = cv2.GaussianBlur(sure, (0, 0), smoothing)
        step = cv2.GaussianBlur(forward * sure[..., None], (0, 0), smoothing)
        step = step / np.maximum(density, 1e-4)[..., None]
        field = field + step * np.clip(density / 0.08, 0, 1)[..., None]
    return field.astype(np.float32)


def _remap(image: Any, xs: Any, ys: Any) -> Any:
    """`image` read at (xs, ys), bilinear, edges repeated."""
    import cv2

    return cv2.remap(image, xs, ys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
