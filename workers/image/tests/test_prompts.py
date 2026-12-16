"""The prompt texts and the rules around them, checked text for text against the prototype.

The literals below were copied from the prototype's code (`services/web/app.py`,
`services/web/compose.py`, `services/web/pieces.py`), not from `glaise_image.prompts`: a test
that compared the module with itself would prove nothing. Expected framings, key colours and
cleaned texts are what the prototype's own functions answered for the same inputs.
"""

from __future__ import annotations

import pytest
from PIL import Image

from glaise_image import prompts

# ─── Literals from the prototype ───────────────────────────────────────────────────────────────

OBJECT_SUFFIX = (
    "Single object, centered, entire object visible in frame, three-quarter view, plain "
    "uniform light grey studio background, soft even lighting, no cast shadow, no text, "
    "product render."
)

CHARACTER_SUFFIX = (
    "Single character, full body from head to toe, centered, strict front view facing the "
    "camera, symmetrical A-pose, arms straight and away from the body, legs slightly apart, "
    "both feet flat on the same line, empty open hands, neutral expression. Clean 3D game "
    "character render, smooth solid-color materials with crisp boundaries, no ink outlines, "
    "no sketch lines, no scratches, no painted highlights, no flames, no smoke, no glow, no "
    "particles or magic effects, flat even lighting, no cast shadow, plain uniform light "
    "grey studio background, no text."
)

CREATURE_SUFFIX = (
    "Single creature, entire body visible in frame from nose to tail tip, centered, side "
    "three-quarter view, head facing straight ahead in line with the body, not turned toward "
    "the camera, neutral symmetric standing pose, all four legs visible and apart, mouth "
    "closed, clean 3D game creature render, flat even lighting, no cast shadow, plain "
    "uniform light grey studio background, no text."
)

EDIT_REMOVE_HAT = (
    "Edit the image: remove the hat. Keep everything else exactly the same: same subject, "
    "same pose, same framing, same art style, same colours and the same plain background."
)

FRONT_DEFAULT = (
    "Take the character of the reference image. Redraw this person alone as a full-body "
    "character reference sheet image: the whole body from the top of the head down to the "
    "feet, both feet fully visible, strict front view facing the camera, standing straight "
    "in a neutral A-pose: both arms straight and held away from the body at about thirty "
    "degrees, hands open with the fingers slightly apart, legs straight and slightly apart. "
    "Exactly the same person: same face, same hairstyle and hair colour, same skin tone, "
    "same body shape, and the same outfit with the same colours, materials, patterns and "
    "details as in the photo. Complete what the photo does not show (lower legs, feet, "
    "shoes, hidden parts of the outfit) so that it matches the visible part of the outfit. "
    "Empty hands: remove anything the person is holding. Neutral relaxed face, mouth closed, "
    "head straight, eyes looking at the camera. Same realism and rendering style as the "
    "reference. The person is alone, centred, and fills most of the height of the image, "
    "with a small margin above the head and below the feet. Plain light grey background, "
    "soft even studio lighting, no cast shadow, no text, no watermark."
)

FRONT_SUBJECT_T_KEEP_PRECISION = (
    "From the reference photo, take only this person: the woman on the left. Ignore everyone "
    "and everything else in the photo. Redraw this person alone as a full-body character "
    "reference sheet image: the whole body from the top of the head down to the feet, both "
    "feet fully visible, strict front view facing the camera, standing straight in a T-pose: "
    "both arms straight and raised horizontally to the sides, hands open with the palms "
    "down, legs straight and slightly apart. Exactly the same person: same face, same "
    "hairstyle and hair colour, same skin tone, same body shape, and the same outfit with "
    "the same colours, materials, patterns and details as in the photo. Complete what the "
    "photo does not show (lower legs, feet, shoes, hidden parts of the outfit) so that it "
    "matches the visible part of the outfit. Keep what the person is holding, in the same "
    "hand. Neutral relaxed face, mouth closed, head straight, eyes looking at the camera. "
    "Same realism and rendering style as the reference. she wears red boots. The person is "
    "alone, centred, and fills most of the height of the image, with a small margin above "
    "the head and below the feet. Plain light grey background, soft even studio lighting, no "
    "cast shadow, no text, no watermark."
)

