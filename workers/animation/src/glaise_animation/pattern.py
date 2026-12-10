"""Validate a portable garment pattern before starting Blender."""

import json

from glaise_worker import InvalidParams

BASES = ("upper", "lower", "head", "back", "shirt", "pants", "coat", "dress", "suit", "custom")


def parse_pattern(raw):
    try:
        if len(raw) > 32768:
            raise ValueError("file exceeds 32 KiB")
        spec = json.loads(raw)
        if not isinstance(spec, dict) or spec.get("version") != 1 or spec.get("base") not in BASES:
            raise ValueError("unknown base or version")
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
