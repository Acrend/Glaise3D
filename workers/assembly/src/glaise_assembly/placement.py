"""Where each piece of a character goes: the starting placement of an assembly.

In glTF's frame (metres, Y up, +Z front). The body (or, failing it, legs and torso) sets the
scale and stands on the floor at scale 1; the head sinks its neck into the collar; the hair caps
the head (the proportions of the prototype's three-piece mannequin: a head of 0.285 m for a
headless body of 1.35 m, the neck sunk by 4.5 cm, the hair 7 % wider than the skull and 3 mm
above it). Then, when the picture of the whole character is given, every piece found in it
clearly takes its size and place from it (the depth stays: a front picture does not give it);
when a one-block model of the character is given, head and hair are fitted on it in 3D. What
cannot be placed (garments, objects, limbs) is set aside at a plausible size: this is a starting
point, to be finished by hand.

Ported from the prototype (`services/web/pieces.py`: `placement`, and `LIBRES`, `FIT_LIBRE`,
`FIT_CORPS`, `FIT_MIN`). The prototype's notes become the state `how` of each piece and an
English note. One change: the depth taken from the one-block model reads the pieces as placed;
the prototype turned them by their yaw a second time there.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from . import block_fit
from .facing import View, front_view, yaw_to_front
from .image_fit import FIT_MIN, FREE_ROLES, SIDE, Candidate, cutout_view, fit_to_master
from .meshes import PieceGeometry, load_piece, rotate_yaw, scene_vertices

log = logging.getLogger(__name__)

ROLES = (
    "body",
    "head_hair",
    "head",
    "hair",
    "torso",
    "legs",
    "arm",
    "hand",
    "foot",
    "garment",
    "object",
)
# Pieces made once and used twice: the other one is their mirror image across the axis.
MIRRORED_ROLES = ("arm", "hand", "foot")

# Overlap a piece needs in the picture to be fitted on it. Garments and objects are thin and
# overlap little even when well placed. The body is fitted on its own 3D view: a staff or a cape
# redrawn differently lowers its overlap without moving it.
FIT_FREE = 0.12
FIT_BODY = 0.3
# A body deeper than this many times its width is in profile.
PROFILE = 1.15
# Proportions of the prototype's mannequin, per metre of a headless body of 1.35 m.
BODY = 1.35
HEAD = 0.285
NECK_SINK = 0.045
NECK_SINK_FITTED = 0.065  # the cut of a neck made apart is not flat, a collar is lower behind
HAIR_LIFT = 0.003
# Legs are about 62 % of a headless body, ankles included.
LEGS_SHARE = 0.62
# Largest side of a piece set aside, as a share of the body's height.
ASIDE_SHARE = {
    "arm": 0.42,
    "hand": 0.13,
    "foot": 0.10,
    "torso": 0.40,
    "legs": 0.62,
    "hair": 0.22,
    "head": 0.21,
    "head_hair": 0.23,
}

# How a piece was placed (the prototype said it with the first word of its note).
UNPLACED = ""
PROPORTIONS = "proportions"
ON_HEAD = "on_head"  # hair capping the head by proportions
IMAGE = "image"  # fitted on the picture
BETWEEN = "between"  # a bald head sized between the collar and the fitted hair
ASIDE = "aside"
BLOCK = "block"


@dataclass
class PieceInput:
    id: str
    role: str
    model: Path
    cutout: Path | None = None
    key: str | None = None


@dataclass
class Placed:
    """Where one piece goes: world = position + scale * (turned by `yaw` about Y) vertices."""

    position: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    yaw: float = 0.0
    scale: float = 1.0
    note: str = ""
    how: str = UNPLACED


def _rounded(values: Any) -> list[float]:
    return [round(float(x), 4) for x in values]


def _box_base(g: PieceGeometry) -> np.ndarray:
    """The middle of the bottom of a piece's box."""
    return np.array([(g.low[0] + g.high[0]) / 2, g.low[1], (g.low[2] + g.high[2]) / 2])


