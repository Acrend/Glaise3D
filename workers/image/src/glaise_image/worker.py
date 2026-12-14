"""The image worker: FLUX.2 klein 4B, FLUX 3 Klein and Qwen-Image 2.1 Turbo.

Seven tasks: a picture from a prompt (`image.generate`), and six that start from a picture:
an edit, a character sheet front, a view drawn from that front, a character piece, the head of a
3D character drawn again sharp (`image.head`, ADR 0055), and the drawings of a head topology
study over the renders of its head (`image.topology`, ADR 0067).
Their texts and sizes are in `prompts.py`. The prototype used Qwen only for generation.

Memory life cycle (the SDK calls these, the control plane decides when):

    disk --load--> RAM --load--> GPU --park--> RAM --load--> GPU ... --unload--> nothing

`torch`, `diffusers` and `huggingface_hub` are never imported at the top of a module of this
package: see `torch_backend.py` for why. This file only reaches them through `self.backend`.
"""

from __future__ import annotations

import gc
import json
import logging
import secrets
from pathlib import Path
from typing import Any, Literal

from PIL import Image

from glaise_worker import InvalidParams, Job, Model, Result, Worker, task, torch_memory

from . import flux2, flux3, picture, prompts, qwen, weights
from .flux2 import STEPS
from .params import (
    CharacterParams,
    EditParams,
    GenerateParams,
    HeadParams,
    PieceParams,
    TopologyParams,
    ViewParams,
)
from .torch_backend import TorchBackend

log = logging.getLogger(__name__)

MODEL_ID = flux2.BASE.id
REFERENCE_MODELS = tuple(model.id for model in (*flux2.MODELS, *flux3.MODELS))
GENERATE_MODELS = (*REFERENCE_MODELS, *(model.id for model in qwen.MODELS))
SAMPLING = {
    flux2.BASE.id: (STEPS, {"guidance_scale": flux2.GUIDANCE}),
    flux3.BASE.id: (flux3.STEPS, {}),
    qwen.BASE.id: (qwen.STEPS, {"true_cfg_scale": qwen.GUIDANCE}),
    flux3.INT8.id: (flux3.INT8_STEPS, {}),
}

# What the activations (latents, the decoder of the image) need on top of the weights.
VRAM_MARGIN_MB = 5 * 1024


# What the largest component needs beside its own weights while it works alone on the GPU.
TURN_MARGIN_MB = 1536

Placement = Literal["gpu", "offload", "sequential"]


def choose_placement(
    weights_mb: int,
    largest_mb: int,
    usable_vram_mb: int,
    margin_mb: int = VRAM_MARGIN_MB,
    turn_margin_mb: int = TURN_MARGIN_MB,
) -> Placement:
    """Where the weights go, from the fastest way that fits to the slowest.

    Everything on the GPU when all the weights and a margin fit. Else the components take turns
    (`offload`): one at a time on the GPU, which needs room for the largest. Else the layers of
    a component take turns (`sequential`): it runs on any card, several times slower.
    """
    if weights_mb + margin_mb <= usable_vram_mb:
        return "gpu"
    return "offload" if largest_mb + turn_margin_mb <= usable_vram_mb else "sequential"


