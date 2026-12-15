"""Assemble the cells read in several views into one surface.

Whole cells are kept, each region of the head from the camera that faces it. The space left
between them is triangulated on the common disk (`atlas.py`), short seam edges are welded and the
triangles are paired into quads, favouring the drawn lines. The ring patches (`rings.py`) replace
the cells under their windows first, and stay out of the pairing.
"""

from __future__ import annotations

import itertools
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from typing import Any

import numpy as np
import shapely as sh
from scipy import sparse
from scipy.spatial import cKDTree

from .atlas import Atlas
from .read import read_cells
from .rings import insert
from .study import RING, Study, StudyError

norm = np.linalg.norm


def edges(p: Sequence[int]) -> Iterator[tuple[int, int]]:
    """The sides of a polygon, each from one corner to the next."""
    p = list(p)
    return zip(p, p[1:] + p[:1], strict=True)


def compact(v: np.ndarray, faces: list[list[int]]) -> tuple[np.ndarray, list[list[int]]]:
    """Drop the vertices no face uses, and number the others again in their order."""
    keep = sorted({a for p in faces for a in p})
    index = {a: i for i, a in enumerate(keep)}
    return v[keep], [[index[a] for a in p] for p in faces]


def preferred_view(rules: dict[str, Any], x: float, y: float, z: float) -> int:
    """The camera that owns a point of the head: the top view above a height, else by azimuth."""
    if y > rules["top_above"]:
        return rules["top_view"]
    angle = abs(np.degrees(np.arctan2(x - rules["centre_x"], z - rules["centre_z"])))
    for limit, left, right in rules["bands"]:
        if angle < limit:
            return left if x < 0 else right
    return rules["bands"][-1][1]


def select(
    study: Study, atlas: Atlas, cells: dict[int, tuple[np.ndarray, list[list[int]]]]
) -> tuple[list[Any], list[Any], list[list[int]], list[int]]:
    """Keep non-overlapping whole cells. `cells` maps a view to (vertices, polygons)."""
    rules = study.settings["select"]
    vertices: list[Any] = []
    coords: list[Any] = []
    candidates = []
    for view, (v, faces) in cells.items():
        uv, dist = atlas.locate(v)
        offset = len(vertices)
        vertices.extend(v)
        coords.extend(uv)
        eye, _ = study.camera(view)
        for p in faces:
            if (
                max(dist[p]) > rules["max_distance"]
                or norm(uv[p], axis=1).max() > rules["max_radius"]
            ):
                continue
            pts = v[p]
            centre = pts.mean(0)
            d = pts - centre
            normal = np.cross(d, np.roll(d, -1, axis=0)).sum(0)
            sight = eye - centre
            cos = normal @ sight / (norm(sight) * norm(normal) + 1e-16)
            if (
                cos < rules["min_cos"]
                or norm(d - np.roll(d, 1, axis=0), axis=1).max() > rules["max_edge"]
            ):
                continue
            poly = sh.Polygon(uv[p])
            if not poly.is_valid or not poly.exterior.is_ccw or poly.area < 0.004 * poly.length**2:
                continue
            # Give an entire region to one drawing. Smaller competing fragments can still be
            # used inside gaps left by the preferred camera.
            best = preferred_view(rules, *centre)
            score = (
                4 * (view == best)
                + cos
                + 0.45 * (view == rules["front_view"])
                + 0.15 * (len(p) == 4)
            )
            candidates.append((score, poly, view, [j + offset for j in p]))
    candidates.sort(key=lambda c: -c[0])
    tree = sh.STRtree([c[1] for c in candidates])
    taken = np.zeros(len(candidates), bool)
    faces_kept: list[list[int]] = []
    labels: list[int] = []
    for k, (_, poly, view, p) in enumerate(candidates):
        near = tree.query(poly)
        other = near[taken[near]]
        if len(other) and sh.relate_pattern(poly, tree.geometries[other], "T********").any():
            continue
        taken[k] = True
        faces_kept.append(p)
        labels.append(view)
    return vertices, coords, faces_kept, labels


def one_vertex_per_place(uv: list[Any], faces: list[list[int]]) -> list[list[int]]:
    """The faces with one vertex for each place of the disk.

    Corners drawn in two views can have the same closest point on the disk. The gaps are filled by
    place: left as two vertices, they would open a small hole between the cells that meet there.
    """
    first: dict[tuple[float, ...], int] = {}
    return [[first.setdefault(tuple(uv[a]), a) for a in p] for p in faces]