def _top_centre(vertices: np.ndarray, part: float = 0.03) -> np.ndarray:
    """The centre of the highest slice (the collar of a headless body, the top of a skull). Not
    the very last vertex (the 99.5th percentile): a splinter sticking out of a collar is enough
    to throw it off."""
    low, high = vertices.min(0), vertices.max(0)
    top = float(np.percentile(vertices[:, 1], 99.5))
    band = vertices[(vertices[:, 1] > top - part * (high[1] - low[1])) & (vertices[:, 1] <= top)]
    return np.array([band[:, 0].mean(), top, band[:, 2].mean()])


def _skull(head: np.ndarray) -> np.ndarray:
    """The top 55 % of a head: the skull, without the neck."""
    return head[head[:, 1] > head[:, 1].max() - 0.55 * np.ptp(head[:, 1])]


def _mid(points: np.ndarray, axis: int) -> float:
    return (points[:, axis].min() + points[:, axis].max()) / 2


class _Layout:
    """The pieces, their geometry once turned to face the front, and where each one goes."""

    def __init__(self, pieces: list[PieceInput], geometry: list[PieceGeometry]) -> None:
        self.pieces = pieces
        self.geometry = geometry
        self.placed = [Placed() for _ in pieces]
        # The prototype looked pieces up by role: the last piece of a role wins.
        self.index = {p.role: i for i, p in enumerate(pieces)}

    def put(
        self, i: int, scale: float, anchor: np.ndarray, target: np.ndarray, note: str, how: str
    ) -> None:
        """Scale piece `i` and move it so that its local point `anchor` lands on `target`."""
        p = self.placed[i]
        p.scale = round(float(scale), 4)
        p.position = _rounded(target - scale * anchor)
        p.note, p.how = note, how

    def world(self, i: int) -> np.ndarray:
        p = self.placed[i]
        return self.geometry[i].vertices * p.scale + np.asarray(p.position)

    def grow_about(self, i: int, centre: np.ndarray, k: float) -> None:
        """Scale piece `i` by `k` about a world point."""
        p = self.placed[i]
        p.scale = round(p.scale * k, 4)
        p.position = _rounded(centre + k * (np.asarray(p.position) - centre))

    def fitted(self, role: str) -> bool:
        return role in self.index and self.placed[self.index[role]].how == IMAGE


def place(
    pieces: list[PieceInput],
    master_cutout: Path | None = None,
    block: Path | None = None,
    progress: Callable[[str, float], None] = lambda label, fraction: None,
) -> tuple[list[Placed], dict[str, Any]]:
    """The starting placement of the pieces, and what was measured on the way.

    `master_cutout` is the picture of the whole character without its background; without it
    the fit on the picture is skipped. `block` is a one-block model of the character.
    `progress(label, fraction)` is called between heavy steps (it may raise to cancel).
    """
    progress("Reading the pieces", 0.02)
    geometry = [load_piece(p.model, p.key, p.cutout) for p in pieces]
    layout = _Layout(pieces, geometry)
    progress("Turning the pieces to face the front", 0.15)
    views = _face_the_front(layout, master_cutout)
    progress("Placing by proportions", 0.3)
    body_height, neck, head = _by_proportions(layout)
    fit: dict[str, Any] = {}
    if master_cutout and "body" in layout.index:
        progress("Finding the pieces in the picture", 0.35)
        candidates = []
        for i, p in enumerate(pieces):
            view = views[i]
            if view is None and p.cutout:
                view = cutout_view(p.cutout, SIDE, p.key)
            candidates.append(Candidate(p.role, view))
        found = fit_to_master(master_cutout, candidates)
    else:
        found = [None] * len(pieces)
    fit["image"] = [
        {"id": p.id, "role": p.role, **({} if f is None else _rounded_fit(f))}
        for p, f in zip(pieces, found, strict=True)
    ]
    progress("Placing by the picture", 0.5)
    absent = _by_image(layout, found, body_height, neck, head)
    _set_aside(layout, body_height, absent)
    if block:
        progress("Fitting on the one-block model", 0.55)
        _by_block(layout, block, fit)
    fit["head_method"] = _head_method(layout)
    return layout.placed, fit


