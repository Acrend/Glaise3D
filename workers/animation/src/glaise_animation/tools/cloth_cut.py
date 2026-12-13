"""Cut profiles in the normalized coordinates of the resting body."""

import numpy as np


def spine_centre(joints):
    """Estimate the midline independently of mesh density and outlying joints."""
    return float(np.median(np.asarray(joints)[:, 0]))


def collar_roots(offsets, height):
    """Classify comparable left and right branches together near the shoulder threshold."""
    widths = {name: abs(x) for name, x in offsets.items()}
    if len(offsets) == 2:
        left, right = offsets.values()
        if left * right < 0 and abs(left + right) < 0.03 * height:
            widths = dict.fromkeys(offsets, abs(left - right) / 2)
    return {name for name, width in widths.items() if width < 0.12 * height}


def neckline_field(points, neck, height, style):
    """Signed distance to the cut, positive on cloth. The rig faces negative Y."""
    x, y, z = (points - neck).T / height
    # Keep a shallow nape even on a deep V. Blend across the shoulder line.
    front = np.clip(0.5 - y / 0.045, 0, 1)
    width = {"boat": 0.072, "crew": 0.041}.get(style, 0.048)
    depth = {"boat": 0.024, "crew": 0.032, "v": 0.093}.get(style, 0.042)
    side = abs(x) / width
    curve = np.maximum(0, 1 - side**2)
    if style == "v":
        curve = np.maximum(0, 1 - side)
    drop = (1 - front) * (-0.008) + front * depth * curve
    opening = np.maximum(abs(x) - width, -drop - z)
    if style == "slit":
        slit = np.maximum.reduce([abs(x) - 0.008, -0.095 - z, y])
        opening = np.minimum(opening, slit)
    return opening * height


def extra_room(design, anatomy, arm, reach, cuff, z, leg_bottom):
    """Spread a sleeve towards the wrist or a trouser leg below the knee."""
    room = np.zeros_like(z)
    if cuff > 0:
        t = np.clip(reach / cuff, 0, 1)
        if design.get("sleeveShape") == "bell":
            room[arm] = 0.036 * t[arm] ** 2
        if design.get("sleeveShape") == "bishop":
            room[arm] = 0.014 * np.sin(np.pi * t[arm]) ** 2
    leg = design.get("legShape")
    if leg and design["base"] in ("pants", "suit"):
        start = anatomy.hip_z if leg in ("wide", "straight") else anatomy.knee_z
        t = np.clip((start - z) / max(start - leg_bottom, 0.01), 0, 1)
        spread = {"wide": 0.033, "straight": 0.014, "bootcut": 0.021, "flare": 0.044}
        room[~arm] = spread[leg] * t[~arm]
    return room * anatomy.height
