"""Choosing between rigs, and retouching the one that is kept. Rules, measured on the prototype.

- Smoothing the weights divides tearing by two or three, but at full strength it softens the
  fingers of clean characters: the limb no longer follows its bone. Three strengths are tried,
  and one is kept only if it lowers the score without losing more than a little of `follow`.
- SkinTokens draws a different rig each time: of several tries, each retouched as above, the
  one with the lowest score is kept (`measures.rig_score`: lower is better). On the prototype's
  test models that halved the measured defects.

The measures choose and advise. They never refuse a rig.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .measures import Glb, follow_of, measure_rig
from .smoothing import smooth_weights

log = logging.getLogger(__name__)

# The smoothing distance that worked on meshes of 25,000 vertices was 4 passes: other sizes get
# the same distance on the surface, within these bounds.
PASSES_AT = (4, 25_000)
PASSES_RANGE = (2, 24)
# How much of `follow` (1 = a limb follows its bone entirely) a smoothing may cost.
FOLLOW_LOSS_ALLOWED = 0.04


@dataclass(frozen=True)
class Measured:
    """A rig file with its measures; `measures` is None when the file could not be measured."""

    path: Path
    measures: dict[str, Any] | None

    @property
    def score(self) -> float | None:
        return self.measures["score"] if self.measures else None


def bone_count(path: Path) -> int:
    """How many bones the skeleton of a GLB file has; 0 for a file without a skinned mesh."""
    try:
        return len(Glb(path).skinned()["joints"])
    except Exception:
        return 0


def measured(path: Path, measure: Callable[[Path], dict[str, Any]] = measure_rig) -> Measured:
    """Measure a rig. A failure to measure must never cost a rig that was made: it is logged."""
    try:
        return Measured(path, measure(path))
    except Exception:
        log.exception("the rig %s could not be measured", path.name)
        return Measured(path, None)


def best_of(candidates: list[Measured]) -> Measured:
    """The candidate with the lowest score; one that could not be measured comes last."""
    return min(candidates, key=lambda c: (c.score is None, c.score or 0.0))


def smoothing_passes(vertices: int) -> list[int]:
    """The three strengths to try for a mesh of that many vertices, strongest first."""
    passes, at = PASSES_AT
    low, high = PASSES_RANGE
    full = int(max(low, min(high, round(passes * vertices / at))))
    return sorted({full, max(1, full // 2), max(1, full // 4)}, reverse=True)


def smoothed(
    raw: Measured,
    smooth: Callable[..., Any] = smooth_weights,
    measure: Callable[[Path], dict[str, Any]] = measure_rig,
) -> tuple[Measured, int]:
    """The rig to keep and the number of smoothing passes it got (0: the rig as it was drawn).

    The candidates are written beside the raw rig: two tries may share a file name in different
    folders (UniRig writes every try as `unirig-N/rig.glb`), and must not overwrite each other.

    A candidate is a whole model, textures included, and the work folder is in memory in the
    GPU stack (its `/tmp` is a tmpfs): one that is not kept is deleted at once. The raw rig
    never is.
    """
    if raw.measures is None:
        return raw, 0
    kept, kept_passes = raw, 0
    for passes in smoothing_passes(raw.measures["vertices"]):
        candidate = raw.path.with_name(f"{raw.path.stem}.smooth{passes}.glb")
        try:
            smooth(raw.path, candidate, iterations=passes)
            measures = measure(candidate)
        except Exception:
            # A retouch is a bonus: one that fails costs nothing, the rig as drawn is still there.
            log.exception("smoothing %s with %d passes failed", raw.path.name, passes)
            _discard(candidate)
            continue
        better = measures["score"] < kept.measures["score"]
        follows = follow_of(measures) > follow_of(raw.measures) - FOLLOW_LOSS_ALLOWED
        if better and follows:
            if kept is not raw:
                _discard(kept.path)
            kept, kept_passes = Measured(candidate, measures), passes
        else:
            _discard(candidate)
    return kept, kept_passes


def _discard(candidate: Path) -> None:
    """Delete a candidate that is not kept. One that cannot be deleted must not cost the rig."""
    try:
        candidate.unlink(missing_ok=True)
    except OSError:
        log.warning("the smoothed rig %s could not be deleted", candidate.name, exc_info=True)