class ImageWorker(Worker):
    name = "image"
    models = [*flux2.MODELS, *flux3.MODELS, *qwen.MODELS]

    def __init__(self, backend: Any | None = None, find_weights: Any | None = None) -> None:
        self.backend = backend or TorchBackend()
        self._find_weights = find_weights or weights.ensure_weights
        self._pipe: Any | None = None  # in RAM or on the GPU: `_on_gpu` tells which
        self._on_gpu = False
        self._offloaded = False  # diffusers' model offload is active (hooks are installed)

    # ─── Memory operations ──────────────────────────────────────────────────────────────────────

    def load(self, model: Model, job: Job) -> None:
        if self._pipe is None:
            job.progress("loading", "Looking for the model on disk", fraction=0.0)
            self._pipe = self._open_model(model, job)
            job.check()
        job.progress("loading", "Moving the model to the GPU", fraction=0.85)
        torch_memory.cap_vram(self.vram_budget_mb)
        if isinstance(self._pipe, flux3.ModularImagePipeline):
            # The stages take turns on the GPU: each one has what is usable less its margin.
            self._pipe.place(self._usable_vram_mb() - TURN_MARGIN_MB)
        else:
            self._place_pipeline(model)
        self._on_gpu = True
        job.progress("loading", "Model ready", fraction=1.0)

    def _open_model(self, model: Model, job: Job) -> Any:
        paths = (
            [self._find_weights(job)]
            if model.id == MODEL_ID
            else weights.ensure_model_weights(job, model)
        )
        job.check()
        label = (
            "Quantizing the model in NF4" if model == flux2.NF4 else "Reading the model into memory"
        )
        job.progress("loading", label, fraction=0.6)
        path = paths[0]
        family = model.variant_of or model.id
        if model in (flux3.INT8, flux3.INT8_UPSAMPLED):
            return self.backend.open_flux3_int8(
                path, paths[1], paths[2] if len(paths) > 2 else None
            )
        if family == flux3.BASE.id:
            return self.backend.open_flux3(path, paths[1], flux3.checkpoint_path(model, paths))
        if family == qwen.BASE.id:
            return self.backend.open_qwen(path)
        checkpoint = paths[1] / model.repos[1].files[0] if len(paths) > 1 else None
        if model == flux2.NF4:
            return self.backend.open_nf4(path, self.vram_budget_mb)
        if checkpoint is not None:
            encoder = paths[2] / model.repos[2].files[0] if len(paths) > 2 else None
            return self.backend.open_flux2_variant(path, checkpoint, encoder)
        return self.backend.open_pipeline(path)

    def _place_pipeline(self, model: Model) -> None:
        self._remove_offload_hooks()  # a parked model may have been placed another way
        sizes = _weights_mb(self._pipe)
        usable = self._usable_vram_mb()
        family = model.variant_of or model.id
        if family == qwen.BASE.id:
            # The prototype puts the full Qwen pipeline on the GPU if it fits with the
            # activation margin. Otherwise the components take turns.
            placement = "gpu" if sum(sizes) + VRAM_MARGIN_MB <= usable else "offload"
        else:
            placement = choose_placement(sum(sizes), max(sizes, default=0), usable)
            if placement == "sequential" and model.variant is not None:
                # Quantised layers are not known to stream one by one: the components take
                # turns, which is how these versions always ran.
                placement = "offload"
        log.info(
            "weights: %d MiB in all, %d MiB for the largest part; %d MiB usable: %s",
            sum(sizes),
            max(sizes, default=0),
            usable,
            placement,
        )
        if placement == "gpu":
            self._pipe.to("cuda")
        elif placement == "offload":
            self._pipe.enable_model_cpu_offload()
        else:
            self._pipe.enable_sequential_cpu_offload()
        self._offloaded = placement != "gpu"

    def on_config(self) -> None:
        torch_memory.cap_vram(self.vram_budget_mb)

    def _usable_vram_mb(self) -> int:
        """The smaller of the budget the control plane gave and what the driver reports free."""
        free = self.backend.free_vram_mb()
        return free if self.vram_budget_mb is None else min(self.vram_budget_mb, free)

    def park(self) -> None:
        """GPU to RAM. The pipeline stays alive, so the next load is a copy, not a disk read."""
        if self._pipe is None:
            return
        if isinstance(self._pipe, flux3.ModularImagePipeline):
            self._pipe.park()
        else:
            self._remove_offload_hooks()  # this also sends the components back to the CPU
            self._pipe.to("cpu")
        self._on_gpu = False
        self.backend.empty_cache()

    def unload(self) -> None:
        """Take the pipeline apart so that its RAM really returns to the system.

        The prototype leaked about 46 GB of RAM per unload and reload: accelerate's offload hooks
        and the pipeline's components reference each other, and a model that is merely
        dereferenced stayed alive in those cycles until the process was killed for lack of RAM.
        So the hooks are removed, the components are detached one by one, and only then is the
        pipeline dropped.
        """
        pipe, self._pipe = self._pipe, None
        self._on_gpu = self._offloaded = False
        if isinstance(pipe, flux3.ModularImagePipeline):
            pipe.unload()
        elif pipe is not None:
            _take_apart(pipe)
        del pipe
        gc.collect()
        gc.collect()  # a second pass frees what the first one's finalisers released
        self.backend.empty_cache()

    def _remove_offload_hooks(self) -> None:
        if self._pipe is not None and self._offloaded:
            self._pipe.remove_all_hooks()
            self._offloaded = False

    def vram_used_mb(self) -> int:
        # PyTorch's reserved memory: it counts this one framework in this one process, so it
        # misses CUDA contexts and anything else on the GPU. Per-process accounting from the
        # driver is planned (performance page of the documentation, item 1).
        return self.backend.reserved_mb()

    def reset_vram_peak(self) -> None:
        self.backend.reset_peak()

    def vram_peak_mb(self) -> int:
        return self.backend.peak_reserved_mb()

    # ─── The tasks ──────────────────────────────────────────────────────────────────────────────
    # Each task writes its prompt and chooses its size; `_draw` runs the model the same way for
    # all. The job's own parameters keep what the user wrote: the metadata says what was sent.

    @task("image.generate", title="Generate an image", models=GENERATE_MODELS)
    def generate(self, params: GenerateParams, job: Job) -> Result:
        framing = prompts.resolve_framing(params.framing, params.prompt)
        width, height = prompts.framing_size(framing)
        return self._draw(
            job,
            prompts.framed_prompt(params.prompt, framing),
            params.width if params.width is not None else width,
            params.height if params.height is not None else height,
            params.seed,
            metadata={"framing": framing},
        )

    @task("image.edit", title="Edit an image", models=REFERENCE_MODELS, starts_creation=True)
    def edit(self, params: EditParams, job: Job) -> Result:
        reference = self._reference(job, params.image)
        width, height = prompts.edit_size(*reference.size)  # the shape of the source
        prompt = prompts.edit_prompt(params.instruction)
        return self._draw(job, prompt, width, height, params.seed, reference)

    @task(
        "image.character",
        title="Draw a character sheet front",
        models=REFERENCE_MODELS,
        starts_creation=True,
    )
    def character(self, params: CharacterParams, job: Job) -> Result:
        reference = self._reference(job, params.image)
        prompt = prompts.front_prompt(
            params.subject, params.pose, params.keep_held, params.precision
        )
        return self._draw(job, prompt, *prompts.SHEET_SIZE, params.seed, reference)

    @task("image.view", title="Draw a character sheet view", models=REFERENCE_MODELS)
    def view(self, params: ViewParams, job: Job) -> Result:
        reference = self._reference(job, params.image)
        prompt = prompts.view_prompt(params.view, params.pose)
        return self._draw(job, prompt, *prompts.SHEET_SIZE, params.seed, reference)

    @task(
        "image.piece",
        title="Draw a piece of a character",
        models=REFERENCE_MODELS,
        starts_creation=True,
    )
    def piece(self, params: PieceParams, job: Job) -> Result:
        reference = self._reference(job, params.image)
        metadata: dict[str, Any] = {"role": params.role, "mirror": params.role in prompts.MIRRORED}
        key = None
        if prompts.needs_key(params.role, params.prompt):
            # the hair's mannequin takes the colour the character wears least; the assembly
            # removes that colour afterwards, so it must be known
            key = metadata["key"] = prompts.free_key_of(reference)
        prompt = prompts.piece_prompt(params.role, params.what, params.prompt, key)
        return self._draw(job, prompt, *prompts.PIECE_SIZE, params.seed, reference, metadata)

    @task("image.head", title="Draw the head of a 3D character again", models=REFERENCE_MODELS)
    def head(self, params: HeadParams, job: Job) -> Result:
        bundle = read_head_bundle(job.input_file(params.head, "head"))
        references = [self._reference(job, bundle["render"])]
        prompt = prompts.HEAD_PROMPT
        # The head cut from the source picture, when the bundle has it: the render gives the
        # outline, the source the colours and the detail the texture lost (ADR 0055).
        if isinstance(bundle.get("source"), str) and bundle["source"]:
            references.append(self._reference(job, bundle["source"]))
            prompt = prompts.HEAD_WITH_SOURCE_PROMPT
        result = self._draw(
            job,
            prompt,
            *prompts.HEAD_SIZE,
            params.seed,
            references,
            {"strength": params.strength},
            role="head_picture",
            start=references[0],
            strength=params.strength,
        )
        bundle["picture"] = result.artefacts[0].path
        path = job.output_dir / HEAD_BUNDLE_FILE
        path.write_text(json.dumps(bundle), encoding="utf-8")
        result.artefacts.insert(0, job.artefact("head", path, "application/json"))
        return result

    @task(
        "image.topology",
        title="Draw over the renders of a head topology study",
        models=REFERENCE_MODELS,
    )
    def topology(self, params: TopologyParams, job: Job) -> Result:
        bundle = read_topology_bundle(job.input_file(params.topology, "topology"))
        requests = bundle["requests"]
        drawings = []
        artefacts = []
        steps = 0
        for index, request in enumerate(requests):
            role, view, size = request["role"], request["view"], request["size"]
            render = self._reference(job, request["render"])
            # The render is drawn over at the size asked for; the drawing is saved at the size of
            # the render, where the study reads it.
            reference = render.resize((size, size), Image.Resampling.LANCZOS)
            share = (index / len(requests), (index + 1) / len(requests))
            image, steps = self._sample(
                job,
                prompts.TOPOLOGY_PROMPTS[role],
                size,
                size,
                params.seed,
                [reference],
                span=share,
                label=f"Drawing the {role} of view {view}",
            )
            path = job.output_dir / f"topology_{role}_{view}.png"
            image.convert("RGB").resize(render.size, Image.Resampling.LANCZOS).save(path, "PNG")
            artefact = job.artefact("topology_drawing", path, "image/png")
            artefacts.append(artefact)
            drawings.append({"role": role, "view": view, "picture": artefact.path})
        bundle["drawings"] = drawings
        bundle_path = job.output_dir / TOPOLOGY_BUNDLE_FILE
        bundle_path.write_text(json.dumps(bundle, indent=1), encoding="utf-8")
        return job.result(
            artefacts=[job.artefact("topology", bundle_path, "application/json"), *artefacts],
            metadata={"seed": params.seed, "steps": steps, "drawings": len(drawings)},
        )

    def _reference(self, job: Job, path: str) -> Any:
        job.progress("reading", "Reading the source picture", fraction=0.02)
        return picture.open_reference(job.input_file(path, "image"))

    def _draw(
        self,
        job: Job,
        prompt: str,
        width: int,
        height: int,
        seed: int | None,
        reference: Any | list[Any] | None = None,
        metadata: dict[str, Any] | None = None,
        role: str = "image",
        start: Any | None = None,
        strength: float = 1.0,
    ) -> Result:
        """Run the model once and write `image.png`. `reference` is the picture to start from,
        or several, in the order the prompt names them.

        `role` is the artefact's: `image` makes it the picture of the creation.
        """
        seed = seed if seed is not None else secrets.randbits(32)
        image, steps = self._sample(
            job, prompt, width, height, seed, reference, start=start, strength=strength
        )
        path = job.output_dir / "image.png"
        image.convert("RGB").save(path, format="PNG")  # no alpha: the 3D step needs RGB
        return job.result(
            artefacts=[job.artefact(role, path, "image/png")],
            metadata={
                "seed": seed,
                "width": width,
                "height": height,
                "steps": steps,
                "prompt_sent": prompt,
                **(metadata or {}),
            },
        )

    def _sample(
        self,
        job: Job,
        prompt: str,
        width: int,
        height: int,
        seed: int,
        reference: Any | list[Any] | None = None,
        start: Any | None = None,
        strength: float = 1.0,
        span: tuple[float, float] = (0.0, 1.0),
        label: str = "Sampling",
    ) -> tuple[Any, int]:
        """Run the model once: the picture, and the number of steps it took. The progress it
        reports fills `span` of the job's bar (a task that draws several pictures shares it)."""
        model = job.model or flux2.BASE
        # A version samples as its base model does, unless it has its own entry.
        steps, guidance = SAMPLING.get(model.id) or SAMPLING[model.variant_of or model.id]
        low, high = span

        def report(stage: str, text: str, fraction: float, step: int = 0, total: int = 0) -> None:
            job.progress(
                stage, text, step=step, total=total, fraction=low + (high - low) * fraction
            )

        def report_step(step: int, start: float = 0.1) -> None:
            report("sampling", label, start + (0.95 - start) * step / steps, step, steps)

        def on_step_end(_pipe: Any, step: int, _timestep: Any, tensors: dict[str, Any]) -> Any:
            # Raises `Cancelled` when asked to: the pipeline stops between two steps.
            report_step(step + 1)
            return tensors

        inputs = {
            "prompt": prompt,
            "width": width,
            "height": height,
            "num_inference_steps": steps,
            **guidance,
        }
        # Both FLUX families take a list of PIL images for reference-conditioned drawing.
        if reference is not None:
            inputs["image"] = reference if isinstance(reference, list) else [reference]
        try:
            with self.backend.inference_mode():
                if isinstance(self._pipe, flux3.ModularImagePipeline):
                    if self._pipe.rewrites_prompt:
                        report("upsampling", "Rewriting the prompt", 0.05)
                    else:
                        report("encoding", "Reading the prompt", 0.05)
                    image = self._pipe.draw(
                        lambda step: report_step(step, start=0.45),
                        start=start,
                        strength=strength,
                        generator=self.backend.make_generator(seed),
                        **inputs,
                    )
                else:
                    report("encoding", "Reading the prompt", 0.05)
                    image = self._pipe(
                        generator=self.backend.make_generator(seed),
                        callback_on_step_end=on_step_end,
                        **inputs,
                    ).images[0]
        except BaseException:
            # A stopped run leaves components on the GPU: let diffusers put its hooks in order.
            if self._offloaded:
                self._pipe.maybe_free_model_hooks()
            raise
        return image, steps


