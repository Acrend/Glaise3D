"""The seven tasks with a fake pipeline: what each sends to the model, at what size, from which
picture, and what it reports. The texts themselves are checked in `test_prompts.py`."""

from __future__ import annotations

import json
import threading

import pytest
from conftest import make_job
from PIL import Image

from glaise_image import prompts
from glaise_image.params import (
    CharacterParams,
    EditParams,
    GenerateParams,
    HeadParams,
    PieceParams,
    TopologyParams,
    ViewParams,
)
from glaise_image.worker import STEPS
from glaise_worker import Cancelled, InvalidParams
from glaise_worker.params import json_schema, parse

TASKS = {
    "generate": GenerateParams,
    "edit": EditParams,
    "character": CharacterParams,
    "view": ViewParams,
    "piece": PieceParams,
    "head": HeadParams,
    "topology": TopologyParams,
}


def run(worker, tmp_path, name, cancel=None, **params):
    job, seen = make_job(tmp_path, cancel)
    values = parse(TASKS[name], params)
    worker.load(worker.models[0], job)
    return getattr(worker, name)(values, job), seen


def put_picture(tmp_path, size=(640, 480), colour=(30, 160, 40), mode="RGB", name="source.png"):
    """Write a picture in the data directory and return its path relative to it."""
    folder = tmp_path / "jobs" / "earlier"
    folder.mkdir(parents=True, exist_ok=True)
    Image.new(mode, size, colour).save(folder / name)
    return f"jobs/earlier/{name}"


def sent(backend):
    [call] = backend.pipeline.calls
    return call


def test_every_task_is_declared_with_its_parameters(worker):
    declared = {spec.name: spec for spec in worker.tasks()}
    assert set(declared) == {f"image.{name}" for name in TASKS}
    for spec in declared.values():
        assert spec.model == "flux-2-klein-4b"
    assert json_schema(EditParams)["required"] == ["image", "instruction"]
    assert json_schema(CharacterParams)["required"] == ["image"]
    assert json_schema(ViewParams)["required"] == ["image", "view"]
    assert json_schema(PieceParams)["required"] == ["image", "role"]
    assert json_schema(HeadParams)["required"] == ["head"]
    assert json_schema(TopologyParams)["required"] == ["topology"]


# ─── image.generate ─────────────────────────────────────────────────────────────────────────────


def test_generate_frames_a_character_in_portrait(worker, backend, tmp_path):
    result, _ = run(worker, tmp_path, "generate", prompt="a witch.", seed=3)
    call = sent(backend)
    expected = "a witch. " + prompts.CHARACTER_SUFFIX
    assert call["prompt"] == expected
    assert (call["width"], call["height"]) == (832, 1248)
    assert "image" not in call  # no reference picture: from the prompt alone
    assert result.metadata == {
        "seed": 3,
        "width": 832,
        "height": 1248,
        "steps": STEPS,
        "prompt_sent": expected,
        "framing": "character",
    }


def test_generate_without_framing_sends_the_prompt_as_written(worker, backend, tmp_path):
    result, _ = run(worker, tmp_path, "generate", prompt="a knight", framing="none")
    assert sent(backend)["prompt"] == "a knight"
    assert (result.metadata["framing"], result.metadata["width"]) == ("none", 1024)


def test_a_size_given_wins_over_the_framing(worker, backend, tmp_path):
    result, _ = run(worker, tmp_path, "generate", prompt="a knight", width=512, height=768)
    call = sent(backend)
    assert (call["width"], call["height"]) == (512, 768)
    assert result.metadata["framing"] == "character"


def test_an_unknown_framing_is_refused():
    with pytest.raises(InvalidParams, match="framing"):
        parse(GenerateParams, {"prompt": "a", "framing": "portrait"})


# ─── image.edit ─────────────────────────────────────────────────────────────────────────────────


