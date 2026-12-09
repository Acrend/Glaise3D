"""The repositories the shape worker downloads its models from."""

from __future__ import annotations

import re

from glaise_shape import weights


def test_every_repository_is_pinned_to_a_commit():
    # The module says so: the code is only known to work with the files it was tried with.
    for repo in (*weights.REPOS, *weights.INT8_REPOS, *weights.PIXAL_REPOS):
        assert re.fullmatch(r"[0-9a-f]{40}", repo.revision or ""), repo.id
