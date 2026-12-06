"""The Qwen judges and the GGUF snapshots used by the prototype."""

from glaise_worker import Licence, Model
from glaise_worker.weights import Repo

from .weights import JudgeModel

QWEN_9B = JudgeModel(
    model=Model(
        id="qwen3.5-9b",
        title="Qwen3.5 9B (8-bit)",
        licence=Licence(
            name="Apache-2.0",
            commercial_use="allowed",
            url="https://huggingface.co/Qwen/Qwen3.5-9B",
        ),
        # Measured 2026-12-05 on an RTX 5090: 10536 MiB more VRAM after loading and answering.
        # The container held 1.2 GiB at rest; the load peak was not caught, so reserve a margin.
        vram_mb=12000,
        ram_mb=3000,
        parked_ram_mb=0,
        download_mb=9962,
        repos=(
            Repo(
                "unsloth/Qwen3.5-9B-GGUF",
                files=("Qwen3.5-9B-Q8_0.gguf", "mmproj-F16.gguf"),
                revision="3885219b6810b007914f3a7950a8d1b469d598a5",
            ),
        ),
        role="judge",
        variant="q8_0",
        summary="The fastest judge, with less detail in its findings.",
    ),
    no_think=True,
)

QWEN_27B = JudgeModel(
    model=Model(
        id="qwen3.8-27b",
        title="Qwen3.8 27B",
        licence=Licence(
            name="Apache-2.0",
            commercial_use="allowed",
            url="https://huggingface.co/Qwen/Qwen3.8-27B",
        ),
        # Prototype pics.json: up to 20.65 GiB VRAM (board) and 19.01 GiB RSS (image).
        # The 12 GiB budget did not cap llama.cpp's VRAM use.
        vram_mb=21146,
        ram_mb=19467,
        parked_ram_mb=0,
        download_mb=19835,
        repos=(
            Repo(
                "unsloth/Qwen3.8-27B-GGUF",
                files=("Qwen3.8-27B-UD-Q5_K_M.gguf", "mmproj-F16.gguf"),
                revision="4af51b3542f775b0a8e4b310bfb3f17e01c306c9",
            ),
        ),
        role="judge",
        variant="ud-q5_k_m",
        summary="The most rigorous judge, with the highest VRAM requirement.",
    ),
    no_think=True,
)
