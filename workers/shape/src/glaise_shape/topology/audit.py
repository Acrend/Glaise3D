"""Audit the saved OBJ: what the user downloads is what is measured.

Geometry: one connected, orientable manifold of quads with one rim at the neck, no folded quad,
no intersecting triangles in the fans a viewer displays. Loops: closed edge paths that go
straight through regular vertices and surround a feature.
"""

from __future__ import annotations

import itertools
from collections import Counter, defaultdict
from collections.abc import Iterator
from typing import Any

import numpy as np
import shapely as sh

from . import checks
from .assemble import edges
from .quads import quality
from .source import Source
from .study import Study, read_obj_text


def closed_loops(faces: list[list[int]], rim: dict[int, int]) -> Iterator[list[int]]:
    """Simple cycles that leave every vertex by the edge opposite the one they came by."""
    neighbours: dict[int, set[int]] = defaultdict(set)
    turn: dict[tuple[int, int], set[int]] = defaultdict(set)
    for p in faces:
        for i, b in enumerate(p):
            a, c = p[i - 1], p[(i + 1) % 4]
            neighbours[b].update((a, c))
            turn[a, b].add(c)
            turn[c, b].add(a)
    direction = {}
    for (a, b), touching in turn.items():
        if len(neighbours[b]) == 4 and b not in rim:
            opposite = neighbours[b] - {a} - touching
            if len(opposite) == 1:
                direction[a, b] = (b, next(iter(opposite)))
    seen = set()
    for start in direction:
        if start in seen:
            continue
        path = []
        e = start
        while e in direction and e not in seen:
            seen.add(e)
            path.append(e[0])
            e = direction[e]
        if e == start and len(path) >= 6 and len(set(path)) == len(path):
            i = path.index(min(path))
            if path[(i + 1) % len(path)] < path[i - 1]:
                yield path


def loops_round_features(
    study: Study, v: np.ndarray, cycles: list[list[int]]
) -> tuple[list[int], list[tuple[int, list[int]]]]:
    """Per ring window, the cycles that surround its centre on the side its camera sees."""
    counts, found = [], []
    for k, window in enumerate(study.settings["rings"]):
        view = window["view"]
        x, y = window["centre"]
        w, h = window["axes"]
        xy, _ = study.project(view, v)
        _, rot = study.camera(view)
        towards = rot[:, 2]
        count = 0
        for p in cycles:
            # A cycle on the far side of the head projects round the centre too.
            facing = (v[p].mean(0) - study.settings["centre"]) @ towards
            if facing < study.settings["audit"]["min_facing"]:
                continue
            poly = sh.Polygon(xy[p])
            if not poly.is_valid or not poly.contains(sh.Point(x, y)):
                continue
            xa, ya, xb, yb = poly.bounds
            if 0.5 * w < xb - xa < 3.7 * w and 0.5 * h < yb - ya < 4.2 * h:
                count += 1
                found.append((k, p))
        counts.append(count)
    return counts, found


def audit(
    study: Study, source: Source, text: str
) -> tuple[dict[str, Any], list[tuple[int, list[int]]]]:
    """The facts of the OBJ `text` and the loops found round each ring window."""
    v, q = read_obj_text(text)
    directed = Counter(e for p in q for e in edges(p))
    border = {a: b for a, b in directed if (b, a) not in directed}
    loop = [next(iter(border))] if border else []
    while border and len(loop) < len(border) and border.get(loop[-1]) not in (None, loop[0]):
        loop.append(border[loop[-1]])
    # The fans a viewer displays the quads with.
    t = np.array([[p[0], a, b] for p in q for a, b in itertools.pairwise(p[1:])])
    degree = Counter(a for a, b in directed)
    samples = np.vstack([v, v[t].mean(1)])
    distance = source.distance(samples) * 1000
    all_quads = all(len(p) == 4 for p in q)
    cycles = list(closed_loops(q, border)) if all_quads else []
    counts, found = loops_round_features(study, v, cycles)
    manifold = bool(
        max(directed.values()) == 1
        and checks.vertex_manifold(t)
        and checks.edge_manifold(t)
        and checks.orientable(t)
    )
    facts = dict(
        faces=len(q),
        quads=sum(len(p) == 4 for p in q),
        vertices=len(v),
        boundary=len(border),
        rims=1 if border and len(loop) == len(border) else (0 if not border else 2),
        components=checks.components(t),
        manifold=manifold,
        crossings=checks.crossing_pairs(v, t),
        folded=int((quality(v, np.array(q)) <= 0).sum()) if all_quads else None,
        irregular=sum(degree[a] != 4 for a in degree if a not in border),
        interior=len(v) - len(border),
        p95=float(np.percentile(distance, 95)),
        worst=float(distance.max()),
        loops=counts,
        loop_names=[w.get("name", str(k)) for k, w in enumerate(study.settings["rings"])],
        closed=len(cycles),
    )
    facts["valid"] = bool(
        all_quads
        and facts["rims"] == 1
        and facts["components"] == 1
        and facts["manifold"]
        and facts["crossings"] == 0
        and facts["folded"] == 0
    )
    return facts, found
