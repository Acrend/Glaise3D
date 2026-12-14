"""The texts given to the image model, and the sizes that go with them. No torch, no files.

Every text here was tuned on the prototype (see the 0.6 study of the prototype) and is copied from
its code word for word: a changed comma changes the pictures. The texts are in English because the
model follows English best; what the user wrote is slipped into them as it is.

Four families:

- framing: the sentence added to a prompt so that the picture suits the 3D step;
- edit: change one thing in a picture and keep everything else;
- character sheet: from any photograph, one person alone, full body, front view, then the back
  and the two profiles drawn from that front;
- pieces: one part of a character redrawn alone (a headless body, a head, the hair...), so that
  each part becomes its own 3D model.

And the drawings that the redrawn head and the head topology study ask for.
"""

from __future__ import annotations

import colorsys
import math
import re
from collections.abc import Iterable
from typing import Any

# ─── Framing ────────────────────────────────────────────────────────────────────────────────────

OBJECT_SUFFIX = (
    "Single object, centered, entire object visible in frame, three-quarter view, "
    "plain uniform light grey studio background, soft even lighting, no cast shadow, "
    "no text, product render."
)
# A character: strict front view and a symmetric pose (for the rig), clean flat colours. Ink
# lines, scratches and painted highlights in the picture end up as smudges in the 3D texture.
CHARACTER_SUFFIX = (
    "Single character, full body from head to toe, centered, strict front view facing "
    "the camera, symmetrical A-pose, arms straight and away from the body, legs slightly "
    "apart, both feet flat on the same line, empty open hands, neutral expression. "
    "Clean 3D game character render, smooth solid-color materials with crisp boundaries, "
    "no ink outlines, no sketch lines, no scratches, no painted highlights, no flames, "
    "no smoke, no glow, no particles or magic effects, flat even lighting, no cast shadow, "
    "plain uniform light grey studio background, no text."
)
# A four-legged creature: three-quarter view (from the front the body is hidden), but the head in
# line with the body. With the head turned to the camera, the 3D model came out half picture,
# half invented texture.
CREATURE_SUFFIX = (
    "Single creature, entire body visible in frame from nose to tail tip, centered, side "
    "three-quarter view, head facing straight ahead in line with the body, not turned toward the "
    "camera, neutral symmetric standing pose, all four legs visible and apart, mouth closed, clean "
    "3D game creature render, flat even lighting, no cast shadow, plain uniform light grey studio "
    "background, no text."
)
SUFFIXES = {
    "object": OBJECT_SUFFIX,
    "character": CHARACTER_SUFFIX,
    "creature": CREATURE_SUFFIX,
    "none": "",
}

CREATURE_WORDS = re.compile(
    r"\b(creature|cr[eé]ature|quadruped|quadrup[eè]de|four legs|quatre pattes|wolf|loup|fox|"
    r"renard|kitsune|cat|chat|dog|chien|"
    r"dragon|horse|cheval|lion|tiger|tigre|bear|ours|deer|cerf|boar|sanglier|lizard|l[eé]zard|"
    r"chimera|chim[eè]re|"
    r"griffin|griffon|beast|b[eê]te|panther|panth[eè]re|rat|mouse|souris|rabbit|lapin)s?\b",
    re.IGNORECASE,
)
# These words name a standing character, except right after "de ", "d'" or "of ", where the word
# is not counted: in "épée de chevalier" and "sword of knight" it describes an object. With an
# article in between it is counted again: "sword of a knight" is a character, as "a knight's
# sword" is.
CHARACTER_WORDS = re.compile(
    r"(?<!\bde )(?<!\bd')(?<!\bof )\b(character|personnage|humano[iï]de?|human|humaine?|wom[ae]n|"
    r"m[ae]n|girl|boy|femme|homme|fille|gar[cç]on|"
    r"lady|guy|witch|sorci[eè]re?|wizard|mage|magicien(ne)?|sorcerer|sorceress|knight|"
    r"chevali[eè]re?|"
    r"warrior|guerri[eè]re?|soldier|soldat|paladin|archer|assassin|ninja|samura[iï]|samoura[iï]|"
    r"viking|"
    r"hero|heroine|h[eé]ros|h[eé]ro[iï]ne|princess|princesse|prince|king|queen|roi|reine|elf|"
    r"elfe|orc|orque|"
    r"dwarf|nain|goblin|gobelin|demon|d[eé]mon|angel|ange|vampire|zombie|cyborg|android|"
    r"andro[iï]de|"
    r"astronaut|astronaute|monk|moine|priest|pr[eê]tre|druid|druide|barbarian|barbare|avatar|"
    r"a[- ]pose|t[- ]pose)s?\b",
    re.IGNORECASE,
)