def test_edit_sends_the_instruction_and_the_source_at_its_own_shape(worker, backend, tmp_path):
    source = put_picture(tmp_path, size=(2000, 1000))
    result, _ = run(worker, tmp_path, "edit", image=source, instruction="remove the hat.", seed=9)
    call = sent(backend)
    assert call["prompt"] == prompts.edit_prompt("remove the hat")
    assert (call["width"], call["height"]) == (1792, 896)
    [reference] = call["image"]
    assert (reference.mode, reference.size) == ("RGB", (2000, 1000))
    assert result.metadata == {
        "seed": 9,
        "width": 1792,
        "height": 896,
        "steps": STEPS,
        "prompt_sent": call["prompt"],
    }
    [artefact] = result.artefacts
    with Image.open(tmp_path / artefact.path) as image:
        assert (artefact.role, image.mode, image.size) == ("image", "RGB", (1792, 896))


def test_edit_applies_the_source_exif_orientation(worker, backend, tmp_path):
    picture = Image.new("RGB", (40, 20))
    picture.putpixel((0, 0), (200, 20, 20))
    exif = Image.Exif()
    exif[0x0112] = 6  # to be shown rotated 90 degrees clockwise
    picture.save(tmp_path / "phone.png", exif=exif)

    run(worker, tmp_path, "edit", image="phone.png", instruction="add a hat")
    [reference] = sent(backend)["image"]
    assert reference.size == (20, 40)
    assert reference.getpixel((19, 0)) == (200, 20, 20)


def test_edit_reads_a_picture_whose_exif_block_is_broken(worker, backend, tmp_path):
    Image.new("RGB", (40, 20)).save(tmp_path / "broken.png", exif=b"not a TIFF header")

    run(worker, tmp_path, "edit", image="broken.png", instruction="add a hat")
    [reference] = sent(backend)["image"]
    assert reference.size == (40, 20)


# ─── image.head ─────────────────────────────────────────────────────────────────────────────────


def put_head(tmp_path, **changes):
    """The bundle of `shape.head_cut` and its drawing of the head, a transparent RGBA picture."""
    folder = tmp_path / "jobs" / "cut"
    folder.mkdir(parents=True, exist_ok=True)
    render = Image.new("RGBA", (768, 768), (0, 0, 0, 0))
    render.paste((200, 150, 120, 255), (200, 100, 568, 700))
    render.save(folder / "head.png")
    bundle = {
        "format": "glaise3d.head/1",
        "model": "jobs/gen/model.glb",
        "cut": "jobs/cut/head_cut.npz",
        "render": "jobs/cut/head.png",
        "camera": [0, 0, 0, 0.5, 0.1, -0.2],
        "neck_y": 0.8,
        **changes,
    }
    (folder / "head.json").write_text(json.dumps(bundle))
    return "jobs/cut/head.json", bundle


def test_head_draws_the_render_again_and_passes_the_bundle_on(worker, backend, tmp_path):
    path, bundle = put_head(tmp_path)
    result, _ = run(worker, tmp_path, "head", head=path, seed=4)
    call = sent(backend)
    assert call["prompt"] == prompts.HEAD_PROMPT
    assert (call["width"], call["height"]) == prompts.HEAD_SIZE == (768, 768)
    [reference] = call["image"]
    assert (reference.mode, reference.size) == ("RGB", (768, 768))
    assert reference.getpixel((0, 0)) == (255, 255, 255)  # laid on a plain background
    head, picture = result.artefacts
    assert (head.role, picture.role) == ("head", "head_picture")  # not the creation's picture
    written = json.loads((tmp_path / head.path).read_text())
    assert written == {**bundle, "picture": picture.path}
    assert result.metadata["seed"] == 4


def test_the_head_is_drawn_again_from_its_render_at_the_set_strength():
    from glaise_image import flux3

    # FLUX 3 INT8: 8 steps, shift 6.93. 0.985 keeps the last 7, from a level of 0.98.
    sigmas, level = flux3.start_schedule(8, 6.93, prompts.HEAD_STRENGTH)
    assert len(sigmas) == 7 and sigmas[0] == pytest.approx(0.875)
    assert level == pytest.approx(0.980, abs=1e-3) and level <= prompts.HEAD_STRENGTH
    assert len(flux3.start_schedule(8, 6.93, 0.96)[0]) == 6
    assert len(flux3.start_schedule(8, 6.93, 1.0)[0]) == 8  # 1: from noise, every step
    assert len(flux3.start_schedule(8, 6.93, 0.01)[0]) == 1  # always at least the last step