def _head_method(layout: _Layout) -> str | None:
    """What placed the head: the one-block model, the picture (a bald head sized between the
    collar and the fitted hair included), proportions, or nothing (set aside)."""
    head = next((i for i, p in enumerate(layout.pieces) if p.role in ("head", "head_hair")), None)
    if head is None:
        return None
    how = layout.placed[head].how
    return {BLOCK: "block", IMAGE: "image", BETWEEN: "image", PROPORTIONS: "proportions"}.get(
        how, "aside"
    )


def _rounded_fit(found: dict[str, Any]) -> dict[str, Any]:
    return {k: round(v, 4) if isinstance(v, float) else v for k, v in found.items()}


# ─── Facing the front ────────────────────────────────────────────────────────────────────────────


def _face_the_front(layout: _Layout, master: Path | None) -> list[View | None]:
    """Turn each piece to face the front before anything else, and draw its front view.

    A 3D model sometimes comes out with the head turned by 45 degrees or the body in profile.
    A body deeper than 1.15 times its width is turned a quarter, to the side whose view agrees
    best with the picture; then each piece is turned to its most symmetric yaw (within 15
    degrees for a body, 45 for the rest). Keyed hair is left as it is (its symmetry is the
    mannequin's) and is fitted on the picture by its cutout.
    """
    views: list[View | None] = [None] * len(layout.pieces)
    for i, piece in enumerate(layout.pieces):
        g = layout.geometry[i]
        if g.mannequin is not None or piece.key:
            continue
        yaw = 0.0
        if piece.role == "body" and float(g.high[2] - g.low[2]) > PROFILE * float(
            g.high[0] - g.low[0]
        ):
            best = None
            for candidate in (90.0, -90.0):
                agreement = 0.0
                if master:
                    view = front_view(rotate_yaw(g.vertices, candidate), g.colours, SIDE)
                    found = fit_to_master(master, [Candidate("body", view)], SIDE)[0]
                    agreement = (found or {}).get("agreement", 0.0)
                if best is None or agreement > best[0]:
                    best = (agreement, candidate)
            yaw = best[1]
        yaw += yaw_to_front(rotate_yaw(g.vertices, yaw), span=45 if piece.role != "body" else 15)
        if yaw:
            g.vertices = rotate_yaw(g.vertices, yaw)
            g.rebox()
            layout.placed[i].yaw = round(yaw, 1)
        # The front view of the 3D model is what is fitted on the picture, not its own picture.
        views[i] = front_view(g.vertices, g.colours, SIDE)
    return views


# ─── By proportions ──────────────────────────────────────────────────────────────────────────────


