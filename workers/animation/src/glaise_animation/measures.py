"""Objective measures of an animation clip, read directly from the GLB file (numpy only).

They let the worker keep the best of several tries and decide whether a retouch
helped. All lengths are expressed as a fraction of the model's rest height, so
they are comparable from one model to another. The formulas and their weights
were tuned on the prototype's test models: change them with measurements in hand.

Animation (`measure_clip`):
  stretch_p99, torn  same measures as for a rig, on the frames of the clip.
  slide              horizontal speed of the points resting on the ground (a
                     planted foot must not slide).
  ground_min         height of the lowest point: negative = the model sinks in,
                     positive = it floats.
  amplitude          average vertex speed, overall displacement removed: a frozen
                     clip is worth ~0.
  jerk               average acceleration relative to speed: trembling.
  path, heading      distance travelled by the root and its direction (0° = dead
                     ahead, +Z).
  loop_gap           gap between the last and the first pose (0 = the clip loops
                     without a jolt).
  tilt               maximum tilt of the pelvis relative to rest (an unrequested
                     somersault).
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

import numpy as np

from glaise_rig.measures import Glb, deform, edges, stretch


class AnimatedGlb(Glb):
    """A GLB file read for measuring, with access to its animations."""

    def clips(self) -> list[dict[str, Any]]:
        """List the animations: name, channels and duration of each."""
        out: list[dict[str, Any]] = []
        for anim in self.json.get("animations", []):
            channels: list[tuple[Any, ...]] = []
            for ch in anim["channels"]:
                sampler = anim["samplers"][ch["sampler"]]
                target = ch["target"]
                paths = ("translation", "rotation", "scale")
                if "node" not in target or target["path"] not in paths:
                    continue
                times = self.accessor(sampler["input"])[:, 0].astype(np.float64)
                vals = self.accessor(sampler["output"]).astype(np.float64)
                if sampler.get("interpolation") == "CUBICSPLINE":
                    vals = vals.reshape(len(times), 3, -1)[:, 1]
                interp = sampler.get("interpolation", "LINEAR")
                channels.append((target["node"], target["path"], times, vals, interp))
            if channels:
                duration = max(float(c[2][-1]) for c in channels)
                entry = {"name": anim.get("name", ""), "channels": channels}
                entry["duration"] = duration
                out.append(entry)
        return out

    def pose_at(
        self,
        clip: dict[str, Any],
        time: float,
    ) -> dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]]:
        """Local translation, rotation and scale of every animated node at time *time*."""
        pose: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        for node, path, times, vals, interp in clip["channels"]:
            cur = list(pose.get(node, self.rest[node]))
            i = int(np.clip(np.searchsorted(times, time) - 1, 0, max(len(times) - 2, 0)))
            if len(times) == 1 or interp == "STEP":
                val = vals[min(i, len(vals) - 1)]
            else:
                u = float(np.clip((time - times[i]) / max(times[i + 1] - times[i], 1e-9), 0, 1))
                a, b = vals[i], vals[i + 1]
                if path == "rotation":
                    if a @ b < 0:
                        b = -b
                    val = a * (1 - u) + b * u
                    val = val / np.linalg.norm(val)
                else:
                    val = a * (1 - u) + b * u
            cur[{"translation": 0, "rotation": 1, "scale": 2}[path]] = val
            pose[node] = tuple(cur)
        return pose


def _sample_frames(
    glb: AnimatedGlb,
    skin: dict[str, Any],
    clip: dict[str, Any],
    fps: float,
    e: np.ndarray,
    rest_len: np.ndarray,
    pick: np.ndarray,
    root: int,
) -> tuple[np.ndarray, np.ndarray, list[float], list[float], list[float]]:
    """Sample the clip at a fixed step: vertices, root positions, stretching, tilt."""
    # Fixed time step: speeds (slide, jerk) stay comparable between a whole clip and an excerpt.
    frames = max(3, round(clip["duration"] * fps) + 1)
    times = np.linspace(0, clip["duration"], frames)
    v_list: list[np.ndarray] = []
    r_list: list[np.ndarray] = []
    p99_list: list[float] = []
    torn_list: list[float] = []
    tilt_list: list[float] = []
    r0 = glb.world()[root][:3, :3]
    r0 = r0 / np.linalg.norm(r0, axis=0)
    for t in times:
        w = glb.world(glb.pose_at(clip, float(t)))
        v = deform(skin, w)
        st = stretch(v, e, rest_len)
        p99_list.append(float(np.percentile(st, 99)))
        torn_list.append(float(((st > 2.0) | (st < 0.5)).mean()))
        v_list.append(v[pick])
        r_list.append(w[root][:3, 3].copy())
        rt = w[root][:3, :3]
        up = (rt / np.linalg.norm(rt, axis=0)) @ r0.T @ np.array([0.0, 1.0, 0.0])
        tilt_list.append(math.degrees(math.acos(float(np.clip(up[1], -1, 1)))))
    return np.array(v_list), np.array(r_list), p99_list, torn_list, tilt_list


def measure_clip(path: str | Path, fps: float = 30.0, clip_index: int = 0) -> dict[str, Any]:
    """Measure the quality of an animation clip by reading the GLB file directly."""
    glb = AnimatedGlb(path)
    skin = glb.skinned()
    clips = glb.clips()
    if not clips:
        raise ValueError("this GLB contains no animation")
    clip = clips[clip_index]
    v0 = deform(skin, glb.world())
    height = float(np.ptp(v0[:, 1])) or 1.0
    floor = float(v0[:, 1].min())
    e = edges(skin["f"], 60000)
    rest_len = np.maximum(np.linalg.norm(v0[e[:, 0]] - v0[e[:, 1]], axis=1), 1e-9)
    pick = np.random.default_rng(0).choice(len(v0), min(len(v0), 20000), replace=False)
    root = skin["joints"][0]
    V, _, p99_list, torn_list, tilt_list = _sample_frames(
        glb, skin, clip, fps, e, rest_len, pick, root
    )
    low = V[..., 1].min(1)
    out: dict[str, Any] = {
        "duration_s": round(clip["duration"], 2),
        "bones": len(skin["joints"]),
        "stretch_p99": round(float(np.mean(p99_list)), 3),
        "stretch_worst": round(float(np.max(p99_list)), 3),
        "torn": round(float(np.mean(torn_list)), 5),
        "ground_min": round(float((low.min() - floor) / height), 4),
        "ground_mean": round(float((low.mean() - floor) / height), 4),
    }
    frames = V.shape[0]
    clip_duration = clip["duration"]
    times = np.linspace(0, clip_duration, frames)
    dt = float(times[1] - times[0]) if frames > 1 else 1.0
    vel = (V[1:] - V[:-1]) / dt
    # Slide: points less than 2 % of height above the lowest point of the frame, on two
    # consecutive frames -- and only when that point really touches the ground: mid-jump
    # or in the flight phase of a run, the lowest foot is in the air and need not stay still.
    near = (V[..., 1] < (low[:, None] + 0.02 * height)) & (V[..., 1] < floor + 0.04 * height)
    contact = near[1:] & near[:-1]
    hspeed = np.linalg.norm(vel[..., [0, 2]], axis=2)
    out["slide"] = round(float(hspeed[contact].mean() / height), 4) if contact.any() else None
    # Amplitude: movement of the vertices once the overall displacement (cloud centre) is removed.
    rel = V - V.mean(1, keepdims=True)
    rvel = (rel[1:] - rel[:-1]) / dt
    speed = np.linalg.norm(rvel, axis=2)
    out["amplitude"] = round(float(speed.mean() / height), 4)
    if frames > 2:
        acc = np.linalg.norm(rvel[1:] - rvel[:-1], axis=2) / dt
        out["jerk"] = round(float(acc.mean() / max(speed.mean(), 1e-9)), 2)
    c = V.mean(1)
    path_len = float(np.linalg.norm((c[1:] - c[:-1])[:, [0, 2]], axis=1).sum())
    net = (c[-1] - c[0])[[0, 2]]
    out["path"] = round(path_len / height, 3)
    out["travel"] = round(float(np.linalg.norm(net)) / height, 3)
    out["heading"] = (
        round(math.degrees(math.atan2(net[0], net[1])), 1)
        if np.linalg.norm(net) > 0.05 * height
        else None
    )
    out["loop_gap"] = round(float(np.linalg.norm(rel[-1] - rel[0], axis=1).mean() / height), 4)
    out["tilt"] = round(float(max(tilt_list)), 1)
    return out


# Words of a sentence that ask for a movement on the spot: a clip that hardly moves is then no
# fault. `clips.is_stuck` reads the same list to decide whether a frozen clip is drawn again.
STILL_WORDS = ("idle", "stand", "still", "breath", "wave", "look", "nod")
# Words that say the body falls: it is then not asked to cover ground, even "forward".
FALLING_WORDS = ("fall", "freefall")
# Words that ask the body to leave the upright: its tilt is then no fault. The words made of
# two ("backflip", "asleep") are written out: they do not start with "flip" or "sleep".
FALL_WORDS = (
    *FALLING_WORDS,
    "roll",
    "flip",
    "backflip",
    "frontflip",
    "sideflip",
    "lie",
    "lies",
    "sleep",
    "asleep",
    "die",
    "crawl",
    "bow",
)


def says(text: str, words: str | tuple[str, ...]) -> bool:
    """True when a word of the sentence starts with `words`, or with one of them.

    The sentence is read word by word, and a word counts with its endings: "walks" and
    "walking" say "walk". Looked for anywhere in the text instead, "die" is in "soldier", "bow"
    in "elbow", "fall" in "waterfall" and "run" in "grunts".
    """
    return any(word.startswith(words) for word in re.findall(r"[a-z]+", text.lower()))


def clip_score(measures: dict[str, Any], prompt: str = "") -> float:
    """One number summarising clip quality, lower is better."""
    note = 1500 * measures["torn"] + 40 * max(measures["stretch_p99"] - 1.3, 0)
    note += 60 * (measures.get("slide") or 0)
    note += 300 * max(-measures["ground_min"] - 0.02, 0) + 100 * max(
        measures["ground_mean"] - 0.03, 0
    )
    # Trembling: jerk is a ratio to speed, it runs away on a nearly motionless clip (expected:
    # 42 to 50 for a barely visible movement), hence the weighting by amplitude.
    note += 0.6 * max((measures.get("jerk") or 0) - 8, 0) * min(1.0, measures["amplitude"] / 0.2)
    text = prompt.lower()
    if not says(text, STILL_WORDS):
        note += 40 * max(0.08 - measures["amplitude"], 0) / 0.08
    if not says(text, FALL_WORDS):
        # The body tilts without the prompt asking for it: somersault, lying model.
        note += 0.8 * max(measures.get("tilt", 0) - 45, 0)
    if says(text, "forward") and not says(text, FALLING_WORDS):
        # "advance": must cover ground (0.4 height for a walk, 0.8 for a run), straight ahead.
        need = 0.8 if says(text, "run") else 0.4
        note += 60 * max(need - measures["travel"], 0) / need
        if measures.get("heading") is not None:
            note += 15 * min(abs(measures["heading"]), 90) / 90
    if "in place" in text:
        note += 30 * max(measures["travel"] - 0.25, 0)
    return round(float(note), 2)
