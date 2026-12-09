"""The three repositories TRELLIS.2 needs, and where their files are once downloaded.

Every revision is pinned. The code at docker/workers/shape.Dockerfile's commit of TRELLIS.2 is
only known to work with these files.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from glaise_worker import Job, weights
from glaise_worker.weights import Repo

from .backend import Folders


def checkpoint_files(*names: str) -> tuple[str, ...]:
    return tuple(f"{name}.{extension}" for name in names for extension in ("json", "safetensors"))


SLAT_DECODERS = checkpoint_files(
    "ckpts/shape_dec_next_dc_f16c32_fp16",
    "ckpts/tex_dec_next_dc_f16c32_fp16",
)


REPOS = (
    # The networks of TRELLIS.2 (MIT). Its two encoders are not wanted: they turn an existing
    # mesh into a latent, which generation never does.
    Repo(
        "microsoft/TRELLIS.2-4B",
        files=(
            "pipeline.json",
            *checkpoint_files(
                "ckpts/ss_flow_img_dit_1_3B_64_bf16",
                "ckpts/slat_flow_img2shape_dit_1_3B_512_bf16",
                "ckpts/slat_flow_img2shape_dit_1_3B_1024_bf16",
                "ckpts/slat_flow_imgshape2tex_dit_1_3B_512_bf16",
                "ckpts/slat_flow_imgshape2tex_dit_1_3B_1024_bf16",
            ),
            *SLAT_DECODERS,
        ),
        revision="af44b45f2e35a493886929c6d786e563ec68364d",
    ),
    # One decoder of the first TRELLIS (MIT), which both engines reuse.
    Repo(
        "microsoft/TRELLIS-image-large",
        files=checkpoint_files("ckpts/ss_dec_conv3d_16l8_fp16"),
        revision="25e0d31ffbebe4b5a97464dd851910efc3002d96",
    ),
    # Meta distributes DINOv3 to accounts that accepted its licence.
    Repo(
        "facebook/dinov3-vitl16-pretrain-lvd1689m",
        files=("config.json", "model.safetensors"),
        revision="ea8dc2863c51be0a264bab82070e3e8836b02d51",
        access_url="https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m",
    ),
)

# The INT8 ConvRot flows that Comfy-Org repackaged from TRELLIS.2 (MIT), read without ComfyUI
# (ADR 0035): four of the five flows in 5.3 GB instead of 13 GB. The texture flow of the 512 grid
# is not there: the one of 1024 paints that grid too, as in ComfyUI (ADR 0052). The
# configurations, the decoders and the image encoder still come from the repositories above.
INT8_FLOW_FILE = "diffusion_models/trellis_2_int8_convrot.safetensors"
INT8_REPOS = (
    replace(
        REPOS[0],
        files=(
            "pipeline.json",
            *(
                f"ckpts/{name}.json"
                for name in (
                    "ss_flow_img_dit_1_3B_64_bf16",
                    "slat_flow_img2shape_dit_1_3B_512_bf16",
                    "slat_flow_img2shape_dit_1_3B_1024_bf16",
                    "slat_flow_imgshape2tex_dit_1_3B_1024_bf16",
                )
            ),
            *SLAT_DECODERS,
        ),
    ),
    *REPOS[1:],
    Repo(
        "Comfy-Org/TRELLIS.2",
        files=(INT8_FLOW_FILE,),
        revision="430a9d09b2416687018c8fe8edced2ad4858a439",
    ),
)

FindWeights = Callable[[Job], Folders]


def ensure_weights(job: Job) -> Folders:
    """The folders of the three repositories, complete, downloading what is missing first."""
    trellis, structure_decoder, image_encoder = ensure_repos(job, REPOS)
    return Folders(trellis, structure_decoder, image_encoder)


PIXAL_FLOW_FILE = "diffusion_models/pixal3d_bf16.safetensors"
MOGE_FILE = "model.pt"
PIXAL_REPOS = (
    replace(
        REPOS[0],
        files=("pipeline.json", *SLAT_DECODERS),
    ),
    *REPOS[1:],
    Repo(
        "Comfy-Org/Pixal3D",
        files=(PIXAL_FLOW_FILE,),
        revision="18e1dedea2294d98e81a74897e6e760fb268ac07",
    ),
    Repo(
        "Ruicheng/moge-2-vitl",
        files=(MOGE_FILE,),
        revision="39c4d5e957afe587e04eec59dc2bcc3be5ecd968",
    ),
)


def cached_files(repo: Repo) -> Path | None:
    """Find an exact file selection in an existing Hub snapshot, including prototype caches.

    The Hub puts completed files in snapshots. The SDK's status additionally requires its
    own record, which a Hub download by the prototype does not write.
    """
    if (folder := weights.find_local(repo)) is not None:
        return folder
    if not repo.files or repo.folders:
        return None
    revision = repo.revision
    if revision is None:
        try:
            revision = (weights.repo_dir(repo) / "refs/main").read_text(encoding="utf-8").strip()
        except OSError:
            return None
        if len(revision) != 40 or any(char not in "0123456789abcdef" for char in revision):
            return None
    folder = weights.snapshot_dir(repo, revision)
    if all((folder / name).is_file() for name in repo.files):
        return folder
    return None


def ensure_repos(job: Job, repos: tuple[Repo, ...]) -> list[Path]:
    """Reuse complete Hub caches from the prototype before asking the SDK to fetch files."""
    available = {repo.id: folder for repo in repos if (folder := cached_files(repo)) is not None}
    missing = [repo for repo in repos if repo.id not in available]
    if missing:
        available.update(
            zip((repo.id for repo in missing), weights.ensure(job, missing), strict=True)
        )
    return [available[repo.id] for repo in repos]


def ensure_pixal_weights(job: Job) -> tuple[Folders, Path, Path]:
    """The reused TRELLIS.2 files and Pixal's own flow and camera checkpoints."""
    trellis, decoder, encoder, flow, moge = ensure_repos(job, PIXAL_REPOS)
    return Folders(trellis, decoder, encoder), flow / PIXAL_FLOW_FILE, moge / MOGE_FILE


def ensure_int8_weights(job: Job) -> Folders:
    """The TRELLIS.2 files less its BF16 flows, and the INT8 file that replaces them."""
    trellis, decoder, encoder, flows = ensure_repos(job, INT8_REPOS)
    return Folders(trellis, decoder, encoder, int8_flows=flows / INT8_FLOW_FILE)