class Links:
    """Connect drawn lines that stop face to face across a gap, before the gap is filled."""

    def __init__(
        self,
        v: list[Any],
        uv: list[Any],
        faces: list[list[int]],
        labels: list[int],
        reach: float,
    ) -> None:
        self.v = np.array(v)
        self.uv = np.array(uv)
        self.reach = reach
        self.lines: set[tuple[int, int]] = set()
        self.owner: dict[tuple[int, int], int] = {}
        self.adj: dict[int, set[int]] = defaultdict(set)
        for p, label in zip(faces, labels, strict=True):
            for a, b in edges(p):
                self.adj[a].add(b)
                self.adj[b].add(a)
                self.owner[a, b] = label

    def rank(self) -> Iterator[tuple[float, int, int]]:
        ends: dict[int, list[int]] = defaultdict(list)
        for a, b in self.owner:
            if (b, a) not in self.owner:
                ends[a].append(b)
                ends[b].append(a)
        # A regular line stopping at a patch boundary has two neighbours along the boundary
        # and one on the inside.
        tips = []
        for a, rim in ends.items():
            inside = self.adj[a] - set(rim)
            if len(rim) == 2 and len(inside) == 1:
                tips.append((a, inside.pop()))
        if not tips:
            return
        a, b = np.array(tips).T
        slope = self.v[a] - self.v[b]
        scale = norm(slope, axis=1)
        slope /= scale[:, None]
        for j, k in cKDTree(self.v[a]).query_pairs(self.reach):
            x, y = int(a[j]), int(a[k])
            if self.owner.get((x, b[j])) == self.owner.get((y, b[k])):
                continue
            d = self.v[y] - self.v[x]
            length = norm(d)
            ratio = length / np.sqrt(scale[j] * scale[k])
            if not 0.25 < ratio < 2.8:
                continue
            u, w = slope[j] @ d / length, -slope[k] @ d / length
            if min(u, w) > 0.59:
                yield u + w - 0.2 * abs(np.log(ratio)), min(x, y), max(x, y)

    def partition(self, voids: Any) -> Any:
        """The gaps between the cells, cut along the accepted links into pieces to fill."""
        sh.prepare(voids)
        taken: set[int] = set()
        links: list[Any] = []
        for _, a, b in sorted(self.rank(), reverse=True):
            if a in taken or b in taken:
                continue
            line = sh.LineString(self.uv[[a, b]])
            if sh.contains(voids, line) and not any(line.intersects(other) for other in links):
                taken.update([a, b])
                links.append(line)
                self.lines.add((a, b))
        # A single connection to an island is a dangling cut. Retain the adjacent non-crossing
        # diagonals so the cut belongs to a cycle.
        if not links:
            return sh.get_parts(voids)
        network = list(sh.get_parts(voids.boundary)) + links
        tree = sh.STRtree(links)
        for hole in sh.get_parts(voids):
            for tri in sh.get_parts(sh.constrained_delaunay_triangles(hole)):
                coords = list(tri.exterior.coords)
                for a, b in itertools.pairwise(coords):
                    if a < b:
                        segment = sh.LineString([a, b])
                        if not len(tree.query(segment, predicate="crosses")):
                            network.append(segment)
        cells = sh.get_parts(sh.polygonize(sh.get_parts(sh.union_all(network))))
        cells = cells[sh.contains(voids, sh.point_on_surface(cells))]
        if abs(sum(x.area for x in cells) - voids.area) >= 1e-8:
            raise StudyError("assemble", "the gaps between the drawings could not be partitioned")
        return cells


def bridge(
    atlas: Atlas,
    v: list[Any],
    uv: list[Any],
    faces: list[list[int]],
    labels: list[int],
    partition: Callable[[Any], Any],
    rim_count: int,
) -> tuple[np.ndarray, list[list[int]], list[int], float]:
    """Triangulate what the kept cells leave uncovered, down to a regular rim at the neck."""
    # The only intended boundary is the neck. Sample the rim of the disk evenly so a jagged cut
    # through the helper surface does not define it.
    b = atlas.b
    angles = np.unwrap(np.arctan2(atlas.uv[b, 1], atlas.uv[b, 0]))
    ring = b[np.searchsorted(angles, np.arange(rim_count) * 2 * np.pi / rim_count)]
    neck = sh.Polygon(atlas.uv[ring])
    v.extend(atlas.v[ring])
    uv.extend(atlas.uv[ring])
    coords = np.array(uv)
    lookup = {tuple(x): j for j, x in enumerate(coords)}
    # Where vertices share a place, the one the cells use: the others belong to cells left out.
    lookup.update({tuple(coords[a]): a for p in faces for a in p})
    used = sh.union_all([sh.Polygon(coords[p]) for p in faces])
    voids = sh.difference(neck, used)
    for hole in partition(voids):
        for tri in sh.get_parts(sh.constrained_delaunay_triangles(hole)):
            p = [lookup[x] for x in list(tri.exterior.coords)[:-1]]
            if not tri.exterior.is_ccw:
                p.reverse()
            faces.append(p)
            labels.append(0)
    return np.array(v), faces, labels, round(used.area / neck.area, 3)