def test_head_records_its_strength(worker, backend, tmp_path):
    path, _ = put_head(tmp_path)
    result, _ = run(worker, tmp_path, "head", head=path, seed=4, strength=0.9)
    assert result.metadata["strength"] == 0.9


def test_head_takes_the_source_picture_as_a_second_reference(worker, backend, tmp_path):
    folder = tmp_path / "jobs" / "cut"
    folder.mkdir(parents=True)
    Image.new("RGBA", (768, 768), (40, 90, 30, 255)).save(folder / "head_source.png")
    path, bundle = put_head(tmp_path, source="jobs/cut/head_source.png")
    result, _ = run(worker, tmp_path, "head", head=path, seed=4)
    call = sent(backend)
    assert call["prompt"] == prompts.HEAD_WITH_SOURCE_PROMPT
    render, source = call["image"]  # in the order the prompt names them
    assert render.getpixel((0, 0)) == (255, 255, 255)
    assert source.getpixel((0, 0)) == (40, 90, 30)
    head, picture = result.artefacts
    assert json.loads((tmp_path / head.path).read_text()) == {**bundle, "picture": picture.path}


@pytest.mark.parametrize(
    "contents",
    [
        "not json",
        json.dumps({"format": "other/1", "render": "a.png"}),
        json.dumps({"format": "glaise3d.head/1"}),
    ],
)
def test_head_refuses_anything_but_a_bundle(worker, backend, tmp_path, contents):
    (tmp_path / "jobs").mkdir()
    (tmp_path / "jobs" / "head.json").write_text(contents)
    with pytest.raises(InvalidParams, match="`head`"):
        run(worker, tmp_path, "head", head="jobs/head.json")
    assert not backend.pipeline.calls


# ─── image.topology ─────────────────────────────────────────────────────────────────────────────


def put_topology(tmp_path, asked=None, **changes):
    """The bundle of `shape.topology_prepare` asking for the drawings `asked` (role, view, size),
    and grey renders of 1024 pixels, each its own grey. `changes` replace fields of the bundle."""
    folder = tmp_path / "jobs" / "prepare"
    folder.mkdir(parents=True, exist_ok=True)
    asked = asked or [("cage", 6, 768), ("contour", 6, 768), ("front", 6, 1024)]
    for view in {view for _, view, _ in asked}:
        Image.new("RGB", (1024, 1024), (100 + view, 100, 100)).save(folder / f"render_{view}.png")
    bundle = {
        "format": "glaise3d.topology/1",
        "model": "jobs/gen/model.glb",
        "settings": "jobs/prepare/settings.json",
        "data": "jobs/prepare/topology.npz",
        "face": "jobs/prepare/face.png",
        "requests": [
            {"role": role, "view": view, "render": f"jobs/prepare/render_{view}.png", "size": size}
            for role, view, size in asked
        ],
        **changes,
    }
    (folder / "topology.json").write_text(json.dumps(bundle))
    return "jobs/prepare/topology.json", bundle


def test_topology_draws_every_request_at_its_size_with_one_seed(worker, backend, tmp_path):
    requests = [("cage", 6, 768), ("cage", 7, 768), ("contour", 6, 768), ("front", 6, 1024)]
    path, bundle = put_topology(tmp_path, requests)
    result, seen = run(worker, tmp_path, "topology", topology=path)
    calls = backend.pipeline.calls
    assert [call["prompt"] for call in calls] == [
        prompts.TOPOLOGY_PROMPTS[role] for role, _, _ in requests
    ]
    assert [(call["width"], call["height"]) for call in calls] == [
        (size, size) for _, _, size in requests
    ]
    for call, (_, view, size) in zip(calls, requests, strict=True):
        [render] = call["image"]
        assert render.size == (size, size) and render.getpixel((0, 0)) == (100 + view, 100, 100)
        assert call["num_inference_steps"] == STEPS == 4 and call["guidance_scale"] == 1.0
    assert backend.seeds == [0, 0, 0, 0]  # the default seed, the same for every drawing
    topology, *drawings = result.artefacts
    assert topology.role == "topology" and [d.role for d in drawings] == ["topology_drawing"] * 4
    written = json.loads((tmp_path / topology.path).read_text())
    assert written == {
        **bundle,
        "drawings": [
            {"role": role, "view": view, "picture": drawing.path}
            for (role, view, _), drawing in zip(requests, drawings, strict=True)
        ],
    }
    for drawing in drawings:
        picture = Image.open(tmp_path / drawing.path)
        assert (picture.mode, picture.size) == ("RGB", (1024, 1024))  # the size of the render
    assert drawings[0].path.endswith("topology_cage_6.png")
    assert result.metadata == {"seed": 0, "steps": 4, "drawings": 4}
    fractions = [progress.fraction for progress in seen]
    assert fractions == sorted(fractions) and fractions[-1] <= 1