FRONT_ORIGINAL = (
    "Take the character of the reference image. Redraw this person alone as a full-body "
    "character reference sheet image: the whole body from the top of the head down to the "
    "feet, both feet fully visible, strict front view facing the camera, in the same pose "
    "and attitude as in the photo. Exactly the same person: same face, same hairstyle and "
    "hair colour, same skin tone, same body shape, and the same outfit with the same "
    "colours, materials, patterns and details as in the photo. Complete what the photo does "
    "not show (lower legs, feet, shoes, hidden parts of the outfit) so that it matches the "
    "visible part of the outfit. Empty hands: remove anything the person is holding. Neutral "
    "relaxed face, mouth closed, head straight, eyes looking at the camera. Same realism and "
    "rendering style as the reference. The person is alone, centred, and fills most of the "
    "height of the image, with a small margin above the head and below the feet. Plain light "
    "grey background, soft even studio lighting, no cast shadow, no text, no watermark."
)

VIEW_BACK_A = (
    "Turn the character around: the same character rotated 180 degrees, photographed from "
    "behind. A strict back view: we see the back of the head and the hair falling down the "
    "back, the back of the outfit, the backs of the arms and of the hands, the backs of the "
    "knees, the calves and the heels of the shoes, which point toward the camera. The face, "
    "the chest and every front detail of the outfit (neckline, jewellery, zipper, buttons) "
    "are not visible. Arms straight, held away from the body. Exactly the same person and "
    "the same outfit as in the reference image: same hair, same skin tone, same body shape, "
    "same clothes, colours, materials and shoes. Full body from head to feet, centred, same "
    "size in the image as in the reference. Plain light grey background, soft even studio "
    "lighting, no cast shadow, no text, no watermark."
)

VIEW_LEFT_T = (
    "Turn the character a quarter turn: the same character rotated 90 degrees, a strict side "
    "view in profile. The whole body faces the left edge of the image: head, chest, hips, "
    "knees and both feet all point to the left. We see one side only: one ear, one eye, one "
    "shoulder, one arm hanging straight down along the body, the legs one behind the other, "
    "the shoes from the side. Exactly the same person and the same outfit as in the "
    "reference image: same hair, same skin tone, same body shape, same clothes, colours, "
    "materials and shoes. Full body from head to feet, centred, same size in the image as in "
    "the reference. Plain light grey background, soft even studio lighting, no cast shadow, "
    "no text, no watermark."
)

VIEW_RIGHT_ORIGINAL = (
    "Turn the character a quarter turn: the same character rotated 90 degrees, a strict side "
    "view in profile. The whole body faces the right edge of the image: head, chest, hips, "
    "knees and both feet all point to the right. We see one side only: one ear, one eye, one "
    "shoulder, the legs one behind the other, the shoes from the side. Exactly the same "
    "person and the same outfit as in the reference image: same hair, same skin tone, same "
    "body shape, same clothes, colours, materials and shoes. Full body from head to feet, "
    "centred, same size in the image as in the reference. Plain light grey background, soft "
    "even studio lighting, no cast shadow, no text, no watermark."
)

VIEW_BACK_ORIGINAL = (
    "Turn the character around: the same character rotated 180 degrees, photographed from "
    "behind. A strict back view: we see the back of the head and the hair falling down the "
    "back, the back of the outfit, the backs of the arms and of the hands, the backs of the "
    "knees, the calves and the heels of the shoes, which point toward the camera. The face, "
    "the chest and every front detail of the outfit (neckline, jewellery, zipper, buttons) "
    "are not visible. Exactly the same person and the same outfit as in the reference image: "
    "same hair, same skin tone, same body shape, same clothes, colours, materials and shoes. "
    "Full body from head to feet, centred, same size in the image as in the reference. Plain "
    "light grey background, soft even studio lighting, no cast shadow, no text, no watermark."
)

STYLE = (
    "Same art style, same colours, same materials and same proportions as the character in "
    "the reference image. Plain light grey background, soft even studio lighting, no shadow "
    "on the background, no text."
)