# A full-body character uses only a vertical band of a square picture: in portrait, the same
# pixels go to the subject instead of the background.
PORTRAIT = (832, 1248)
SQUARE = (1024, 1024)


def resolve_framing(framing: str, prompt: str) -> str:
    """The framing to apply: `auto` reads the prompt, any other value is kept."""
    if framing != "auto":
        return framing
    # "penguin knight", "goblin": a standing character wins; else a four-legged beast has its own.
    if CHARACTER_WORDS.search(prompt):
        return "character"
    return "creature" if CREATURE_WORDS.search(prompt) else "object"


def framed_prompt(prompt: str, framing: str) -> str:
    """The prompt with the suffix of a resolved framing (`none` adds nothing)."""
    prompt = prompt.strip()
    suffix = SUFFIXES[framing]
    return f"{prompt.rstrip('.')}. {suffix}" if suffix else prompt


def framing_size(framing: str) -> tuple[int, int]:
    """(width, height) for a resolved framing: portrait for a character, square otherwise."""
    return PORTRAIT if framing == "character" else SQUARE


# ─── Edit ───────────────────────────────────────────────────────────────────────────────────────

EDIT_PROMPT = (
    "Edit the image: {instruction}. Keep everything else exactly the same: same subject, same "
    "pose, same framing, same art style, same colours and the same plain background."
)
EDIT_MAX_PIXELS = 1_600_000


def edit_instruction(instruction: str) -> str:
    """The instruction as it goes into the prompt: trimmed, without its final full stops."""
    return instruction.strip().rstrip(".")


def edit_prompt(instruction: str) -> str:
    return EDIT_PROMPT.format(instruction=edit_instruction(instruction))


def edit_size(width: int, height: int) -> tuple[int, int]:
    """The shape of the source, at most about 1.6 million pixels, sides in multiples of 16.

    Rounding and the 256 minimum can exceed the cap by a little: the prototype did the same.
    """
    k = min(1.0, math.sqrt(EDIT_MAX_PIXELS / (width * height)))
    return max(256, round(width * k / 16) * 16), max(256, round(height * k / 16) * 16)


# ─── Head ──────────────────────────────────────────────────────────────────────────────────────

# The head of a 3D character drawn alone, to be drawn again sharp and laid back onto the model
# (ADR 0055). Everything must stay where it is, or the projection puts the eyes beside the eyes:
# the instruction asks for detail, never for a change. Drawn outlines are refused, because the
# projection would paint them onto the texture as dark strokes. 768 pixels is the most an edit of
# FLUX 3 Klein INT8 took on an 8 GB card (1024 ran out of memory).
HEAD_PROMPT = (
    "Turn this blurry 3D render of a head into a sharp, clean, highly detailed picture of the same "
    "head, in the same art style: crisp eyes, sharp hair strands, clean details, no drawn "
    "outlines. Keep exactly the same outline, the same head angle, the same position and size of "
    "the eyes, nose, mouth and ears, the same colours and the same plain background."
)
HEAD_WITH_SOURCE_PROMPT = (
    "Image 1 is a blurry 3D render of a head; image 2 is the original picture of the same head, "
    "framed the same way. Draw image 1 again as a sharp, clean, highly detailed picture: keep "
    "exactly its outline, its head angle, the position and size of its eyes, nose, mouth and "
    "ears, and its plain background; take the face, the eyes, the colours, the hair and the "
    "detail from image 2. No drawn outlines, nothing that is in neither image."
)
HEAD_SIZE = (768, 768)
# How much of the render FLUX 3 draws again (ADR 0055). With its 8 steps and their shift, 0.985
# runs the last 7, from a noise level of 0.98: the outline of the render is kept, and features its
# texture hides (eyes under a fringe) are drawn from the source picture. Measured on 2026-12-08 on
# two characters: at 1 the source picture takes over the layout; at 0.96 and below the render
# changes less, and at 0.92 barely. The studio lets the person choose it.
HEAD_STRENGTH = 0.985


# ─── Head topology study ───────────────────────────────────────────────────────────────────────

