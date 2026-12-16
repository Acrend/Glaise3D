"""Parameters of the image worker's tasks. The SDK turns each class into the JSON Schema of the
manifest and checks requests against it, so a wrong value is refused before a model is loaded."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from . import prompts

# Multiples of 16: the model works on latents 16 times smaller than the picture.
SIZE = {"minimum": 256, "maximum": 2048, "multiple_of": 16}
SEED = {"minimum": 0, "maximum": 4294967295, "description": "Drawn at random when absent"}
SOURCE = {
    "min_length": 1,
    "description": "Path of a picture artefact, relative to the data directory.",
}
Pose = Literal["a", "t", "original"]
POSE = {"description": "Arms 30 degrees from the body (a), horizontal (t), or as in the photo"}
Role = Literal[
    "body", "head_hair", "head", "hair", "torso", "legs", "arm", "hand", "foot", "garment", "object"
]


@dataclass
class GenerateParams:
    prompt: str = field(metadata={"min_length": 1, "description": "What to draw"})
    framing: Literal["auto", "object", "character", "creature", "none"] = field(
        default="auto",
        metadata={
            "description": (
                "Words added to the prompt so that the picture suits the 3D step; "
                "auto chooses from the prompt."
            )
        },
    )
    # Absent, the size follows the framing: portrait for a character, square otherwise.
    width: int | None = field(default=None, metadata={**SIZE, "description": "Width in pixels"})
    height: int | None = field(default=None, metadata={**SIZE, "description": "Height in pixels"})
    seed: int | None = field(default=None, metadata=SEED)


@dataclass
class EditParams:
    image: str = field(metadata=SOURCE)
    instruction: str = field(
        metadata={"min_length": 1, "description": "What to change, for example: remove the hat"}
    )
    seed: int | None = field(default=None, metadata=SEED)

    def __post_init__(self) -> None:
        # "..." passes the length check but leaves nothing to ask for.
        if not prompts.edit_instruction(self.instruction):
            raise ValueError("`instruction` must say what to change")


@dataclass
class HeadParams:
    head: str = field(
        metadata={
            "min_length": 1,
            "description": (
                "Path of the `head.json` bundle of `shape.head_cut`, relative to the data "
                "directory: it names the drawing of the head to draw again."
            ),
        }
    )
    seed: int | None = field(default=None, metadata=SEED)
    strength: float = field(
        default=prompts.HEAD_STRENGTH,
        metadata={
            "minimum": 0.5,
            "maximum": 1.0,
            "description": (
                "How much of the drawing of the head is drawn again, from 0.5 (its layout and "
                "outline kept, only the detail redrawn) to 1 (drawn from noise, the pictures as "
                "references only). FLUX 3 only; FLUX 2 always draws from noise."
            ),
        },
    )


@dataclass
class TopologyParams:
    topology: str = field(
        metadata={
            "min_length": 1,
            "description": (
                "Path of the `topology.json` bundle of `shape.topology_prepare`, relative to the "
                "data directory: it names the renders to draw over."
            ),
        }
    )
    seed: int = field(
        default=0,
        metadata={
            "minimum": 0,
            "maximum": 4294967295,
            "description": "The seed of every drawing of the study",
        },
    )


@dataclass
class CharacterParams:
    image: str = field(metadata=SOURCE)
    subject: str = field(
        default="",
        metadata={"description": "Who to take from the picture, for example: the man on the left"},
    )
    precision: str = field(default="", metadata={"description": "A detail to add to the request"})
    pose: Pose = field(default="a", metadata=POSE)
    keep_held: bool = field(
        default=False, metadata={"description": "Keep what the person holds in their hands"}
    )
    seed: int | None = field(default=None, metadata=SEED)


@dataclass
class ViewParams:
    image: str = field(metadata={**SOURCE, "description": "Path of the front of the sheet."})
    view: Literal["back", "left", "right"]
    pose: Pose = field(default="a", metadata=POSE)
    seed: int | None = field(default=None, metadata=SEED)


@dataclass
class PieceParams:
    image: str = field(metadata={**SOURCE, "description": "Path of the picture of the character."})
    role: Role
    what: str = field(
        default="", metadata={"description": "The garment or object to draw, for those roles"}
    )
    prompt: str = field(
        default="", metadata={"description": "A text that replaces the role's own request"}
    )
    seed: int | None = field(default=None, metadata=SEED)