# The head with its hair, the hair, the torso, the legs and the foot are the rewrite's own
# wording: the prototype's made FLUX.2 klein 4B draw what they listed (see the comment in
# prompts.py).
ROLE_TEXTS = {
    "body": (
        "Only the body of the character from the reference image, without its head: "
        "everything from the base of the neck down to the feet, same clothes, same pose with "
        "the arms away from the body, full body front view. The neck is cut flat at its very "
        "base, level with the collar, and the cut is closed by a flat patch of skin: no neck "
        "stump rising above the collar, and no hole or dark opening where the neck was. No "
        "head, no face, no hair, nothing above the neck. "
    ),
    "head_hair": (
        "Only the head and neck of the character from the reference image: same face, "
        "same eyes, same hairstyle, same ears, wearing on its head only what it wears "
        "in the reference image. The neck is a bare stump of skin cut cleanly at its "
        "base, without shoulders and without clothing. Strict front view, facing the "
        "camera, head straight and upright. Isolated single piece, nothing else in "
        "the image, centered and filling most of the frame with a small margin, clean "
        "cut surfaces. "
    ),
    "head": (
        "Only the bald head and neck of the character from the reference image: same face, "
        "same eyes, same skin tone, completely bald smooth scalp with no hair at all, neck "
        "cut cleanly at its base, no shoulders, no bust, no collar, no clothing, no base or "
        "stand. Strict front view, facing the camera, head straight. Isolated single piece, "
        "nothing else in the image, centered and filling most of the frame with a small "
        "margin, clean cut surfaces. "
    ),
    "hair": (
        "Replace the face, the ears and the neck of the character from the reference "
        "image with a featureless smooth mannequin head painted in flat solid {cle}, and "
        "remove everything below the neck. Keep the hair exactly as it is: the same "
        "hairstyle, the same colour, the same length. Front view. Isolated single piece, "
        "nothing else in the image, centered and filling most of the frame with a small "
        "margin, clean cut surfaces. "
    ),
    "torso": (
        "Remove the head, the neck, both arms and everything below the belt of the character "
        "from the reference image. Keep only its chest and belly, with the same clothes, in "
        "the same front view. The openings at the neck, at both shoulders and at the waist "
        "are cut flat. Isolated single piece, nothing else in the image, centered and filling "
        "most of the frame with a small margin, clean cut surfaces. "
    ),
    "legs": (
        "Remove the head, the arms and the whole upper body of the character from the "
        "reference image, with its clothes, down to the belt. Keep only what is below the"
        " belt: its two legs exactly as they are, same clothes, same colours, standing "
        "straight in the same front view. The waist is cut flat. Isolated single piece, "
        "nothing else in the image, centered and filling most of the frame with a small "
        "margin, clean cut surfaces. "
    ),
    "arm": (
        "Only one single right arm of the character from the reference image, from the "
        "shoulder to the wrist, hanging straight down, cut cleanly at the shoulder and at "
        "the wrist, no hand, no body. Isolated single piece, nothing else in the image, "
        "centered and filling most of the frame with a small margin, clean cut surfaces. "
    ),
    "hand": (
        "Only one single right hand of the character from the reference image, open and "
        "relaxed with the five fingers slightly apart, cut cleanly at the wrist, no arm, no "
        "sleeve. Isolated single piece, nothing else in the image, centered and filling most "
        "of the frame with a small margin, clean cut surfaces. "
    ),
    "foot": (
        "Only one single shoe of the character from the reference image, shown alone like a "
        "shoe in a shop: the right shoe, standing upright on its sole, ending in a clean flat "
        "cut at the ankle. Three-quarter front view. Isolated single piece, nothing else in "
        "the image, centered and filling most of the frame with a small margin, clean cut "
        "surfaces. "
    ),
    "garment": (
        "Only this garment of the character from the reference image, shown alone as if worn "
        "by an invisible body: {quoi}. No body, no skin, no head, no mannequin. Isolated "
        "single piece, nothing else in the image, centered and filling most of the frame "
        "with a small margin, clean cut surfaces. "
    ),
    "object": (
        "Only this object of the character from the reference image, shown alone: {quoi}. No "
        "hand, no body. Three-quarter view. Isolated single piece, nothing else in the "
        "image, centered and filling most of the frame with a small margin, clean cut "
        "surfaces. "
    ),
}
HAIR_MAGENTA = (
    "Replace the face, the ears and the neck of the character from the reference image "
    "with a featureless smooth mannequin head painted in flat solid bright magenta, and "
    "remove everything below the neck. Keep the hair exactly as it is: the same "
    "hairstyle, the same colour, the same length. Front view. Isolated single piece, "
    "nothing else in the image, centered and filling most of the frame with a small "
    "margin, clean cut surfaces. Same art style, same colours, same materials and same "
    "proportions as the character in the reference image. Plain light grey background, "
    "soft even studio lighting, no shadow on the background, no text."
)