def test_topology_passes_its_seed_on(worker, backend, tmp_path):
    path, _ = put_topology(tmp_path)
    result, _ = run(worker, tmp_path, "topology", topology=path, seed=11)
    assert backend.seeds == [11, 11, 11] and result.metadata["seed"] == 11


@pytest.mark.parametrize(
    "changes",
    [
        {"format": "glaise3d.head/1"},
        {"requests": []},
        {"requests": [{"role": "sketch", "view": 6, "render": "a.png", "size": 768}]},
        {"requests": [{"role": "cage", "view": 6, "render": "a.png", "size": 700}]},
        {"requests": [{"role": "cage", "view": "6", "render": "a.png", "size": 768}]},
        {"requests": [{"role": "cage", "view": 6, "size": 768}]},
    ],
)
def test_topology_refuses_anything_but_a_bundle(worker, backend, tmp_path, changes):
    path, _ = put_topology(tmp_path, **changes)
    with pytest.raises(InvalidParams, match="`topology`"):
        run(worker, tmp_path, "topology", topology=path)
    assert not backend.pipeline.calls


def test_topology_refuses_a_missing_render(worker, backend, tmp_path):
    path, _ = put_topology(tmp_path)
    (tmp_path / "jobs" / "prepare" / "render_6.png").unlink()
    with pytest.raises(InvalidParams):
        run(worker, tmp_path, "topology", topology=path)


@pytest.mark.parametrize("instruction", ["", "...", " . "])
def test_an_edit_without_an_instruction_is_refused(instruction):
    with pytest.raises(InvalidParams, match="instruction"):
        parse(EditParams, {"image": "a.png", "instruction": instruction})


def test_a_source_outside_the_data_directory_or_missing_is_refused(worker, tmp_path):
    for path in ("../elsewhere.png", "/etc/hostname", "jobs/none.png"):
        with pytest.raises(InvalidParams, match="`image`"):
            run(worker, tmp_path, "edit", image=path, instruction="add a hat")


def test_a_transparent_source_is_laid_on_white(worker, backend, tmp_path):
    folder = tmp_path / "cut"
    folder.mkdir()
    picture = Image.new("RGBA", (64, 32), (0, 0, 0, 0))  # transparent black
    picture.paste((200, 20, 20, 255), (0, 0, 32, 32))  # an opaque red half
    picture.save(folder / "cutout.png")
    run(worker, tmp_path, "edit", image="cut/cutout.png", instruction="add a hat")
    [reference] = sent(backend)["image"]
    assert reference.mode == "RGB"
    assert reference.getpixel((10, 10)) == (200, 20, 20)
    assert reference.getpixel((50, 10)) == (255, 255, 255)


def test_a_reference_task_reads_then_samples_and_can_be_stopped(worker, tmp_path):
    source = put_picture(tmp_path)
    _, seen = run(worker, tmp_path, "edit", image=source, instruction="add a hat")
    stages = [p.stage for p in seen if p.stage in ("reading", "encoding", "sampling")]
    assert stages == ["reading", "encoding"] + ["sampling"] * STEPS

    cancel = threading.Event()
    job, _ = make_job(tmp_path, cancel)
    worker.load(worker.models[0], job)
    cancel.set()
    params = parse(EditParams, {"image": source, "instruction": "add a hat"})
    with pytest.raises(Cancelled):
        worker.edit(params, job)