def triangulate(uv: np.ndarray, faces: list[list[int]]) -> tuple[np.ndarray, np.ndarray]:
    """Every polygon cut into triangles on the disk, with the polygon each comes from."""
    tris, owners = [], []
    for i, p in enumerate(faces):
        if len(p) == 3:
            tris.append(p)
            owners.append(i)
            continue
        lookup = {tuple(uv[a]): a for a in p}
        for t in sh.get_parts(sh.constrained_delaunay_triangles(sh.Polygon(uv[p]))):
            q = [lookup[x] for x in list(t.exterior.coords)[:-1]]
            tris.append(q if t.exterior.is_ccw else q[::-1])
            owners.append(i)
    return np.array(tris), np.array(owners)


def signed_area(q: np.ndarray) -> np.ndarray:
    a, b, c = q[:, 0], q[:, 1], q[:, 2]
    return (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])


def weld(
    v: np.ndarray,
    uv: np.ndarray,
    t: np.ndarray,
    owners: np.ndarray,
    labels: np.ndarray,
    drawn: set[tuple[int, int]],
    pins: set[int] | frozenset[int] = frozenset(),
) -> tuple[np.ndarray, np.ndarray]:
    """Collapse short seam edges. The link and the signed areas on the disk are tested first.

    `v` and `uv` are changed in place: a welded pair moves to its middle.
    """
    for _ in range(3):
        at: dict[int, set[int]] = defaultdict(set)
        for i, p in enumerate(t):
            for a in p:
                at[a].add(i)
        candidates = set()
        for p in t[labels[owners] == 0]:
            for a, b in edges(p.tolist()):
                if (a, b) not in drawn and (b, a) not in drawn:
                    candidates.add(tuple(sorted((a, b))))
        changed: set[int] = set()
        gone: set[int] = set()
        for a, b in sorted(candidates, key=lambda e: (norm(v[e[0]] - v[e[1]]), e)):
            if a in pins or b in pins or a in changed or b in changed or len(at[a] & at[b]) != 2:
                continue
            near = at[a] | at[b]
            pts = set(t[list(near)].flatten())
            if pts & changed:
                continue
            common = set(t[list(at[a])].flatten()) & set(t[list(at[b])].flatten())
            if len(common) != 4 or len(pts) != len(near):
                continue
            ring = list(pts - {a, b})
            if norm(v[a] - v[b]) > 0.52 * np.median(norm(v[ring] - (v[a] + v[b]) / 2, axis=1)):
                continue
            local = list(at[a] ^ at[b])
            q = t[local]
            q[q == b] = a
            trial = uv[q]
            trial[q == a] = 0.5 * (uv[a] + uv[b])
            if np.any(signed_area(trial) < 0.12 * signed_area(uv[t[local]])):
                continue
            v[a], uv[a] = (v[a] + v[b]) / 2, (uv[a] + uv[b]) / 2
            t[local] = q
            gone.update(at[a] & at[b])
            changed.update((a, b))
        keep = np.ones(len(t), bool)
        keep[list(gone)] = False
        t, owners = t[keep], owners[keep]
    return t, owners


def relax(
    v: np.ndarray,
    faces: Any,
    steps: int,
    factor: Any,
    fixed: np.ndarray | None = None,
) -> np.ndarray:
    """Move each vertex towards the middle of its neighbours, held back to where it started."""
    a, b = np.array(list({e for p in faces for e in edges(p)})).T
    matrix = sparse.csr_matrix((np.ones(len(a)), (a, b)), shape=(len(v), len(v)))
    matrix = matrix.maximum(matrix.T)
    degree = matrix.sum(1).A1
    matrix = sparse.diags(1 / np.maximum(degree, 1)) @ matrix
    hold = np.where(degree == 0, 0.0, factor)
    if fixed is not None:
        hold[fixed] = 0
    orig = v.copy()
    for _ in range(steps):
        v = v + hold[:, None] * (matrix @ v - v) + 0.09 * (orig - v)
    return v