GARMENT_CAPE = (
    "Only this garment of the character from the reference image, shown alone as if worn by "
    "an invisible body: a long red cape. No body, no skin, no head, no mannequin. Isolated "
    "single piece, nothing else in the image, centered and filling most of the frame with a "
    "small margin, clean cut surfaces. Same art style, same colours, same materials and same "
    "proportions as the character in the reference image. Plain light grey background, soft "
    "even studio lighting, no shadow on the background, no text."
)

CUSTOM = (
    "Only the left glove. Same art style, same colours, same materials and same proportions "
    "as the character in the reference image. Plain light grey background, soft even studio "
    "lighting, no shadow on the background, no text."
)


# ─── Framing ────────────────────────────────────────────────────────────────────────────────────


def test_the_three_suffixes_are_the_prototypes():
    assert prompts.SUFFIXES == {
        "object": OBJECT_SUFFIX,
        "character": CHARACTER_SUFFIX,
        "creature": CREATURE_SUFFIX,
        "none": "",
    }


@pytest.mark.parametrize(
    ("prompt", "framing"),
    [
        ("a knight in armour", "character"),
        ("une sorcière", "character"),
        ("un garçon", "character"),
        ("Héros de légende", "character"),
        ("a samouraï", "character"),
        ("A-POSE mannequin", "character"),
        ("a mannequin in t pose", "character"),
        ("three goblins", "character"),  # plural
        ("two women", "character"),
        ("des chevaliers", "character"),  # French plural
        ("a penguin knight", "character"),  # a character wins over everything else
        ("the knight's horse", "character"),  # ... over a creature too
        ("a humanoid robot", "character"),
        ("the sword of a knight", "character"),  # only the word right before counts
        ("épée de chevalier", "object"),  # "de": the knight describes the sword
        ("le casque d'elfe", "object"),  # "d'"
        ("sword of knight", "object"),  # "of"
        ("the crown of kings", "object"),
        ("épée de chevalier et un loup", "creature"),  # the excluded word leaves the wolf
        ("the helmet of knight beside a dog", "creature"),
        ("a wolf", "creature"),
        ("deux loups", "creature"),
        ("Dragons", "creature"),
        ("un chat noir", "creature"),
        ("a dragon's egg", "creature"),
        ("wolves", "object"),  # only a final "s" makes a plural
        ("a werewolf", "object"),  # whole words only
        ("a cathedral", "object"),
        ("a catapult", "object"),
        ("a red teapot", "object"),
    ],
)
def test_auto_framing_reads_the_prompt_like_the_prototype(prompt, framing):
    assert prompts.resolve_framing("auto", prompt) == framing


@pytest.mark.parametrize("framing", ["object", "character", "creature", "none"])
def test_an_explicit_framing_is_kept_whatever_the_prompt(framing):
    assert prompts.resolve_framing(framing, "a knight riding a wolf") == framing


def test_the_suffix_follows_the_trimmed_prompt_without_its_final_full_stops():
    assert prompts.framed_prompt("  a teapot.. ", "object") == "a teapot. " + OBJECT_SUFFIX
    assert prompts.framed_prompt("a witch", "character") == "a witch. " + CHARACTER_SUFFIX
    assert prompts.framed_prompt("a wolf", "creature") == "a wolf. " + CREATURE_SUFFIX
    assert prompts.framed_prompt("  a teapot. ", "none") == "a teapot."


def test_a_character_is_drawn_in_portrait_and_the_rest_square():
    assert prompts.framing_size("character") == (832, 1248)
    for framing in ("object", "creature", "none"):
        assert prompts.framing_size(framing) == (1024, 1024)


# ─── Edit ───────────────────────────────────────────────────────────────────────────────────────


def test_the_edit_prompt_takes_the_trimmed_instruction_without_its_full_stops():
    assert prompts.edit_prompt("  remove the hat... ") == EDIT_REMOVE_HAT
    assert prompts.edit_instruction(" ... ") == ""


