"""The Gemma judge and the GGUF snapshot used by the prototype."""

from glaise_worker import Licence, Model
from glaise_worker.weights import Repo

from .weights import JudgeModel

GEMMA_12B = JudgeModel(
    model=Model(
        id="gemma-4-12b",
        title="Gemma 4 12B",
        licence=Licence(
            name="Apache-2.0",
            commercial_use="allowed",
            url="https://huggingface.co/google/gemma-4-12B-it",
        ),
        # Prototype pics.json: 13.63 GiB VRAM and 12.29 GiB RSS on a cold image review.
        # The prototype did not measure a board review with Gemma; use the image peaks.
        vram_mb=13958,
        ram_mb=12585,
        parked_ram_mb=0,
        download_mb=12250,
        repos=(
            Repo(
                "unsloth/gemma-4-12b-it-GGUF",
                files=("gemma-4-12b-it-Q8_0.gguf", "mmproj-F16.gguf"),
                revision="fc034cfff751157913579611efad8462ac1be606",
            ),
        ),
        role="judge",
        variant="q8_0",
        summary="A second opinion from a different model family.",
    ),
    no_think=False,
)
