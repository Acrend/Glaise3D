"""The image worker: text to image with FLUX.2 klein 4B (Apache-2.0), full precision.

One model, one task. The model is distilled for 4 steps without guidance, so both are fixed.

Memory life cycle (the SDK calls these, the control plane decides when):

    disk --load--> RAM --load--> GPU --park--> RAM --load--> GPU ... --unload--> nothing

`torch`, `diffusers` and `huggingface_hub` are never imported at the top of a module of this
package: see `torch_backend.py` for why. This file only reaches them through `self.backend`.
"""

from __future__ import annotations

import gc
import logging
import secrets
from dataclasses import dataclass, field
from typing import Any, Literal

from glaise_worker import Job, Licence, Model, Result, Worker, task

from . import weights
from .torch_backend import TorchBackend

log = logging.getLogger(__name__)

MODEL_ID = "flux-2-klein-4b"
STEPS = 4  # the distilled model's own number of steps
GUIDANCE = 1.0  # a distilled model has no classifier-free guidance
SIZE = {"minimum": 256, "maximum": 2048, "multiple_of": 16}
# What the activations (latents, the decoder of the image) need on top of the weights.
VRAM_MARGIN_MB = 5 * 1024


@dataclass
class GenerateParams:
    prompt: str = field(metadata={"min_length": 1, "description": "What to draw"})
    # Multiples of 16: the model works on latents 16 times smaller than the picture. Declared
    # here, a wrong size is refused before the job starts, not after a model load.
    width: int = field(default=1024, metadata={**SIZE, "description": "Width in pixels"})
    height: int = field(default=1024, metadata={**SIZE, "description": "Height in pixels"})
    seed: int | None = field(default=None, metadata={"minimum": 0, "maximum": 4294967295})


def choose_placement(
    weights_mb: int, usable_vram_mb: int, margin_mb: int = VRAM_MARGIN_MB
) -> Literal["gpu", "offload"]:
    """Everything on the GPU when the weights and a margin fit, else components take turns."""
    return "gpu" if weights_mb + margin_mb <= usable_vram_mb else "offload"


class ImageWorker(Worker):
    name = "image"
    # Measured on 2026-12-05 on an RTX 5090, 1024x1024, 4 steps, weights on disk, rounded up by
    # about 10 %. vram_mb: peak of PyTorch's reserved memory over a cold load and a run (18082 MiB
    # measured). ram_mb: peak resident memory of the process during the cold load (9500 MiB).
    # parked_ram_mb: what the parked pipeline adds to the process (17280 MiB parked, minus about
    # 2000 MiB that PyTorch and the CUDA context hold anyway).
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
        self._remove_offload_hooks()  # a parked model may have been placed another way
        weights_mb = _weights_mb(self._pipe)
        if choose_placement(weights_mb, self._usable_vram_mb()) == "gpu":
            self._pipe.to("cuda")
            self._offloaded = False
        else:
            self._pipe.enable_model_cpu_offload()
            self._offloaded = True
        self._on_gpu = True
        job.progress("loading", "Model ready", fraction=1.0)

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

    # ─── The task ───────────────────────────────────────────────────────────────────────────────

    @task("image.generate", title="Generate an image", model=MODEL_ID)
    def generate(self, params: GenerateParams, job: Job) -> Result:
        seed = params.seed if params.seed is not None else secrets.randbits(32)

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

        job.progress("encoding", "Reading the prompt", fraction=0.05)
        try:
            with self.backend.inference_mode():
                output = self._pipe(
                    prompt=params.prompt,
                    width=params.width,
                    height=params.height,
                    num_inference_steps=STEPS,
                    guidance_scale=GUIDANCE,
                    generator=self.backend.make_generator(seed),
                    callback_on_step_end=on_step_end,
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
                "width": params.width,
                "height": params.height,
                "steps": STEPS,
            },
        )


def _weights_mb(pipe: Any) -> int:
    total = 0
    for component in pipe.components.values():
        if hasattr(component, "parameters"):  # the transformer, the text encoder, the VAE
            total += sum(p.numel() * p.element_size() for p in component.parameters())
    return total // (1024 * 1024)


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