def _weights_mb(pipe: Any) -> list[int]:
    """The size of each part of the pipeline that holds weights, in MiB.

    Buffers count too: the FP8 encoder keeps its weights in buffers (`fp8.py`).
    """
    return [
        sum(t.numel() * t.element_size() for t in _tensors(component)) // (1024 * 1024)
        for component in pipe.components.values()
        if hasattr(component, "parameters")  # the transformer, the text encoder, the VAE
    ]


def _tensors(component: Any) -> list[Any]:
    buffers = component.buffers() if hasattr(component, "buffers") else ()
    return [*component.parameters(), *buffers]


def _take_apart(pipe: Any) -> None:
    """Remove every hook and every reference from the pipeline to its components."""
    for step in (pipe.remove_all_hooks, pipe.maybe_free_model_hooks, pipe.remove_all_hooks):
        try:
            step()
        except Exception:
            log.debug("tear-down step %s failed", getattr(step, "__name__", step), exc_info=True)
    for name, component in list(pipe.components.items()):
        for hooks in ("_forward_pre_hooks", "_forward_hooks"):
            getattr(component, hooks, {}).clear()
        try:
            setattr(pipe, name, None)
        except Exception:
            log.debug("could not detach %s", name, exc_info=True)


# The bundle the jobs of the head pass to each other (ADR 0055); the shape worker writes it.
HEAD_BUNDLE_FORMAT = "glaise3d.head/1"
HEAD_BUNDLE_FILE = "head.json"