def _by_proportions(layout: _Layout) -> tuple[float | None, np.ndarray | None, int | None]:
    """Body on the floor, head in the collar, hair on the head. Returns the body's height, the
    collar (world point) and the index of the head piece."""
    index, geometry, placed = layout.index, layout.geometry, layout.placed
    body_height: float | None = None
    neck: np.ndarray | None = None
    if "body" in index:
        i = index["body"]
        layout.put(
            i,
            1.0,
            _box_base(geometry[i]),
            np.zeros(3),
            "standing on the floor, centred",
            PROPORTIONS,
        )
        w = layout.world(i)
        body_height = float(w[:, 1].max() - w[:, 1].min())
        # The collar is looked for on the torso's axis: a staff, a wing or a pauldron sometimes
        # rise higher than the neck.
        bottom = w[:, 1].min()
        middle = w[(w[:, 1] > bottom + 0.5 * body_height) & (w[:, 1] < bottom + 0.8 * body_height)]
        axis = float(np.median(middle[:, 0])) if len(middle) > 50 else 0.0
        core = w[np.abs(w[:, 0] - axis) < 0.07 * body_height]
        neck = _top_centre(core if len(core) > 200 else w)
    elif "legs" in index:
        i = index["legs"]
        layout.put(
            i, 1.0, _box_base(geometry[i]), np.zeros(3), "standing on the floor", PROPORTIONS
        )
        legs = layout.world(i)
        waist = _top_centre(legs, 0.04)
        body_height = float(legs[:, 1].max() - legs[:, 1].min()) / LEGS_SHARE
        if "torso" in index:
            j = index["torso"]
            t = geometry[j]
            width = float(np.ptp(legs[legs[:, 1] > waist[1] - 0.06 * body_height][:, 0]))
            torso_bottom = t.vertices[t.vertices[:, 1] < t.low[1] + 0.08 * (t.high[1] - t.low[1])]
            s = width / max(float(np.ptp(torso_bottom[:, 0])), 1e-6)
            target = waist - np.array([0, 0.02 * body_height, 0])
            layout.put(
                j, s, _box_base(t), target, "torso sized on the width of the waist", PROPORTIONS
            )
            neck = _top_centre(layout.world(j))
            body_height = float(neck[1])
    head = index.get("head", index.get("head_hair"))
    if head is not None and body_height and neck is not None:
        g = geometry[head]
        head_height = float(g.high[1] - g.low[1])
        whole = layout.pieces[head].role == "head_hair"
        # The hair makes the box of a whole head bigger.
        s = (HEAD / BODY) * body_height / head_height * (1.08 if whole else 1.0)
        neck_base = g.vertices[g.vertices[:, 1] < g.low[1] + 0.05 * head_height]
        anchor = np.array([neck_base[:, 0].mean(), g.low[1], neck_base[:, 2].mean()])
        target = neck - np.array([0, (NECK_SINK / BODY) * body_height, 0])
        layout.put(head, s, anchor, target, "neck sunk into the collar", PROPORTIONS)
    if "hair" in index and head is not None and placed[head].how != UNPLACED:
        i = index["hair"]
        g = geometry[i]
        world_head = layout.world(head)
        skull = _skull(world_head)
        s = 1.07 * float(np.ptp(skull[:, 0])) / max(float(g.high[0] - g.low[0]), 1e-6)
        top = np.array([_mid(skull, 0), world_head[:, 1].max(), _mid(skull, 2)])
        anchor = np.array([(g.low[0] + g.high[0]) / 2, g.high[1], (g.low[2] + g.high[2]) / 2])
        lift = np.array([0, HAIR_LIFT / BODY * (body_height or 1), 0])
        layout.put(i, s, anchor, top + lift, "on the head, 7 % wider than the skull", ON_HEAD)
    return body_height, neck, head


# ─── By the picture ──────────────────────────────────────────────────────────────────────────────


def _by_image(
    layout: _Layout,
    found: list[dict[str, Any] | None],
    body_height: float | None,
    neck: np.ndarray | None,
    head: int | None,
) -> int:
    """Where a piece is clearly found in the picture, its size and place come from it.

    Returns the index of hair that the picture does not have (a bald character, hair under a
    helmet), which waits aside instead of being put on the head by authority; -1 otherwise.
    """
    index, geometry, placed, pieces = layout.index, layout.geometry, layout.placed, layout.pieces
    absent = -1
    wig: tuple[np.ndarray, float] | None = None
    body_fit = found[index["body"]] if "body" in index else None
    body_found = bool(body_fit and body_fit["iou"] > FIT_BODY)
    hair = index.get("hair")
    if body_found:
        gb = geometry[index["body"]]
        unit = float(gb.high[1] - gb.low[1]) / body_fit["h"]  # metres per character height
        floor = body_fit["top"] + body_fit["h"]
        for i, piece in enumerate(pieces):
            f = found[i]
            free = piece.role in FREE_ROLES
            if f is None or piece.role == "body" or f["iou"] < (FIT_FREE if free else FIT_MIN):
                continue
            g = geometry[i]
            s = f["h"] * unit / max(float(g.high[1] - g.low[1]), 1e-6)
            p = placed[i]
            z = p.position[2] + p.scale * (g.low[2] + g.high[2]) / 2 if p.how != UNPLACED else 0.0
            top_middle = np.array(
                [(g.low[0] + g.high[0]) / 2, g.high[1], (g.low[2] + g.high[2]) / 2]
            )
            target = np.array([(f["cx"] - body_fit["cx"]) * unit, (floor - f["top"]) * unit, z])
            note = "fitted on the picture of the character" + (" (depth to check)" if free else "")
            layout.put(i, s, top_middle, target, note, IMAGE)
        bald = head is not None and pieces[head].role == "head"
        if layout.fitted("hair") and bald and placed[head].how != IMAGE and neck is not None:
            _bald_head_under_fitted_hair(layout, head, neck, body_height)
        if layout.fitted("hair") and bald and placed[head].how == IMAGE:
            _keep_skull_under_hair(layout, head, body_height)
        if layout.fitted("hair") and head is not None:
            _centre_hair_on_skull(layout, head)
    if body_found and hair is not None:
        if placed[hair].how == IMAGE:
            if geometry[hair].mannequin is not None and head is not None:
                wig = _widen_wig(layout, head, hair)
        else:
            placed[hair].note, placed[hair].how = "", UNPLACED
            absent = hair
    whole_head = head is not None and pieces[head].role == "head_hair"
    if whole_head and neck is not None and placed[head].how != UNPLACED:
        # Depth: a front picture does not give it, and the bottom of a head with a hood or long
        # hair is not its neck. The skull goes above the collar, a little forward.
        skull = _skull(layout.world(head))
        zc = float(np.percentile(skull[:, 2], 5) + np.percentile(skull[:, 2], 95)) / 2
        p = placed[head]
        p.position[2] = round(float(p.position[2] + neck[2] + 0.01 * (body_height or 1.0) - zc), 4)
    on_head = _worn_on_head(layout, head, wig)
    if head is not None and neck is not None and body_height and placed[head].how == IMAGE:
        # The neck joint: the cut of the neck must vanish into the collar. A head fitted on the
        # picture can stop above it: it is lowered, hair included, by what is missing (at most
        # 8 % of the body's height).
        lack = float(layout.world(head)[:, 1].min()) - (
            float(neck[1]) - (NECK_SINK_FITTED / BODY) * body_height
        )
        if lack > 0:
            d = min(lack, 0.08 * body_height)
            lowered = [head, *on_head] + ([hair] if layout.fitted("hair") else [])
            for i in lowered:
                placed[i].position[1] = round(placed[i].position[1] - d, 4)
            placed[head].note += ", neck sunk into the collar"
    return absent


