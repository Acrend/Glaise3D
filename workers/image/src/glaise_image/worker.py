"""The image worker: FLUX.2 klein 4B (Apache-2.0), full precision.

One model, five tasks: a picture from a prompt (`image.generate`), and four that start from a
picture: an edit by an instruction, the front of a character sheet drawn from any photograph, a
back or profile view drawn from that front, and one piece of a character drawn alone. Their texts
are in `prompts.py`. The model is distilled for 4 steps without guidance, so both are fixed for
every task.

Memory life cycle (the SDK calls these, the control plane decides when):

    disk --load--> RAM --load--> GPU --park--> RAM --load--> GPU ... --unload--> nothing

`torch`, `diffusers` and `huggingface_hub` are never imported at the top of a module of this
package: see `torch_backend.py` for why. This file only reaches them through `self.backend`.
"""

from __future__ import annotations

import gc
import logging
import secrets
from typing import Any, Literal

from glaise_worker import Job, Licence, Model, Result, Worker, task, torch_memory

from . import picture, prompts, weights
from .params import CharacterParams, EditParams, GenerateParams, PieceParams, ViewParams
from .torch_backend import TorchBackend

log = logging.getLogger(__name__)

MODEL_ID = "flux-2-klein-4b"
STEPS = 4  # the distilled model's own number of steps
GUIDANCE = 1.0  # a distilled model has no classifier-free guidance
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
    # Measured on 2026-12-05 on an RTX 5090, 1024x1024, 4 steps, weights on disk, rounded up by
    # about 10 %. vram_mb: peak of PyTorch's reserved memory over a cold load and a run (18082 MiB
    # measured). ram_mb: peak resident memory of the process during the cold load (9500 MiB).
    # parked_ram_mb: what the parked pipeline adds to the process (17280 MiB parked, minus about
    # 2000 MiB that PyTorch and the CUDA context hold anyway).
    # The reduced need is the slowest placement, the layers taking turns (`sequential`): 2508 MiB
    # of VRAM and 17.3 GB of RAM measured under a budget of 6700 MiB (scripts/gpu-memory-tiers.sh),
    # about 5 s a picture instead of 3. Between the two, components take turns (`offload`): 8232
    # MiB of VRAM, 20.0 GB of RAM, about 7 s. The worker takes the fastest placement that the
    # budget and the free memory allow; the plan counts the smallest.
    models = [
        Model(
            id=MODEL_ID,
            title="FLUX.2 klein 4B",
            licence=Licence(
                name="Apache-2.0",
                commercial_use="allowed",
                url="https://huggingface.co/black-forest-labs/FLUX.2-klein-4B",
            ),
            vram_mb=20000,
            ram_mb=10500,
            parked_ram_mb=17000,
            reduced_vram_mb=3200,
            reduced_ram_mb=21000,
            repos=(weights.REPO,),
        )
    ]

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
            path = self._find_weights(job)
            job.check()
            job.progress("loading", "Reading the model into memory", fraction=0.6)
            self._pipe = self.backend.open_pipeline(path)
            job.check()
        job.progress("loading", "Moving the model to the GPU", fraction=0.85)
        torch_memory.cap_vram(self.vram_budget_mb)
        self._remove_offload_hooks()  # a parked model may have been placed another way
        sizes = _weights_mb(self._pipe)
        usable = self._usable_vram_mb()
        placement = choose_placement(sum(sizes), max(sizes, default=0), usable)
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
        self._on_gpu = True
        job.progress("loading", "Model ready", fraction=1.0)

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
        if pipe is not None:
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

    @task("image.generate", title="Generate an image", model=MODEL_ID)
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

    @task("image.edit", title="Edit an image", model=MODEL_ID, starts_creation=True)
    def edit(self, params: EditParams, job: Job) -> Result:
        reference = self._reference(job, params.image)
        width, height = prompts.edit_size(*reference.size)  # the shape of the source
        prompt = prompts.edit_prompt(params.instruction)
        return self._draw(job, prompt, width, height, params.seed, reference)

    @task(
        "image.character",
        title="Draw a character sheet front",
        model=MODEL_ID,
        starts_creation=True,
    )
    def character(self, params: CharacterParams, job: Job) -> Result:
        reference = self._reference(job, params.image)
        prompt = prompts.front_prompt(
            params.subject, params.pose, params.keep_held, params.precision
        )
        return self._draw(job, prompt, *prompts.SHEET_SIZE, params.seed, reference)

    @task("image.view", title="Draw a character sheet view", model=MODEL_ID)
    def view(self, params: ViewParams, job: Job) -> Result:
        reference = self._reference(job, params.image)
        prompt = prompts.view_prompt(params.view, params.pose)
        return self._draw(job, prompt, *prompts.SHEET_SIZE, params.seed, reference)

    @task("image.piece", title="Draw a piece of a character", model=MODEL_ID, starts_creation=True)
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
        reference: Any | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Result:
        """Run the model once and write `image.png`. `reference` is the picture to start from."""
        seed = seed if seed is not None else secrets.randbits(32)

        def on_step_end(_pipe: Any, step: int, _timestep: Any, tensors: dict[str, Any]) -> Any:
            # Raises `Cancelled` when asked to: the pipeline stops between two steps.
            job.progress(
                "sampling",
                "Sampling",
                step=step + 1,
                total=STEPS,
                fraction=0.1 + 0.85 * (step + 1) / STEPS,
            )
            return tensors

        # FLUX.2 klein takes reference pictures as `image`, a list of PIL pictures (it scales
        # them to about a megapixel itself). Without one, it draws from the prompt alone.
        references = {} if reference is None else {"image": [reference]}
        job.progress("encoding", "Reading the prompt", fraction=0.05)
        try:
            with self.backend.inference_mode():
                output = self._pipe(
                    prompt=prompt,
                    width=width,
                    height=height,
                    num_inference_steps=STEPS,
                    guidance_scale=GUIDANCE,
                    generator=self.backend.make_generator(seed),
                    callback_on_step_end=on_step_end,
                    **references,
                )
        except BaseException:
            # A stopped run leaves components on the GPU: let diffusers put its hooks in order.
            if self._offloaded:
                self._pipe.maybe_free_model_hooks()
            raise

        path = job.output_dir / "image.png"
        output.images[0].convert("RGB").save(path, format="PNG")  # no alpha: the 3D step needs RGB
        return job.result(
            artefacts=[job.artefact("image", path, "image/png")],
            metadata={
                "seed": seed,
                "width": width,
                "height": height,
                "steps": STEPS,
                "prompt_sent": prompt,
                **(metadata or {}),
            },
        )


def _weights_mb(pipe: Any) -> list[int]:
    """The size of each part of the pipeline that holds weights, in MiB."""
    return [
        sum(p.numel() * p.element_size() for p in component.parameters()) // (1024 * 1024)
        for component in pipe.components.values()
        if hasattr(component, "parameters")  # the transformer, the text encoder, the VAE
    ]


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