def pair(
    v: np.ndarray,
    uv: np.ndarray,
    t: np.ndarray,
    owners: np.ndarray,
    labels: np.ndarray,
    drawn: set[tuple[int, int]],
    protected: set[tuple[int, int]] | frozenset[tuple[int, int]] = frozenset(),
) -> tuple[list[list[int]], list[int]]:
    """Pair triangles into quads: two halves of one drawn cell first, never across a drawn line
    when something else is possible, never across a protected line."""
    adj = {
        (a, b): (i, c)
        for i, (x, y, z) in enumerate(t)
        for a, b, c in [(x, y, z), (y, z, x), (z, x, y)]
    }
    matches = []
    for (a, b), (i, c) in adj.items():
        if a > b or (b, a) not in adj or (a, b) in protected:
            continue
        j, d = adj[b, a]
        if (c, d) in adj or (d, c) in adj:
            continue
        q = [a, d, b, c]
        pos = uv[q]
        e = np.roll(pos, -1, axis=0) - pos
        nxt = np.roll(e, -1, axis=0)
        if (e[:, 0] * nxt[:, 1] - e[:, 1] * nxt[:, 0]).min() <= 0:
            continue
        pts = v[q]
        e = np.roll(pts, -1, axis=0) - pts
        lengths = norm(e, axis=1)
        e /= lengths[:, None]
        normals = np.cross(e, np.roll(e, -1, axis=0))
        quality = (normals @ normals.mean(0)).min()
        if quality < 0.06:
            continue
        same = owners[i] == owners[j]
        across_drawn = (a, b) in drawn or (b, a) in drawn
        score = quality + 0.25 * lengths.min() / lengths.max() + 1.5 * same - 0.45 * across_drawn
        if score > 0:
            matches.append((score, i, j, q))
    picked: set[int] = set()
    faces: list[list[int]] = []
    source: list[int] = []
    for _, i, j, q in sorted(matches, reverse=True):
        if i not in picked and j not in picked:
            picked.update((i, j))
            faces.append(q)
            source.append(labels[owners[i]] if owners[i] == owners[j] else 0)
    for i, p in enumerate(t):
        if i not in picked:
            faces.append(p.tolist())
            source.append(labels[owners[i]])
    return faces, source


def assemble(
    study: Study, atlas: Atlas
) -> tuple[np.ndarray, list[list[int]], list[int], dict[str, Any]]:
    """The mixed surface: drawn cells, ring patches, and paired triangles between them.

    Returns its vertices, polygons and labels, and what each stage kept, for the report.
    """
    s = study.settings
    report: dict[str, Any] = {}
    cells = {}
    for view in s["cage_views"]:
        v, faces, report[f"view {view}"] = read_cells(study, view, "cage")
        cells[view] = (v, faces)
    vertices, coords, faces, labels = select(study, atlas, cells)
    vertices, coords, faces, labels = insert(study, atlas, vertices, coords, faces, labels)
    faces = one_vertex_per_place(coords, faces)
    links = Links(vertices, coords, faces, labels, s["links"]["reach"])
    rim_count = s["rim_vertices"]
    v, faces, labels, report["disk covered by drawings"] = bridge(
        atlas, vertices, coords, faces, labels, links.partition, rim_count
    )
    keep = sorted({a for p in faces for a in p})
    index = {a: i for i, a in enumerate(keep)}
    v, faces = compact(v, faces)
    uv = np.array(coords)[keep]
    label_array = np.array(labels)
    protected = {(index[a], index[b]) for a, b in links.lines}
    drawn = {e for label, p in zip(label_array, faces, strict=True) if label for e in edges(p)}
    t, owners = triangulate(uv, faces)
    # Keep both the linked lines and their ends through welding, and every ring vertex.
    pins = {a for e in protected for a in e}
    pins.update(a for p, label in zip(faces, label_array, strict=True) if label >= RING for a in p)
    t, owners = weld(v, uv, t, owners, label_array, drawn, pins)
    rim = np.arange(len(v) - rim_count, len(v))
    alpha = np.full(len(v), 0.08)
    alpha[t[label_array[owners] == 0]] = 0.32
    v = relax(v, t.tolist(), 3, alpha, rim)
    # The ring patches already hold ordered quads: pairing triangles across their sides could
    # break a closed line, so they stay out of the pairing.
    rest = label_array[owners] < RING
    mixed, mixed_labels = pair(v, uv, t[rest], owners[rest], label_array, drawn, protected)
    ring_faces = np.flatnonzero(label_array >= RING)
    faces = mixed + [faces[i] for i in ring_faces]
    labels = mixed_labels + label_array[ring_faces].tolist()
    if not protected <= {tuple(sorted(ab)) for p in faces for ab in edges(p)}:
        raise StudyError("assemble", "a linked line was lost while pairing triangles")
    v = relax(v, faces, 3, 0.24, rim)
    v, faces = compact(v, faces)
    report["linked line ends"] = len(protected)
    return v, faces, labels, report