# The head topology study (ADR 0067) asks the model to draw over grey renders of a head: a sparse
# cage of quads on nine views round it, the contour loops of the features on the front and the
# profiles, and one detailed front wireframe, where the mouth is read. The texts are those of the
# retopology lab of 14 December 2026, word for word; the renders are drawn at the size the bundle
# asks for (768 or 1024) and the drawings are saved at the size of the render.
TOPOLOGY_PROMPTS = {
    "cage": (
        "Convert the visible surface of this exact 3D head into a very sparse professional "
        "retopology base cage. Only 300 large simple quads over the entire head. Very few thin "
        "black lines on light grey, extremely low poly. One or two continuous concentric edge "
        "loops per visible feature, wide evenly spaced rows following the forms. Keep the "
        "camera, shape, crop and silhouette exactly unchanged. No added features, no texture, "
        "pure white background."
    ),
    "contour": (
        "Draw only the main contour loops on the grey sculpture, like a retopology planning "
        "sketch. Trace a few unbroken thin black closed outlines around each visible anatomical "
        "feature and the major masses of hair. Concentric nested contours following the forms. "
        "Leave broad empty grey areas between curves. No grid, no cross lines, no shading "
        "strokes, no text. Do not invent features. Same grey object, exact same view, framing, "
        "shape and scale, white background."
    ),
    "front": (
        "Draw the retopology wireframe a professional character artist would model for "
        "animation over this 3D render of a head: an all-quad low-poly mesh with evenly sized "
        "quads, drawn as thin black edges over a flat light grey surface. Concentric edge loops "
        "around each eye and around the mouth, loops along the nose, the jaw and the brow, edge "
        "rings around the neck; the edges follow the forms. Few lines, large quads, no shading, "
        "no texture, no floor, no shadow: a pure white background everywhere. Do not add "
        "anything that is not in the render. Keep the camera, the pose and the silhouette "
        "exactly the same."
    ),
}


# ─── Character sheet ────────────────────────────────────────────────────────────────────────────

SHEET_SIZE = PORTRAIT
BACKGROUND = (
    "Plain light grey background, soft even studio lighting, no cast shadow, no text, no watermark."
)
POSES = {
    "a": "standing straight in a neutral A-pose: both arms straight and held away from the body at "
    "about thirty degrees, hands open with the fingers slightly apart, legs straight and slightly "
    "apart",
    "t": "standing straight in a T-pose: both arms straight and raised horizontally to the sides, "
    "hands open with the palms down, legs straight and slightly apart",
    "original": "in the same pose and attitude as in the photo",
}
SUBJECT_MAX = 200
PRECISION_MAX = 300


def clean_text(text: str, limit: int = SUBJECT_MAX) -> str:
    """What the user wrote, ready to slip into a prompt: one line, no braces nor double quotes.

    The order is the prototype's: the final full stops go before the cut to `limit`.
    """
    text = re.sub(r'[{}"\\]', " ", text or "")
    return re.sub(r"\s+", " ", text).strip().rstrip(".")[:limit]


def front_prompt(
    subject: str = "", pose: str = "a", keep_held: bool = False, precision: str = ""
) -> str:
    """The front picture of the sheet, drawn from the photograph; `subject` says who it is."""
    subject, precision = clean_text(subject), clean_text(precision, PRECISION_MAX)
    who = (
        f"From the reference photo, take only this person: {subject}. Ignore everyone and "
        "everything else in the photo. "
        if subject
        else "Take the character of the reference image. "
    )
    hands = (
        "Keep what the person is holding, in the same hand. "
        if keep_held
        else "Empty hands: remove anything the person is holding. "
    )
    return (
        who + "Redraw this person alone as a full-body character reference sheet image: the whole "
        "body from the top of the head down to the feet, both feet fully visible, strict front "
        f"view facing the camera, {POSES.get(pose, POSES['a'])}. "
        "Exactly the same person: same face, same hairstyle and hair colour, same skin tone, same "
        "body shape, and the same outfit with the same colours, materials, patterns and details "
        "as in the photo. "
        "Complete what the photo does not show (lower legs, feet, shoes, hidden parts of the "
        "outfit) so that it matches the visible part of the outfit. " + hands + "Neutral relaxed "
        "face, mouth closed, head straight, eyes looking at the camera. "
        "Same realism and rendering style as the reference. "
        + (precision + ". " if precision else "")
        + "The person is alone, centred, and fills most of the height of the image, with a small "
        "margin above the head and below the feet. " + BACKGROUND
    )


