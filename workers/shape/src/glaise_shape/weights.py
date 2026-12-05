"""The four repositories TRELLIS.2 needs, and where their files are once downloaded.

Every revision is pinned. The code at docker/workers/shape.Dockerfile's commit of TRELLIS.2 is
only known to work with these files, and one repository (the cut-out model) holds Python code
that is executed: "the latest" of someone else's repository must never run by itself.
"""

from __future__ import annotations

from collections.abc import Callable

from glaise_worker import Job, weights
from glaise_worker.weights import Repo

from .backend import Folders

REPOS = (
    # The networks of TRELLIS.2 (MIT). Its two encoders are not wanted: they turn an existing
    # mesh into a latent, which generation never does.
    Repo(
        "microsoft/TRELLIS.2-4B",
        folders=(
            "ckpts/ss_flow_",
            "ckpts/slat_flow_",
            "ckpts/shape_dec_",
            "ckpts/tex_dec_",
        ),
        files=("pipeline.json",),
        revision="af44b45f2e35a493886929c6d786e563ec68364d",
    ),
    # One decoder of the first TRELLIS (MIT), which TRELLIS.2 reuses.
    Repo(
        "microsoft/TRELLIS-image-large",
        folders=("ckpts/ss_dec_conv3d_16l8_fp16.",),
        revision="25e0d31ffbebe4b5a97464dd851910efc3002d96",
    ),
    # How TRELLIS.2 reads the picture. Meta gives it under its own licence, to accounts that
    # accepted it: the only part of the chain that is not freely downloadable.
    Repo(
        "facebook/dinov3-vitl16-pretrain-lvd1689m",
        files=("config.json", "model.safetensors"),
        revision="ea8dc2863c51be0a264bab82070e3e8836b02d51",
        access_url="https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m",
    ),
    # The cut-out model (MIT), with its code.
    Repo(
        "ZhengPeng7/BiRefNet",
        files=("config.json", "model.safetensors", "birefnet.py", "BiRefNet_config.py"),
        revision="e2bf8e4460fc8fa32bba5ea4d94b3233d367b0e4",
    ),
)

FindWeights = Callable[[Job], Folders]


def ensure_weights(job: Job) -> Folders:
    """The folders of the four repositories, complete, downloading what is missing first."""
    trellis, structure_decoder, image_encoder, cut_out = weights.ensure(job, REPOS)
    return Folders(trellis, structure_decoder, image_encoder, cut_out)
