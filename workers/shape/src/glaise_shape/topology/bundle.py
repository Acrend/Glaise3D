"""The bundle the three jobs of a head study pass to each other, `topology.json`.

A step of a chain receives one file of its parent (ADR 0022): the bundle names the others. Paths
are relative to the data directory, like the parameters of a task. `shape.topology_prepare`
writes it without drawings, `image.topology` adds them, `shape.topology_build` reads it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

FORMAT = "glaise3d.topology/1"
BUNDLE_FILE = "topology.json"
SETTINGS_FILE = "settings.json"
DATA_FILE = "topology.npz"
FACE_FILE = "face.png"
ROLES = ("cage", "contour", "front")


@dataclass
class Request:
    """A render the image model is asked to draw over, with the prompt of `role`, at `size`."""

    role: str
    view: int
    render: str
    size: int


@dataclass
class Drawing:
    """What the image model drew over the render of `view` for `role`, saved at 1024 pixels."""

    role: str
    view: int
    picture: str


@dataclass
class Bundle:
    model: str  # the GLB that is studied
    settings: str  # cameras and lengths of the study
    data: str  # depth buffers, the common disk, the head
    face: str  # the textured front picture the face detector reads
    requests: list[Request] = field(default_factory=list)
    drawings: list[Drawing] | None = None  # absent until the image model drew

    def dumps(self) -> str:
        data: dict[str, Any] = {
            "format": FORMAT,
            "model": self.model,
            "settings": self.settings,
            "data": self.data,
            "face": self.face,
            "requests": [r.__dict__ for r in self.requests],
        }
        if self.drawings is not None:
            data["drawings"] = [d.__dict__ for d in self.drawings]
        return json.dumps(data, indent=1)

    @staticmethod
    def loads(text: str) -> Bundle:
        """Read a bundle. Raises `ValueError` for anything else."""
        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError("it is not JSON") from error
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise ValueError(f"it is not a {FORMAT} bundle")
        try:
            requests = [
                Request(str(r["role"]), _view(r["view"]), str(r["render"]), int(r["size"]))
                for r in data["requests"]
            ]
            drawings = None
            if data.get("drawings") is not None:
                drawings = [
                    Drawing(str(d["role"]), _view(d["view"]), str(d["picture"]))
                    for d in data["drawings"]
                ]
            bundle = Bundle(
                model=_path(data["model"]),
                settings=_path(data["settings"]),
                data=_path(data["data"]),
                face=_path(data["face"]),
                requests=requests,
                drawings=drawings,
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"it lacks a field or one is wrong: {error}") from error
        for item in [*bundle.requests, *(bundle.drawings or [])]:
            if item.role not in ROLES:
                raise ValueError(f"it names an unknown drawing role {item.role!r}")
        return bundle

    def drawing(self, role: str, view: int) -> str | None:
        """The path of the drawing of `role` for `view`, or None."""
        for found in self.drawings or []:
            if (found.role, found.view) == (role, view):
                return found.picture
        return None


def _view(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"a view must be a whole number, got {value!r}")
    return value


def _path(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"a path must be text, got {value!r}")
    return value