# Saying "the same character seen from behind" was not enough on the prototype's bench: the model
# copied the front body and turned only the head. It has to be told to TURN the character, and
# what can and cannot be seen from that side.
VIEWS = {
    "back": (
        "Turn the character around: the same character rotated 180 degrees, photographed from "
        "behind. A strict back view: we see the back of the head and the hair falling down the "
        "back, the back of the outfit, the backs of the arms and of the hands, the backs of the "
        "knees, the calves and the heels of the shoes, which point toward the camera. The face, "
        "the chest and every front detail of the outfit (neckline, jewellery, zipper, buttons) "
        "are not visible. {arms}"
    ),
    "left": (
        "Turn the character a quarter turn: the same character rotated 90 degrees, a strict side "
        "view in profile. The whole body faces the left edge of the image: head, chest, hips, "
        "knees and both feet all point to the left. We see one side only: one ear, one eye, one "
        "shoulder, {arms}the legs one behind the other, the shoes from the side. "
    ),
    "right": (
        "Turn the character a quarter turn: the same character rotated 90 degrees, a strict side "
        "view in profile. The whole body faces the right edge of the image: head, chest, hips, "
        "knees and both feet all point to the right. We see one side only: one ear, one eye, one "
        "shoulder, {arms}the legs one behind the other, the shoes from the side. "
    ),
}
VIEW_ARMS = {
    "back": "Arms straight, held away from the body. ",
    "left": "one arm hanging straight down along the body, ",
    "right": "one arm hanging straight down along the body, ",
}
SAME = (
    "Exactly the same person and the same outfit as in the reference image: same hair, same skin "
    "tone, same body shape, same clothes, colours, materials and shoes. Full body from head to "
    "feet, centred, same size in the image as in the reference. "
)


def view_prompt(view: str, pose: str = "a") -> str:
    """A back or profile view, drawn from the front picture of the sheet."""
    arms = VIEW_ARMS[view] if pose in ("a", "t") else ""
    return VIEWS[view].format(arms=arms) + SAME + BACKGROUND


# ─── Pieces ─────────────────────────────────────────────────────────────────────────────────────

PIECE_SIZE = SQUARE
STYLE = (
    "Same art style, same colours, same materials and same proportions as the character in the "
    "reference image. Plain light grey background, soft even studio lighting, no shadow on the "
    "background, no text."
)
ISOLATE = (
    "Isolated single piece, nothing else in the image, centered and filling most of the frame "
    "with a small margin, clean cut surfaces. "
)
# The role texts, each ending in a space before STYLE. {key} is the hair mannequin's colour,
# {what} the garment or object the user named.
#
# The head with its hair, the hair, the torso, the legs and the foot are not worded as the
# prototype worded them. Its texts were tuned on another image model; FLUX.2 klein 4B draws what
# a text names, even to say it must be kept "if present" or left out: a list of headwear gave
# every head headphones and horns, and a list of what the legs must not show gave the whole
# body. The head with its hair and the foot say what to draw and name nothing else. The hair,
# the torso and the legs are worded as an instruction, as for an edit: what to remove or
# replace, then what to keep. On six characters a description gave a bust with its head for the
# torso, the same bob wig for every hair, and trousers of the colour of the jacket for the
# legs; the instruction kept the hairstyle, the torso alone and the legs as they are. No
# wording tried gave the foot the colours of the shoe every time, and the bald head loses a
# beard.
PIECES = {
    "body": (
        "Only the body of the character from the reference image, without its head: everything "
        "from the base of the neck down to the feet, same clothes, same pose with the arms away "
        "from the body, full body front view. The neck is cut flat at its very base, level with "
        "the collar, and the cut is closed by a flat patch of skin: no neck stump rising above "
        "the collar, and no hole or dark opening where the neck was. No head, no face, no hair, "
        "nothing above the neck. "
    ),
    "head_hair": (
        "Only the head and neck of the character from the reference image: same face, same eyes, "
        "same hairstyle, same ears, wearing on its head only what it wears in the reference "
        "image. The neck is a bare stump of skin cut cleanly at its base, without shoulders and "
        "without clothing. Strict front view, facing the camera, head straight and upright. "
        + ISOLATE
    ),
    "head": (
        "Only the bald head and neck of the character from the reference image: same face, same "
        "eyes, same skin tone, completely bald smooth scalp with no hair at all, neck cut cleanly "
        "at its base, no shoulders, no bust, no collar, no clothing, no base or stand. Strict "
        "front view, facing the camera, head straight. " + ISOLATE
    ),
    # The hair is worn by a mannequin head of a bright colour: without a head inside, the 3D model
    # makes only the front half of the wig. The colour is one the character does not wear, so
    # that the assembly can remove everything of that colour.
    "hair": (
        "Replace the face, the ears and the neck of the character from the reference image with "
        "a featureless smooth mannequin head painted in flat solid {key}, and remove everything "
        "below the neck. Keep the hair exactly as it is: the same hairstyle, the same colour, "
        "the same length. Front view. " + ISOLATE
    ),
    "torso": (
        "Remove the head, the neck, both arms and everything below the belt of the character "
        "from the reference image. Keep only its chest and belly, with the same clothes, in the "
        "same front view. The openings at the neck, at both shoulders and at the waist are cut "
        "flat. " + ISOLATE
    ),
    "legs": (
        "Remove the head, the arms and the whole upper body of the character from the reference "
        "image, with its clothes, down to the belt. Keep only what is below the belt: its two "
        "legs exactly as they are, same clothes, same colours, standing straight in the same "
        "front view. The waist is cut flat. " + ISOLATE
    ),
    "arm": (
        "Only one single right arm of the character from the reference image, from the shoulder "
        "to the wrist, hanging straight down, cut cleanly at the shoulder and at the wrist, no "
        "hand, no body. " + ISOLATE
    ),
    "hand": (
        "Only one single right hand of the character from the reference image, open and relaxed "
        "with the five fingers slightly apart, cut cleanly at the wrist, no arm, no sleeve. "
        + ISOLATE
    ),
    "foot": (
        "Only one single shoe of the character from the reference image, shown alone like a shoe "
        "in a shop: the right shoe, standing upright on its sole, ending in a clean flat cut at "
        "the ankle. Three-quarter front view. " + ISOLATE
    ),
    "garment": (
        "Only this garment of the character from the reference image, shown alone as if worn by "
        "an invisible body: {what}. No body, no skin, no head, no mannequin. " + ISOLATE
    ),
    "object": (
        "Only this object of the character from the reference image, shown alone: {what}. No "
        "hand, no body. Three-quarter view. " + ISOLATE
    ),
}
# What goes in {what} when the user named nothing: the role's label.
DEFAULT_WHAT = {"garment": "Garment", "object": "Held object or accessory"}
# One piece serves twice: the other side is its mirror image.
MIRRORED = frozenset({"arm", "hand", "foot"})
# Ready-made sets. The default (body, and head with its hair) tied with the one-block model on
# the prototype's bench, where the three pieces lost whenever the head wore something.
SETS = {
    "outfit": ("body", "head_hair"),
    "mannequin3": ("body", "head", "hair"),
    "detail7": ("head", "hair", "torso", "legs", "arm", "hand", "foot"),
}


