"""The judge worker: a local vision model looks at a picture and marks it.

One model (Qwen3.5 9B, Apache-2.0), two tasks: the review of a picture before it becomes a 3D
model, and the review of a 3D model on the board of its views. The model runs in llama.cpp's
server, a child process (see `llama.py`).

Memory life cycle (the SDK calls these, the control plane decides when):

    disk --load--> GPU --park or unload--> nothing

There is no parked state: the model is another process, and the only thing to keep in RAM would
be a copy of files the operating system already keeps in its cache.

A review advises. Nothing here refuses, hides or deletes a result because of its mark.
"""

from __future__ import annotations

import dataclasses
import json
import logging
from dataclasses import dataclass, field
from typing import Any, Literal

from glaise_worker import Job, Licence, Model, Result, Worker, task

from . import criteria, picture, scoring, weights
from .llama import LlamaServer

log = logging.getLogger(__name__)

MODEL_ID = "qwen3.5-9b"
# The key of the review in the metadata of the result, as the protocol names it
# (`glaise_protocol::review::REVIEW_KEY`).
REVIEW_KEY = "review"
# Room for the description, five findings, eight defects and a summary at their longest.
MAX_ANSWER_TOKENS = 3000


@dataclass
class ReviewParams:
    image: str = field(metadata={"description": "Path of the picture, in the data directory"})
    request: str | None = field(
        default=None,
        metadata={"description": "What the picture was asked to show, when a prompt made it"},
    )
    language: Literal["en", "fr"] = field(
        default="en", metadata={"description": "Language the review is written in"}
    )


@dataclass
class ModelReviewParams:
    # The names matter beyond this worker: a job descends from the first of its parameters, in
    # the order of their names, that names a file of a job. `board` comes before `reference`,
    # so the review of a model hangs under the model, not under the picture.
    board: str = field(
        metadata={"description": "Path of the board of views of the model, in the data directory"}
    )
    reference: str | None = field(
        default=None,
        metadata={"description": "Path of the picture the model was made from, when it is known"},
    )
    request: str | None = field(
        default=None,
        metadata={"description": "What the model was asked to show, when a prompt started it"},
    )
    language: Literal["en", "fr"] = field(
        default="en", metadata={"description": "Language the review is written in"}
    )


class JudgeWorker(Worker):
    name = "judge"
    # Measured on 2026-12-05 on an RTX 5090. vram_mb: the GPU held 10536 MiB more once the model
    # was loaded and had answered (read from the driver before and after, nothing else moving),
    # rounded up by about 10 %. ram_mb: the container held 1.2 GiB at rest; the peak while the
    # files are read was not caught, so the figure keeps a wide margin.
    models = [
        Model(
            id=MODEL_ID,
            title="Qwen3.5 9B (8-bit)",
            licence=Licence(
                name="Apache-2.0",
                commercial_use="allowed",
                url="https://huggingface.co/Qwen/Qwen3.5-9B",
            ),
            vram_mb=12000,
            ram_mb=3000,
            parked_ram_mb=0,
            repos=(weights.REPO,),
        )
    ]

    def __init__(self, server: Any | None = None, find_weights: Any | None = None) -> None:
        self.server = server or LlamaServer()
        self._find_weights = find_weights or weights.ensure_weights

    # ─── Memory operations ──────────────────────────────────────────────────────────────────────

    def load(self, model: Model, job: Job) -> None:
        if self.server.alive:
            return
        job.progress("loading", "Looking for the model on disk", fraction=0.0)
        model_file, projector_file = self._find_weights(job)
        job.progress("loading", "Starting the model", fraction=0.3)
        self.server.start(model_file, projector_file, job.check)
        job.progress("loading", "Model ready", fraction=1.0)

    def park(self) -> None:
        """There is nothing to keep in RAM: parking is unloading."""
        self.server.stop()

    def unload(self) -> None:
        self.server.stop()

    # ─── The tasks ──────────────────────────────────────────────────────────────────────────────

    @task("image.review", title="Review a picture, criterion by criterion", model=MODEL_ID)
    def review(self, params: ReviewParams, job: Job) -> Result:
        source = job.input_file(params.image, "image")
        job.progress("looking", "Preparing the picture", fraction=0.05)
        jpeg = picture.as_jpeg(source)
        request = params.request.strip() if params.request else None

        job.progress("judging", "The model is looking at the picture", fraction=0.2)
        asked = criteria.criteria_for(request)
        body = _chat_body([jpeg], criteria.image_prompt(request), asked, params.language)
        answer = self.server.chat(body, job.check)
        review = scoring.review_from(_answer_json(answer), params.language, asked)
        job.progress("judging", "Review written", fraction=1.0)
        return job.result(
            metadata={REVIEW_KEY: dataclasses.asdict(review), "source_image": params.image}
        )

    @task("model.review", title="Review a 3D model on the board of its views", model=MODEL_ID)
    def review_model(self, params: ModelReviewParams, job: Job) -> Result:
        board_file = job.input_file(params.board, "board")
        reference_file = job.input_file(params.reference, "reference") if params.reference else None
        job.progress("looking", "Preparing the views", fraction=0.05)
        pictures = [picture.as_jpeg(board_file, picture.BOARD_MAX_SIDE, "board")]
        if reference_file:
            # The reference first: the question names the pictures in that order.
            pictures.insert(0, picture.as_jpeg(reference_file, name="reference"))
        request = params.request.strip() if params.request else None

        job.progress("judging", "The model is looking at the views", fraction=0.2)
        asked = criteria.model_criteria_for(reference_file is not None)
        question = criteria.model_prompt(request, reference_file is not None)
        answer = self.server.chat(_chat_body(pictures, question, asked, params.language), job.check)
        review = scoring.review_from(
            _answer_json(answer), params.language, asked, criteria.MODEL_CRITERIA
        )
        job.progress("judging", "Review written", fraction=1.0)
        metadata = {REVIEW_KEY: dataclasses.asdict(review), "source_board": params.board}
        if params.reference:
            metadata["source_image"] = params.reference
        return job.result(metadata=metadata)


def _chat_body(
    pictures: list[bytes], question: str, asked: tuple[criteria.Criterion, ...], language: str
) -> dict[str, Any]:
    content: list[dict[str, Any]] = [
        {"type": "image_url", "image_url": {"url": picture.data_url(jpeg)}} for jpeg in pictures
    ]
    content.append({"type": "text", "text": question})
    return {
        "messages": [
            {"role": "system", "content": criteria.system_prompt(language)},
            {"role": "user", "content": content},
        ],
        "temperature": 0.1,
        "max_tokens": MAX_ANSWER_TOKENS,
        # The server only lets the model write tokens that keep the answer inside this schema.
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "review",
                "schema": criteria.answer_schema(asked),
            },
        },
        # Qwen thinks aloud before it answers unless told not to; a form needs no such thing.
        "chat_template_kwargs": {"enable_thinking": False},
    }


def _answer_json(answer: dict[str, Any]) -> dict[str, Any]:
    """The JSON object the model wrote, wherever the server put its text."""
    try:
        message = answer["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError("the model's server sent an answer without a message") from None
    # Some models put their answer in the field meant for their reasoning.
    text = (message.get("content") or "").strip() or (
        message.get("reasoning_content") or ""
    ).strip()
    start, end = text.find("{"), text.rfind("}")
    try:
        parsed = json.loads(text[start : end + 1]) if 0 <= start < end else None
    except ValueError:
        parsed = None
    if not isinstance(parsed, dict):
        raise RuntimeError(f"the model did not answer with the form it was given: {text[:200]!r}")
    return parsed
