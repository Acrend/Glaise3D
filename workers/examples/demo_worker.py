"""A complete small worker, using only the public API of the SDK.

It has one task, `demo.generate`, that walks through three stages (encoding, sampling with steps,
decoding) and writes a small SVG file with the prompt in it. No model is involved: `load`, `park`
and `unload` only sleep or print, which is enough to see the whole life cycle.
Pass `model: "demo-model-small"` in the run request to try the other simulated model.

Run it (from the repository root, with the SDK on the path):

    PYTHONPATH=workers/sdk/src GLAISE_DATA_DIR=data/demo python workers/examples/demo_worker.py

`GLAISE_DEMO_SPEED` scales every pause: 1 is a few seconds per job, 0.01 is almost instant.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Literal
from xml.sax.saxutils import escape

from glaise_worker import Job, Licence, Model, Result, Worker, serve, task


@dataclass
class GenerateParams:
    prompt: str = field(metadata={"min_length": 1, "description": "What to draw"})
    width: int = field(default=512, metadata={"minimum": 64, "maximum": 2048})
    seed: int | None = field(default=None, metadata={"minimum": 0, "maximum": 4294967295})
    # The control plane's tests ask for a failure the same way with the simulated worker.
    simulate_failure: Literal["out_of_memory", "internal"] | None = field(
        default=None,
        metadata={"description": "Demo only: make the job fail halfway with this error code."},
    )


class DemoWorker(Worker):
    name = "demo"
    simulated = True  # it fakes its results: say so, the interface shows it
    models = [
        Model(
            id="demo-model",
            title="Demo model (simulated)",
            licence=Licence(name="Apache-2.0", commercial_use="allowed"),
            vram_mb=1000,
            ram_mb=2000,
            parked_ram_mb=500,
            role="image",
            summary="Draws a simple SVG from a text prompt.",
        ),
        Model(
            id="demo-model-small",
            title="Demo model small (simulated)",
            licence=Licence(name="Apache-2.0", commercial_use="allowed"),
            vram_mb=500,
            ram_mb=1000,
            parked_ram_mb=250,
            role="image",
            variant_of="demo-model",
            variant="small",
            summary="Draws a simple SVG with a smaller simulated memory footprint.",
        ),
    ]

    def __init__(self, speed: float = 1.0) -> None:
        self.speed = speed

    def load(self, model: Model, job: Job) -> None:
        # A real worker moves weights to the GPU here, from RAM after `park` or from disk.
        for step in range(1, 5):
            self._pause(0.1)
            job.progress("loading", "Loading the model", step=step, total=4, fraction=step / 4)

    def park(self) -> None:
        self._pause(0.05)  # GPU -> RAM

    def unload(self) -> None:
        self._pause(0.05)  # drop it

    @task("demo.generate", title="Draw a demo picture", models=("demo-model", "demo-model-small"))
    def generate(self, params: GenerateParams, job: Job) -> Result:
        job.progress("encoding", "Encoding the prompt", fraction=0.1)
        self._pause(0.2)

        steps = 10
        for step in range(1, steps + 1):
            # `progress` raises `Cancelled` when the control plane asked to stop.
            job.progress(
                "sampling", "Sampling", step=step, total=steps, fraction=0.1 + 0.8 * step / steps
            )
            self._pause(0.1)
            if params.simulate_failure and step == steps // 2:
                self._fail(params.simulate_failure)

        job.progress("decoding", "Decoding the image", fraction=0.95)
        self._pause(0.1)

        seed = params.seed if params.seed is not None else len(params.prompt)
        path = job.output_dir / "demo.svg"  # the SDK created the directory
        path.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{params.width}" '
            f'height="{params.width}">'
            f'<rect width="100%" height="100%" fill="hsl({seed % 360},60%,40%)"/>'
            f'<text x="10" y="30" fill="white">{escape(params.prompt)}</text></svg>',
            encoding="utf-8",
        )
        assert job.model is not None
        return job.result(
            artefacts=[job.artefact("image", path, "image/svg+xml")],
            metadata={"seed": seed, "prompt": params.prompt, "model": job.model.id},
        )

    def _pause(self, seconds: float) -> None:
        time.sleep(seconds * self.speed)

    @staticmethod
    def _fail(kind: str) -> None:
        if kind == "out_of_memory":
            raise MemoryError("simulated out of memory")  # the SDK reports `out_of_memory`
        raise RuntimeError("simulated failure")  # anything else is reported as `internal`


if __name__ == "__main__":
    serve(DemoWorker(speed=float(os.environ.get("GLAISE_DEMO_SPEED", "1"))))