def _bald_head_under_fitted_hair(
    layout: _Layout, head: int, neck: np.ndarray, body_height: float
) -> None:
    """A bald head not found in the picture (it is under the hair there) fits between the collar
    and the top of the fitted hair: that sets its size better than a fixed proportion, when it
    stays within 0.6 to 1.7 times the proportion's."""
    g = layout.geometry[head]
    head_height = float(g.high[1] - g.low[1])
    crown = float(layout.world(layout.index["hair"])[:, 1].max()) - 0.012 * body_height
    base = float(neck[1]) - (NECK_SINK / BODY) * body_height
    s = (crown - base) / head_height
    if 0.6 < s / layout.placed[head].scale < 1.7:
        neck_base = g.vertices[g.vertices[:, 1] < g.low[1] + 0.05 * head_height]
        anchor = np.array([neck_base[:, 0].mean(), g.low[1], neck_base[:, 2].mean()])
        target = np.array([neck[0], base, neck[2]])
        layout.put(head, s, anchor, target, "between the collar and the top of the hair", BETWEEN)


def _keep_skull_under_hair(layout: _Layout, head: int, body_height: float) -> None:
    """The skull must not pierce the hair: it is kept a little under the top of the hair (or of
    the mannequin's skull, placed with the hair, which tells where the real head ends), the
    bottom of the neck staying where it is."""
    hair = layout.index["hair"]
    world_head = layout.world(head)
    crown = float(layout.world(hair)[:, 1].max()) - 0.012 * body_height
    dummy = layout.geometry[hair].mannequin
    if dummy is not None:
        p = layout.placed[hair]
        crown = min(crown, float(dummy[:, 1].max() * p.scale + p.position[1]))
    if world_head[:, 1].max() > crown:
        g = layout.geometry[head]
        k = (crown - world_head[:, 1].min()) / float(np.ptp(world_head[:, 1]))
        base = _box_base(g)
        p = layout.placed[head]
        target = base * p.scale + np.asarray(p.position)
        layout.put(
            head,
            p.scale * k,
            base,
            target,
            "fitted on the picture of the character, under the hair",
            IMAGE,
        )