@pytest.mark.parametrize(
    ("source", "size"),
    [
        ((1024, 1024), (1024, 1024)),  # under the cap: unchanged
        ((2000, 1000), (1792, 896)),
        ((4000, 3000), (1456, 1088)),
        ((1265, 1265), (1264, 1264)),  # rounded to a multiple of 16
        ((100, 50), (256, 256)),  # never under 256
        ((5000, 200), (4992, 256)),  # the minimum can push past the cap, as in the prototype
    ],
)
def test_the_edit_keeps_the_shape_of_the_source_under_1_6_megapixels(source, size):
    assert prompts.edit_size(*source) == size


# ─── Character sheet ────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "limit", "cleaned"),
    [
        ("  la   femme\tde gauche.. ", 200, "la femme de gauche"),
        ('the {man} "in" \\ red', 200, "the man in red"),
        ("...", 200, ""),
        ("a" * 250 + ".", 200, "a" * 200),
        ("a" * 250 + ".", 300, "a" * 250),
        ("x" * 199 + " .", 200, "x" * 199 + " "),  # the cut comes after the full stops go
    ],
)
def test_the_users_words_are_cleaned_like_the_prototype(text, limit, cleaned):
    assert prompts.clean_text(text, limit) == cleaned


def test_the_front_prompt_without_a_designated_person():
    assert prompts.front_prompt() == FRONT_DEFAULT


def test_the_front_prompt_with_a_person_a_t_pose_held_objects_and_a_precision():
    prompt = prompts.front_prompt(
        ' the "woman" on the left. ', "t", keep_held=True, precision="she wears red boots."
    )
    assert prompt == FRONT_SUBJECT_T_KEEP_PRECISION


def test_the_front_prompt_in_the_pose_of_the_photo():
    assert prompts.front_prompt(pose="original") == FRONT_ORIGINAL


def test_the_precision_is_cut_at_300_characters():
    assert "y" * 300 + ". The person" in prompts.front_prompt(precision="y" * 400)


def test_the_views_and_their_arms():
    assert prompts.view_prompt("back", "a") == VIEW_BACK_A
    assert prompts.view_prompt("left", "t") == VIEW_LEFT_T
    assert prompts.view_prompt("right", "original") == VIEW_RIGHT_ORIGINAL
    assert prompts.view_prompt("back", "original") == VIEW_BACK_ORIGINAL


def test_the_sheet_is_drawn_in_portrait():
    assert prompts.SHEET_SIZE == (832, 1248)


# ─── Pieces ─────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "role", ["body", "head_hair", "head", "torso", "legs", "arm", "hand", "foot"]
)
def test_each_role_text_is_the_prototypes_followed_by_the_style(role):
    assert prompts.piece_prompt(role) == ROLE_TEXTS[role] + STYLE


def test_the_hair_is_worn_by_a_mannequin_of_the_key_colour_green_by_default():
    assert prompts.piece_prompt("hair", key="magenta") == HAIR_MAGENTA
    expected = ROLE_TEXTS["hair"].replace("{cle}", "bright green") + STYLE
    assert prompts.piece_prompt("hair") == expected
    assert prompts.needs_key("hair") and not prompts.needs_key("hair", "my own hair")
    assert not prompts.needs_key("head")


def test_a_garment_or_an_object_takes_its_designation():
    assert prompts.piece_prompt("garment", " a long red cape. ") == GARMENT_CAPE
    expected = ROLE_TEXTS["object"].replace("{quoi}", "a wooden staff") + STYLE
    assert prompts.piece_prompt("object", "a wooden staff...") == expected


def test_without_a_designation_the_role_label_stands_in():
    # The prototype put its French label there; this port uses the English one.
    garment = ROLE_TEXTS["garment"].replace("{quoi}", "Garment") + STYLE
    assert prompts.piece_prompt("garment", "  ") == garment
    held = ROLE_TEXTS["object"].replace("{quoi}", "Held object or accessory") + STYLE
    assert prompts.piece_prompt("object") == held


def test_a_custom_prompt_replaces_the_role_text_and_keeps_the_style():
    assert prompts.piece_prompt("arm", "", "  Only the left glove... ") == CUSTOM
    assert prompts.piece_prompt("hair", "", "  Only the left glove... ", "blue") == CUSTOM


