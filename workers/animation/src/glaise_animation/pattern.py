"""Validate a portable garment pattern before starting Blender."""

import json

from glaise_worker import InvalidParams

BASES = (
    "upper",
    "lower",
    "head",
    "back",
    "hat",
    "shirt",
    "pants",
    "coat",
    "dress",
    "suit",
    "custom",
)


SHAPES = {
    "neckline": ["crew", "v", "boat", "slit"],
    "hem": ["crop", "curved"],
    "sleeveShape": ["bell", "bishop"],
    "legShape": ["straight", "wide", "bootcut", "flare"],
    "skirtShape": ["circle", "aline", "maxi", "trumpet"],
}


def parse_pattern(raw):
    try:
        if len(raw) > 32768:
            raise ValueError("file exceeds 32 KiB")
        spec = json.loads(raw)
        if not isinstance(spec, dict) or spec.get("version") != 1 or spec.get("base") not in BASES:
            raise ValueError("unknown base or version")
        for key, choices in SHAPES.items():
            if key in spec and spec[key] not in choices:
                raise ValueError(f"unknown {key}")
        if not 0 <= spec.get("sleeve", 1) <= 1:
            raise ValueError("sleeve must be between zero and one")
        for key in ("open", "hood", "collar", "cuffs", "belt"):
            if key in spec and not isinstance(spec[key], bool):
                raise ValueError(f"{key} must be a boolean")
        panels = spec.get("panels", [])
        if (
            not isinstance(panels, list)
            or len(panels) > 24
            or (spec["base"] == "custom" and not panels)
        ):
            raise ValueError("expected up to 24 panels and at least one for a custom pattern")
        for panel in panels:
            if "rigid" in panel and not isinstance(panel["rigid"], bool):
                raise ValueError("rigid must be a boolean")
            if panel.get("region", "body") not in (
                "body",
                "head",
                "left_arm",
                "right_arm",
                "left_leg",
                "right_leg",
            ):
                raise ValueError("unknown fitting region")
            points = panel["points"]
            if not 3 <= len(points) <= 32 or len(set(map(tuple, points))) != len(points):
                raise ValueError("a panel needs 3 to 32 distinct points")
            for u, v in points:
                if not (0 <= u <= 1 and 0 <= v <= 1):
                    raise ValueError("panel coordinates must be between zero and one")
            if any(type(i) is not int or not 0 <= i < len(points) for i in panel.get("pins", [])):
                raise ValueError("unknown pin")
        used = set()
        for a, i, b, j in spec.get("seams", []):
            if a == b:
                raise ValueError("sew two different panels")
            for p, e in ((a, i), (b, j)):
                if not (
                    type(p) is int
                    and 0 <= p < len(panels)
                    and type(e) is int
                    and 0 <= e < len(panels[p]["points"])
                    and (p, e) not in used
                ):
                    raise ValueError("unknown or already sewn panel edge")
                used.add((p, e))
        return spec
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise InvalidParams(f"Invalid garment pattern: {error}") from error


# Keep the categories used by the Textile library in sync with ui/src/lib/stage/pattern.ts.
COVERAGE = {
    "upper": ("upper",),
    "lower": ("lower",),
    "head": ("head",),
    "hat": ("head",),
    "back": ("back", "upper"),
    "shirt": ("upper",),
    "pants": ("lower",),
    "dress": ("upper", "lower"),
    "coat": ("upper", "lower"),
    "suit": ("upper", "lower"),
}


def validate_slot(spec, slot):
    zones = COVERAGE.get(spec["base"], (slot,))
    if zones[0] != slot:
        raise InvalidParams(f"The {spec['base']} cut belongs to {zones[0]}, not {slot}")
    if spec.get("hood"):
        if "upper" not in zones and "back" not in zones:
            raise InvalidParams("An attached hood needs an upper-body or back cut")
        zones = (*zones, "head")
    allowed = {"body"} if any(zone != "head" for zone in zones) else set()
    if "head" in zones:
        allowed.add("head")
    if "upper" in zones or "back" in zones:
        allowed.update(("left_arm", "right_arm"))
    if "lower" in zones:
        allowed.update(("left_leg", "right_leg"))
    for panel in spec.get("panels", []):
        region = panel.get("region", "body")
        if region not in allowed or (
            region == "body" and slot == "lower" and any(v > 0.70 for _, v in panel["points"])
        ):
            raise InvalidParams("A panel is fitted outside the garment's body zones")
