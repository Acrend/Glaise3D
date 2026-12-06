"""Retouching a clip, and choosing between clips. Rules, measured on the prototype.

- Every clip is put back on the ground (the model no longer sinks into it), smoothed a little
  in time, and cut to its cycle when a loop is asked for. On 60 clips the smoothing took 28 %
  off the jitter and 6 % off the amplitude; a wider one cost 14 % of amplitude, too much.
- Feet that slide get two more retouches, each kept only if it lowers the score by more than
  a point: `feet` takes the slide of the planted feet out of the body's travel (on 60 clips
  the mean slide went from 0.74 to 0.40 and the score from 75 to 54), and `ik` also pins each
  planted ankle and bends the leg to reach it (0.40 to 0.38: small, mostly useful to running
  quadrupeds).
- Of several tries, the one with the lowest score is kept (`measures.clip_score`).
- A movement that should travel and stays on the spot, or a frozen clip, is drawn again with
  a stronger guidance: on a round body with short legs the travel went from 0.05 of the
  height to 0.21. On other models a strong guidance brought nothing, hence only a fallback.

The measures choose and advise. They never refuse a clip.
"""

from __future__ import annotations

import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .measures import clip_score, measure_clip
from .retouch import retouch_clip

log = logging.getLogger(__name__)

SMOOTHING_FRAMES = 0.8
# A retouch of the feet must lower the score by more than this to be kept.
FEET_GAIN = 1.0
# The guidance of the second batch, when the first one stayed on the spot.
STRONG_GUIDANCE = 9.0
# The score of a clip that could not be measured: it comes last, and is still a clip.
UNMEASURED = 999.0
# Words of a sentence that ask for a movement on the spot.
STILL_WORDS = ("idle", "stand", "still", "breath", "wave", "look", "nod")


@dataclass
class Clip:
    """A clip file with its measures; `measures` is None when it could not be measured."""

    path: Path
    measures: dict[str, Any] | None
    score: float
    retouches: dict[str, Any] = field(default_factory=dict)


def _measured(path: Path, prompt: str, measure: Callable[..., dict[str, Any]]) -> Clip:
    try:
        measures = measure(path)
        return Clip(path, measures, clip_score(measures, prompt))
    except Exception:
        # A measure that fails must never cost a clip that was made.
        log.exception("the clip %s could not be measured", path.name)
        return Clip(path, None, UNMEASURED)


def finished(
    path: Path,
    prompt: str,
    loop: bool,
    retouch: Callable[..., dict[str, Any]] = retouch_clip,
    measure: Callable[..., dict[str, Any]] = measure_clip,
) -> Clip:
    """Retouch the clip at `path` in place and measure it."""
    retouches: dict[str, Any] = {}
    try:
        fixed = path.with_suffix(".fixed.glb")
        retouches = retouch(path, fixed, ground=True, loop=loop, smooth=SMOOTHING_FRAMES)
        fixed.replace(path)
    except Exception:
        # A retouch is a bonus: the clip as drawn is still there.
        log.exception("the clip %s could not be retouched", path.name)
    clip = _measured(path, prompt, measure)
    clip.retouches = retouches
    if clip.measures is None:
        return clip

    base = path.with_suffix(".base.glb")
    shutil.copyfile(path, base)
    for name, options in (("feet", {"feet": True}), ("ik", {"feet": True, "ik": True})):
        candidate = path.with_suffix(f".{name}.glb")
        try:
            changed = retouch(base, candidate, ground=True, **options)
            other = _measured(candidate, prompt, measure)
        except Exception:
            log.exception("the retouch %r of %s failed", name, path.name)
            continue
        if other.measures is not None and other.score < clip.score - FEET_GAIN:
            candidate.replace(path)
            kept = {key: changed[key] for key in ("feet", "ik") if key in changed}
            clip = Clip(path, other.measures, other.score, {**clip.retouches, **kept})
        else:
            candidate.unlink(missing_ok=True)
    base.unlink()
    return clip


def best_of(clips: list[Clip]) -> Clip:
    """The clip with the lowest score."""
    return min(clips, key=lambda clip: clip.score)


def is_stuck(prompt: str, clip: Clip) -> bool:
    """True when the best clip stays on the spot although the sentence asks it to move."""
    if clip.measures is None:
        return False
    text = prompt.lower()
    travels = "forward" in text and "fall" not in text
    # A walk should cover 0.3 of the model's height at least, a run 0.6.
    if travels and clip.measures["travel"] < (0.6 if "run" in text else 0.3):
        return True
    frozen = clip.measures["amplitude"] < 0.08
    return frozen and not any(word in text for word in STILL_WORDS)