def test_the_sets_and_the_mirrored_roles():
    assert prompts.SETS == {
        "outfit": ("body", "head_hair"),
        "mannequin3": ("body", "head", "hair"),
        "detail7": ("head", "hair", "torso", "legs", "arm", "hand", "foot"),
    }
    assert {"arm", "hand", "foot"} == prompts.MIRRORED
    assert set(prompts.PIECES) == set(ROLE_TEXTS)


# ─── Key colour of the hair mannequin ───────────────────────────────────────────────────────────

GREEN, MAGENTA, BLUE = (0, 200, 0), (220, 0, 220), (0, 0, 255)


@pytest.mark.parametrize(
    ("pixels", "key"),
    [
        ([GREEN] * 4, "magenta"),  # magenta and blue are both absent: the first one wins
        ([MAGENTA] * 4, "green"),
        ([BLUE] * 4, "green"),
        ([(128, 128, 128), (255, 255, 255), (0, 0, 0), (40, 40, 40)], "green"),  # no colour
        ([GREEN, MAGENTA], "blue"),
        ([GREEN, BLUE], "magenta"),
        ([GREEN, GREEN, MAGENTA, BLUE], "magenta"),
        ([(107, 142, 35)] * 3 + [MAGENTA], "blue"),  # olive skin rules green out
        ([(120, 130, 120)] * 3 + [MAGENTA], "green"),  # too grey to count
        ([(0, 30, 0)] * 3 + [MAGENTA], "green"),  # too dark to count
        ([(0, 200, 200)] * 2 + [MAGENTA], "green"),  # cyan is 60 degrees from both: neither
        ([(128, 0, 255)] * 2 + [GREEN], "green"),  # purple counts for magenta and blue
    ],
)
def test_the_key_is_the_colour_least_present_in_the_picture(pixels, key):
    assert prompts.free_key(pixels) == key


def test_the_key_of_a_picture_reads_its_pixels_in_rgb():
    picture = Image.new("RGBA", (600, 300), (*GREEN, 255))
    picture.paste((*MAGENTA, 255), (0, 0, 300, 300))
    assert prompts.free_key_of(picture) == "blue"
    assert picture.size == (600, 300) and picture.mode == "RGBA"  # the caller's picture is kept


# ─── The head topology study ────────────────────────────────────────────────────────────────────

# Copied from `flow/headstudy/prompts.json` of the retopology lab of 14 December 2026, the texts
# whose drawings the study was measured on (ADR 0068).
TOPOLOGY = {
    "cage": (
        "Convert the visible surface of this exact 3D head into a very sparse professional "
        "retopology base cage. Only 300 large simple quads over the entire head. Very few "
        "thin black lines on light grey, extremely low poly. One or two continuous "
        "concentric edge loops per visible feature, wide evenly spaced rows following the "
        "forms. Keep the camera, shape, crop and silhouette exactly unchanged. No added "
        "features, no texture, pure white background."
    ),
    "contour": (
        "Draw only the main contour loops on the grey sculpture, like a retopology planning "
        "sketch. Trace a few unbroken thin black closed outlines around each visible "
        "anatomical feature and the major masses of hair. Concentric nested contours "
        "following the forms. Leave broad empty grey areas between curves. No grid, no "
        "cross lines, no shading strokes, no text. Do not invent features. Same grey "
        "object, exact same view, framing, shape and scale, white background."
    ),
    "front": (
        "Draw the retopology wireframe a professional character artist would model for "
        "animation over this 3D render of a head: an all-quad low-poly mesh with evenly "
        "sized quads, drawn as thin black edges over a flat light grey surface. Concentric "
        "edge loops around each eye and around the mouth, loops along the nose, the jaw and "
        "the brow, edge rings around the neck; the edges follow the forms. Few lines, large "
        "quads, no shading, no texture, no floor, no shadow: a pure white background "
        "everywhere. Do not add anything that is not in the render. Keep the camera, the "
        "pose and the silhouette exactly the same."
    ),
}


def test_the_topology_study_asks_for_the_lab_texts():
    assert prompts.TOPOLOGY_PROMPTS == TOPOLOGY