# ─── image.character and image.view ─────────────────────────────────────────────────────────────


def test_character_draws_the_front_in_portrait_from_the_photo(worker, backend, tmp_path):
    source = put_picture(tmp_path, size=(1200, 800))
    result, _ = run(
        worker,
        tmp_path,
        "character",
        image=source,
        subject="the woman on the left",
        precision="red boots",
        pose="t",
        keep_held=True,
        seed=5,
    )
    call = sent(backend)
    expected = prompts.front_prompt("the woman on the left", "t", True, "red boots")
    assert call["prompt"] == expected
    assert (call["width"], call["height"]) == (832, 1248)
    assert call["image"][0].size == (1200, 800)
    assert result.metadata == {
        "seed": 5,
        "width": 832,
        "height": 1248,
        "steps": STEPS,
        "prompt_sent": expected,
    }


def test_character_defaults_to_anyone_in_an_a_pose_with_empty_hands(worker, backend, tmp_path):
    run(worker, tmp_path, "character", image=put_picture(tmp_path))
    assert sent(backend)["prompt"] == prompts.front_prompt()


def test_view_draws_the_back_from_the_front(worker, backend, tmp_path):
    front = put_picture(tmp_path, size=(832, 1248))
    result, _ = run(worker, tmp_path, "view", image=front, view="back", pose="original")
    call = sent(backend)
    assert call["prompt"] == prompts.view_prompt("back", "original")
    assert (call["width"], call["height"]) == (832, 1248)
    assert call["image"][0].size == (832, 1248)
    assert result.metadata["prompt_sent"] == call["prompt"]


@pytest.mark.parametrize(
    "bad",
    [
        {"image": "a.png", "view": "front"},
        {"image": "a.png", "view": "left", "pose": "origine"},
        {"image": "a.png"},  # the view is required
    ],
)
def test_a_view_or_a_pose_that_does_not_exist_is_refused(bad):
    with pytest.raises(InvalidParams):
        parse(ViewParams, bad)


# ─── image.piece ────────────────────────────────────────────────────────────────────────────────


def test_a_piece_is_square_and_says_its_role(worker, backend, tmp_path):
    master = put_picture(tmp_path, size=(832, 1248))
    result, _ = run(worker, tmp_path, "piece", image=master, role="arm", seed=1)
    call = sent(backend)
    assert call["prompt"] == prompts.piece_prompt("arm")
    assert (call["width"], call["height"]) == (1024, 1024)
    assert call["image"][0].size == (832, 1248)
    assert result.metadata == {
        "seed": 1,
        "width": 1024,
        "height": 1024,
        "steps": STEPS,
        "prompt_sent": call["prompt"],
        "role": "arm",
        "mirror": True,
    }


def test_the_hair_takes_the_colour_the_character_wears_least(worker, backend, tmp_path):
    green = put_picture(tmp_path, colour=(30, 180, 40))
    result, _ = run(worker, tmp_path, "piece", image=green, role="hair")
    assert result.metadata["key"] == "magenta"
    assert result.metadata["mirror"] is False
    assert sent(backend)["prompt"] == prompts.piece_prompt("hair", key="magenta")


def test_a_custom_prompt_replaces_the_role_and_needs_no_key(worker, backend, tmp_path):
    master = put_picture(tmp_path)
    result, _ = run(worker, tmp_path, "piece", image=master, role="hair", prompt="Only the bun")
    assert sent(backend)["prompt"] == "Only the bun. " + prompts.STYLE
    assert "key" not in result.metadata


def test_a_garment_is_drawn_as_designated(worker, backend, tmp_path):
    master = put_picture(tmp_path)
    run(worker, tmp_path, "piece", image=master, role="garment", what="the long red cape")
    assert sent(backend)["prompt"] == prompts.piece_prompt("garment", "the long red cape")


def test_an_unknown_role_is_refused():
    with pytest.raises(InvalidParams, match="role"):
        parse(PieceParams, {"image": "a.png", "role": "tail"})
