"""Read the crossings and the cell outlines of a wire drawing.

The image model draws thin dark lines over a grey render. The areas between the lines are the
cells; a point where three cells or more meet is a crossing. A cell becomes the polygon of the
crossings round it, in the order of its outline.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

import numpy as np
from scipy import ndimage
from skimage.filters import threshold_local
from skimage.measure import find_contours
from skimage.segmentation import expand_labels


def extract(
    drawing: Any, mask: np.ndarray, merge: int = 2, min_area: int = 10
) -> tuple[np.ndarray, list[list[int]], Counter[str], int]:
    """The crossings (x, y), the polygons of the cells, what was skipped and why, and the count
    of areas between strokes.

    `drawing` is a Pillow picture, `mask` where the render shows the model.
    """
    size = drawing.width
    grey = np.asarray(drawing.convert("L")).astype(float)

    # 1. Cells: the strokes are darker than what is round them (the shading itself is uneven).
    strokes = (grey < threshold_local(grey, 31, method="gaussian") - 10) & ndimage.binary_dilation(
        mask, iterations=2
    )
    cells, count = ndimage.label(mask & ~strokes)
    area = ndimage.sum(np.ones_like(cells), cells, np.arange(count + 1))
    small = area < min_area
    cells[small[cells]] = 0  # specks between two strokes are not cells
    tiles = expand_labels(cells, 6)  # the cells grown over the strokes: they tile the picture
    outside = ~ndimage.binary_dilation(mask, iterations=2)
    tiles[outside] = -1
    # Cells cut by the silhouette: their shape is not the drawn one.
    rim = np.zeros(count + 1, bool)
    edge_of_mask = ndimage.binary_dilation(outside, iterations=4)
    rim[np.unique(tiles[edge_of_mask & (tiles > 0)])] = True

    # 2. Crossings: windows of 2 x 2 pixels that hold three tiles or more, grouped when they touch.
    windows = np.stack([tiles[:-1, :-1], tiles[:-1, 1:], tiles[1:, :-1], tiles[1:, 1:]], -1)
    ordered = np.sort(windows, -1)
    distinct = 1 + (np.diff(ordered, axis=-1) != 0).sum(-1)
    corner = np.zeros_like(tiles, bool)
    corner[:-1, :-1] = (distinct >= 3) & (windows != 0).all(-1)
    # Two T's a few pixels apart are one crossing.
    groups, n_points = ndimage.label(ndimage.binary_dilation(corner, iterations=merge))
    if n_points == 0:  # a blank drawing, or one stroke that crosses nothing
        return np.zeros((0, 2)), [], Counter(), count - int(small.sum())
    points = np.array(ndimage.center_of_mass(corner, groups, np.arange(1, n_points + 1)))[:, ::-1]
    around: list[set[int]] = [set() for _ in range(n_points)]
    ys, xs = np.nonzero(corner)
    for y, x in zip(ys, xs, strict=True):
        around[groups[y, x] - 1].update(int(t) for t in windows[y, x] if t > 0)

    # 3. Polygons: the crossings round each cell, in the order of its outline.
    polygons: list[list[int]] = []
    skipped: Counter[str] = Counter()
    of_cell: dict[int, list[int]] = {}
    for index, cells_here in enumerate(around):
        for cell in cells_here:
            of_cell.setdefault(cell, []).append(index)
    boxes = ndimage.find_objects(tiles)
    for cell, corners in of_cell.items():
        if rim[cell]:
            skipped["cut by the silhouette"] += 1
            continue
        if len(corners) < 3:
            skipped["fewer than three corners"] += 1
            continue
        box = boxes[cell - 1]
        y0, x0 = max(box[0].start - 2, 0), max(box[1].start - 2, 0)
        patch = np.pad(tiles[y0 : box[0].stop + 2, x0 : box[1].stop + 2] == cell, 1)
        outlines = find_contours(patch.astype(float), 0.5)
        if len(outlines) != 1:
            skipped["ring-shaped cell"] += 1  # a cell that goes all the way round another one
            continue
        outline = outlines[0][:, ::-1] + (x0 - 1, y0 - 1)
        # Walk the outline: it passes through the blob of each corner in turn. (The nearest
        # outline point to a corner is ambiguous on a cell a few pixels wide.)
        rows = np.clip(outline[:, 1].round().astype(int), 0, size - 1)
        columns = np.clip(outline[:, 0].round().astype(int), 0, size - 1)
        at = groups[rows, columns] - 1
        at[~np.isin(at, corners)] = -1
        free = np.flatnonzero(at < 0)
        if len(free):
            at = np.roll(at, -free[0])  # start outside any blob, so that no run is cut in two
        runs: dict[int, tuple[int, float]] = {}
        start = 0
        for i in range(1, len(at) + 1):
            if i == len(at) or at[i] != at[start]:
                if at[start] >= 0 and i - start > runs.get(at[start], (0, 0))[0]:
                    runs[int(at[start])] = (i - start, (start + i) / 2)
                start = i
        if len(runs) < 3:
            skipped["fewer than three corners"] += 1
            continue
        polygons.append(sorted(runs, key=lambda c: runs[c][1]))
    return points, polygons, skipped, count - int(small.sum())
