"""Background removal for either shape engine. Keep one network in RAM between jobs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from glaise_worker import InvalidParams, Job, Licence, Model, ModelMissing
from glaise_worker.weights import Repo

from .weights import cached_files, ensure_repos

CutoutId = Literal["birefnet", "rmbg-2.0"]
SIDE = 1024
FILES = ("config.json", "model.safetensors", "birefnet.py", "BiRefNet_config.py")
RMBG_URL = "https://huggingface.co/briaai/RMBG-2.0"

# The prototype catalogue reports 0.4 GB and 0.8 GB on disk and no isolated peaks.
# Use the weight footprint as the estimate here. The TRELLIS.2 budget already includes cutout.
BIREFNET = Model(
    id="birefnet",
    title="BiRefNet",
    role="cutout",
    summary="Default background removal.",
    licence=Licence("MIT", "allowed", "https://huggingface.co/ZhengPeng7/BiRefNet"),
    vram_mb=425,
    ram_mb=425,
    parked_ram_mb=425,
    download_mb=425,
    repos=(
        Repo(
            "ZhengPeng7/BiRefNet",
            files=FILES,
            revision="e2bf8e4460fc8fa32bba5ea4d94b3233d367b0e4",
        ),
    ),
)
RMBG = Model(
    id="rmbg-2.0",
    title="RMBG-2.0",
    role="cutout",
    summary="The original TRELLIS.2 background remover. Gated and for non-commercial use.",
    licence=Licence("CC BY-NC 4.0", "forbidden", RMBG_URL),
    vram_mb=845,
    ram_mb=845,
    parked_ram_mb=845,
    download_mb=845,
    repos=(
        Repo(
            "briaai/RMBG-2.0",
            files=FILES,
            revision="5df4c9c76d8170882c34f6986e848ee07fd0ba43",
            access_url=RMBG_URL,
        ),
    ),
)


class Cutouts:
    def __init__(self) -> None:
        self._id: str | None = None
        self._network: Any = None

    def load(self, selected: str, job: Job) -> None:
        if selected != self._id:
            self.clear()
        if selected == BIREFNET.id:
            (folder,) = ensure_repos(job, BIREFNET.repos)
        elif selected == RMBG.id:
            folder = _rmbg_folder()
        else:
            raise InvalidParams(f"Unknown cutout model {selected!r}.")
        if self._network is None:
            job.check()
            self._network = _read_network(folder)
            self._id = selected

    def cut(self, selected: str, picture: Any, job: Job) -> Any:
        self.load(selected, job)
        if selected == RMBG.id:
            return cut_rmbg(self._network, picture)
        return cut_birefnet(self._network, picture)

    def clear(self) -> None:
        self._network = None
        self._id = None


def _rmbg_folder() -> Path:
    # The Models window asks for consent and uses the SDK's fetch operation. An existing pinned
    # Hub snapshot can also be used offline, even if it predates the SDK's download record.
    (repo,) = RMBG.repos
    if (folder := cached_files(repo)) is not None:
        return folder
    raise ModelMissing(
        "Download RMBG-2.0 in the Models window after accepting its non-commercial licence. "
        f"Hugging Face access is required at {RMBG_URL}."
    )


def _read_network(folder: Path) -> Any:
    from transformers import AutoModelForImageSegmentation

    return AutoModelForImageSegmentation.from_pretrained(
        str(folder), trust_remote_code=True, local_files_only=True, use_safetensors=True
    ).eval()


def cut_birefnet(network: Any, picture: Any) -> Any:
    """An RGB picture in, the same picture with the subject's transparency (RGBA) out."""
    import numpy as np
    import torch
    import torch.nn.functional as F
    from PIL import Image

    pixels = torch.from_numpy(np.asarray(picture.convert("RGB"))).permute(2, 0, 1).float() / 255
    mean = torch.tensor([0.485, 0.456, 0.406]).view(3, 1, 1)
    deviation = torch.tensor([0.229, 0.224, 0.225]).view(3, 1, 1)
    batch = F.interpolate(pixels.unsqueeze(0), size=(SIDE, SIDE), mode="bilinear", antialias=True)
    batch = (batch - mean) / deviation
    try:
        network.to("cuda")
        with torch.inference_mode():
            opacity = network(batch.to("cuda"))[-1].sigmoid().float().cpu()
    finally:
        network.to("cpu")
    opacity = F.interpolate(opacity, size=(picture.height, picture.width), mode="bilinear")
    alpha = Image.fromarray((opacity[0, 0].clamp(0, 1) * 255).round().byte().numpy(), "L")
    result = picture.convert("RGB").copy()
    result.putalpha(alpha)
    return result


def cut_rmbg(network: Any, picture: Any) -> Any:
    """TRELLIS.2's original preprocessing and mask resize for BRIA's weights."""
    import torch
    from torchvision.transforms import Compose, Normalize, Resize, ToPILImage, ToTensor

    transform = Compose(
        [Resize((SIDE, SIDE)), ToTensor(), Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])]
    )
    result = picture.convert("RGB")
    batch = transform(result).unsqueeze(0)
    try:
        network.to("cuda")
        with torch.no_grad():
            opacity = network(batch.to("cuda"))[-1].sigmoid().cpu()
    finally:
        network.to("cpu")
    result.putalpha(ToPILImage()(opacity[0].squeeze(0)).resize(result.size))
    return result