def _centre_hair_on_skull(layout: _Layout, head: int) -> None:
    """The depth of fitted hair: centred on the skull as just placed, by its cap (or better, by
    the mannequin's skull, which must fall on the real one)."""
    i = layout.index["hair"]
    skull = _skull(layout.world(head))
    hair = layout.world(i)
    cap = hair[hair[:, 1] > hair[:, 1].max() - 0.8 * np.ptp(skull[:, 1])]
    dummy = layout.geometry[i].mannequin
    p = layout.placed[i]
    if dummy is not None:
        placed_dummy = dummy * p.scale + np.asarray(p.position)
        top = placed_dummy[
            placed_dummy[:, 1] > placed_dummy[:, 1].max() - 0.8 * np.ptp(skull[:, 1])
        ]
        if len(top) > 50:
            cap = top
    p.position[2] = round(float(p.position[2] + _mid(skull, 2) - _mid(cap, 2)), 4)


def _widen_wig(layout: _Layout, head: int, hair: int) -> tuple[np.ndarray, float]:
    """Hair a little wider than the skull so that it pierces nowhere: 1.05 times, or more when
    the removed mannequin (the skull the hair knows how to cover) is narrower or shallower than
    the real head (up to 1.25; the head never shrinks, its face is set on the picture). It grows
    about the head's centre, 30 % down from its top. Returns that centre and the factor."""
    world_head = layout.world(head)
    centre = np.array(
        [
            _mid(world_head, 0),
            world_head[:, 1].max() - 0.3 * np.ptp(world_head[:, 1]),
            _mid(world_head, 2),
        ]
    )
    k = 1.05
    p = layout.placed[hair]
    dummy = layout.geometry[hair].mannequin * p.scale + np.asarray(p.position)
    band = 0.55 * float(np.ptp(world_head[:, 1]))
    skull = world_head[world_head[:, 1] > world_head[:, 1].max() - band]
    dummy_skull = dummy[dummy[:, 1] > dummy[:, 1].max() - band]
    if len(dummy_skull) > 50:
        need = max(
            float(np.ptp(skull[:, 0])) / max(float(np.ptp(dummy_skull[:, 0])), 1e-6),
            float(np.ptp(skull[:, 2])) / max(float(np.ptp(dummy_skull[:, 2])), 1e-6),
        )
        k = float(np.clip(1.03 * need, 1.05, 1.25))
    layout.grow_about(hair, centre, k)
    return centre, k


def _worn_on_head(
    layout: _Layout, head: int | None, wig: tuple[np.ndarray, float] | None
) -> list[int]:
    """Objects worn on the head (helmet, hat, glasses), fitted on the picture: the picture does
    not give their depth, the head does. One worn over widened hair grows with it."""
    worn: list[int] = []
    if head is None or layout.placed[head].how == UNPLACED:
        return worn
    world_head = layout.world(head)
    for i, piece in enumerate(layout.pieces):
        if piece.role not in FREE_ROLES or layout.placed[i].how != IMAGE:
            continue
        w = layout.world(i)
        middle = (w[:, 1].min() + w[:, 1].max()) / 2
        if (
            world_head[:, 1].min()
            < middle
            < world_head[:, 1].max() + 0.3 * np.ptp(world_head[:, 1])
        ):
            if wig is not None:
                layout.grow_about(i, *wig)
                w = layout.world(i)
            p = layout.placed[i]
            p.position[2] = round(float(p.position[2] + _mid(world_head, 2) - _mid(w, 2)), 4)
            worn.append(i)
    return worn


# ─── Aside ───────────────────────────────────────────────────────────────────────────────────────


def _set_aside(layout: _Layout, body_height: float | None, absent: int) -> None:
    """What is left goes beside the character, every 0.6 body heights along +X, at a plausible
    size, to be dragged into place by hand."""
    side = 0.0
    for i, piece in enumerate(layout.pieces):
        if layout.placed[i].how != UNPLACED:
            continue
        g = layout.geometry[i]
        size = float((g.high - g.low).max())
        known = body_height and piece.role in ASIDE_SHARE
        s = ASIDE_SHARE[piece.role] * body_height / size if known else 1.0
        side += 0.6 * (body_height or 1.0)
        if i == absent:
            note = "not found in the picture of the character: place it by hand, or remove it"
        else:
            note = "place it by hand"
        layout.put(i, s, _box_base(g), np.array([side, 0, 0]), note, ASIDE)