def read_head_bundle(path: Any) -> dict[str, Any]:
    """The bundle of `shape.head_cut`. Raises `InvalidParams` for anything else."""
    try:
        bundle = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as error:
        raise InvalidParams(f"`head`: it is not JSON: {error}") from error
    if not isinstance(bundle, dict) or bundle.get("format") != HEAD_BUNDLE_FORMAT:
        raise InvalidParams(f"`head`: it is not a {HEAD_BUNDLE_FORMAT} bundle")
    if not isinstance(bundle.get("render"), str) or not bundle["render"]:
        raise InvalidParams("`head`: it names no drawing of the head (`render`)")
    return bundle


# The bundle the jobs of a head topology study pass to each other (ADR 0067); the shape worker
# writes it, this worker adds the drawings.
TOPOLOGY_BUNDLE_FORMAT = "glaise3d.topology/1"
TOPOLOGY_BUNDLE_FILE = "topology.json"


def read_topology_bundle(path: Path) -> dict[str, Any]:
    """The bundle of `shape.topology_prepare`. Raises `InvalidParams` for anything else."""
    try:
        bundle = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as error:
        raise InvalidParams(f"`topology`: it is not JSON: {error}") from error
    if not isinstance(bundle, dict) or bundle.get("format") != TOPOLOGY_BUNDLE_FORMAT:
        raise InvalidParams(f"`topology`: it is not a {TOPOLOGY_BUNDLE_FORMAT} bundle")
    requests = bundle.get("requests")
    if not isinstance(requests, list) or not requests:
        raise InvalidParams("`topology`: it asks for no drawing (`requests`)")
    for index, request in enumerate(requests):
        where = f"`topology`: request {index}"
        if not isinstance(request, dict):
            raise InvalidParams(f"{where} is not an object")
        if request.get("role") not in prompts.TOPOLOGY_PROMPTS:
            raise InvalidParams(f"{where} has an unknown role {request.get('role')!r}")
        view, size = request.get("view"), request.get("size")
        if isinstance(view, bool) or not isinstance(view, int):
            raise InvalidParams(f"{where} names no view")
        if (
            isinstance(size, bool)
            or not isinstance(size, int)
            or not 256 <= size <= 2048
            or size % 16
        ):
            raise InvalidParams(f"{where} asks for a size that is not 256 to 2048 by 16")
        if not isinstance(request.get("render"), str) or not request["render"]:
            raise InvalidParams(f"{where} names no render")
    return bundle