def piece_prompt(role: str, what: str = "", custom: str = "", key: str | None = None) -> str:
    """The whole prompt of one piece. A custom text replaces the role's, the style stays."""
    if custom.strip():
        return custom.strip().rstrip(".") + ". " + STYLE
    text = PIECES[role]
    if "{what}" in text:
        text = text.replace("{what}", what.strip().rstrip(".") or DEFAULT_WHAT[role])
    if "{key}" in text:
        text = text.replace("{key}", KEYS[key or "green"][0])
    return text + STYLE


def needs_key(role: str, custom: str = "") -> bool:
    """Only the catalogue's hair prompt puts the hair on a coloured mannequin."""
    return role == "hair" and not custom.strip()


# Possible mannequin colours: the name given to the model, the hue in degrees. Order matters:
# on a tie the first one wins.
KEYS = {
    "green": ("bright green", 120.0),
    "magenta": ("bright magenta", 300.0),
    "blue": ("bright pure blue", 240.0),
}
KEY_SAMPLE_SIDE = 256  # the picture is read as a thumbnail: counting colours needs no detail


def free_key(pixels: Iterable[tuple[int, int, int]]) -> str:
    """The mannequin colour least present among RGB pixels (0 to 255): a green orc gets magenta.

    Every pixel with some colour counts, dull ones too: olive orc skin is enough to rule out green.
    """
    counts = dict.fromkeys(KEYS, 0)
    for r, g, b in pixels:
        hue, saturation, value = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if saturation <= 0.12 or value <= 0.12:
            continue
        for name, (_, key_hue) in KEYS.items():
            if abs((hue * 360 - key_hue + 180) % 360 - 180) < 60:
                counts[name] += 1
    return min(counts, key=counts.__getitem__)  # `min` keeps the first of equal counts


def free_key_of(picture: Any) -> str:
    """`free_key` over a PIL picture, read as an RGB thumbnail of at most 256 by 256."""
    thumbnail = picture.convert("RGB")  # a copy: the caller's picture is left as it is
    thumbnail.thumbnail((KEY_SAMPLE_SIDE, KEY_SAMPLE_SIDE))
    data = thumbnail.tobytes()
    return free_key(zip(data[0::3], data[1::3], data[2::3], strict=True))