# ─── By the one-block model ──────────────────────────────────────────────────────────────────────


def _by_block(layout: _Layout, block: Path, fit: dict[str, Any]) -> None:
    """Head and hair fitted in 3D on the one-block model, size and place included, when its
    measures are trusted. Otherwise, for a head fitted on the picture, only its depth."""
    pieces, placed = layout.pieces, layout.placed
    head = next((i for i, p in enumerate(pieces) if p.role in ("head", "head_hair")), None)
    body = next((i for i, p in enumerate(pieces) if p.role == "body"), None)
    hair = next((i for i, p in enumerate(pieces) if p.role == "hair"), None)
    if head is None or body is None:
        return
    try:
        hair_piece = None
        if hair is not None and pieces[head].role == "head":
            hair_piece = block_fit.HairPiece(
                pieces[hair].model, pieces[hair].key, pieces[hair].cutout
            )
        yaws = (placed[body].yaw, placed[head].yaw, placed[hair].yaw if hair_piece else 0.0)
        fitted, info = block_fit.fit_to_block(
            block, pieces[body].model, pieces[head].model, hair_piece, yaws
        )
        fit["block"] = info
        trusted = (
            info["body"]["front_iou"] >= block_fit.BODY_MIN
            and info["head"]["relief_agreement"] >= block_fit.FACE_MIN
            and info["head"]["sizes_agree"]
        )
        if trusted:
            _apply_block_fit(layout, fitted, body, head, hair)
            return
    except Exception as error:  # an extra: the placement so far stays
        log.warning("the fit on the one-block model failed: %r", error)
        fit["block_error"] = repr(error)
    if placed[head].how != IMAGE:
        return
    try:
        depth = block_fit.head_depth_from_block(
            layout.world(head), layout.world(body), scene_vertices(block)
        )
        fit["block_depth"] = depth
        if depth:
            moved = ("head", "head_hair", "hair")
            for i, piece in enumerate(pieces):
                if piece.role in moved and placed[i].how in (IMAGE, ON_HEAD):
                    placed[i].position[2] = round(float(placed[i].position[2] + depth["dz"]), 4)
            share = f"{depth['share'] * 100:+.1f} % of the height"
            placed[head].note += f", depth taken from the one-block model ({share})"
    except Exception as error:  # an extra: the placement so far stays
        log.warning("the depth from the one-block model failed: %r", error)
        fit["block_depth_error"] = repr(error)


def _apply_block_fit(
    layout: _Layout,
    fitted: dict[str, tuple[float, np.ndarray]],
    body: int,
    head: int,
    hair: int | None,
) -> None:
    """Bring the fits, made in the block's frame, back into the assembly's: the body stays where
    it is and the block is moved onto it."""
    placed = layout.placed
    body_scale, body_shift = fitted["body"]
    base = np.asarray(placed[body].position, dtype=np.float64)
    if hair is not None and "hair" not in fitted:
        # Hair not fitted (mannequin not found, silhouette that does not match): it follows the
        # head, keeping its scale and offset relative to it.
        f = float(fitted["head"][0] / body_scale) / max(float(placed[head].scale), 1e-9)
        new_head = (fitted["head"][1] - body_shift) / body_scale + base
        offset = np.asarray(placed[hair].position, dtype=np.float64) - np.asarray(
            placed[head].position, dtype=np.float64
        )
        placed[hair].scale = round(float(placed[hair].scale) * f, 4)
        placed[hair].position = _rounded(new_head + f * offset)
    notes = {
        "head": "fitted on the one-block model (relief of the face)",
        "hair": "fitted on the one-block model: the mannequin's skull on the head",
    }
    for role, i in (("head", head), ("hair", hair)):
        if role in fitted and i is not None:
            s, t = fitted[role]
            placed[i].scale = round(float(s / body_scale), 4)
            placed[i].position = _rounded((t - body_shift) / body_scale + base)
            placed[i].note, placed[i].how = notes[role], BLOCK
