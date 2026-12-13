"""Prepare the armature motion for cloth simulation without changing the exported clip."""

import numpy as np


def motion_guides(base, skin, bones, arms, pins):
    """Keep limb guides separate from hard supports and freely hanging cloth."""
    guided = pins <= 0.5
    if base in ("shirt", "coat", "dress"):
        # Use the weights of the original cut. After draping, a front panel
        # can be closer to a forearm or thigh than to the torso.
        arm_share = skin[:, [name in arms for name in bones]].sum(axis=1)
        guided &= arm_share > 0.4
    return guided


def fitted_positions(simulated, skinned):
    """Preserve folds and ease in metres, damping only large excursions from a limb."""
    delta = simulated - skinned
    distance = np.linalg.norm(delta, axis=1, keepdims=True)
    # Leave the first 25 mm untouched. Ease smoothly towards 55 mm so a caught
    # sleeve cannot stretch indefinitely or snap as it crosses the threshold.
    excess = np.maximum(distance - 0.025, 0.0)
    limited = 0.025 + 0.030 * np.tanh(excess / 0.030)
    return skinned + delta * np.minimum(1.0, limited / np.maximum(distance, 1e-8))


def _fcurves(obj):
    """The F-curves of the action of `obj`, whether actions are layered (Blender 4.4+) or not."""
    data = obj.animation_data
    action = data.action
    if getattr(action, "layers", None) and len(action.layers):
        from bpy_extras import anim_utils

        bag = anim_utils.action_get_channelbag_for_slot(action, data.action_slot)
        return list(bag.fcurves) if bag else []
    return list(action.fcurves)


def _rest_value(path, index, first):
    if path.endswith("rotation_quaternion"):
        # Both signs of the identity represent rest. Match the first quaternion's
        # hemisphere so linear interpolation never takes a limb the long way round.
        if index == 0:
            return -1.0 if first < 0 else 1.0
        return 0.0
    if path.endswith("scale"):
        return 1.0
    if path.endswith(("location", "rotation_euler")):
        return 0.0
    return None


def settle_clip(armature, settle):
    """Start the clip from the rest pose: `settle` frames to reach its first pose, as many to
    hold it while the cloth comes to rest, then the clip. Returns the original action, the one
    played, the range of the clip and the number of frames before it."""
    data = armature.animation_data
    original = data.action
    working = original.copy()
    data.action = working
    start, end = (round(x) for x in original.frame_range)
    before = 2 * settle
    for curve in _fcurves(armature):
        first = curve.evaluate(start)
        for point in curve.keyframe_points:
            point.co.x += before
            point.handle_left.x += before
            point.handle_right.x += before
        rest = _rest_value(curve.data_path, curve.array_index, first)
        if curve.data_path.startswith("pose.bones") and rest is not None:
            curve.keyframe_points.insert(start, rest, options={"FAST"})
        curve.keyframe_points.insert(start + settle, first, options={"FAST"})
        for point in curve.keyframe_points:
            point.interpolation = "LINEAR" if point.co.x < start + before else point.interpolation
        curve.update()
    return original, working, start, end, before
