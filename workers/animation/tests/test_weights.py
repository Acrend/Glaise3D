"""Contract of the weights module: pinned revisions, file paths, ensure_weights."""

from __future__ import annotations

import re

import pytest

from glaise_animation.weights import CHECKPOINT, RUN, TEXT_ENCODER, UNIMATE, Weights, ensure_weights


def test_both_repositories_are_pinned_with_40_hex_characters():
    hex_pattern = re.compile(r"^[0-9a-f]{40}$")
    assert hex_pattern.match(UNIMATE.revision)
    assert hex_pattern.match(TEXT_ENCODER.revision)


def test_every_file_of_unimate_is_inside_the_run_folder():
    prefix = f"{RUN}/"
    for f in UNIMATE.files:
        assert f.startswith(prefix)
    assert CHECKPOINT.startswith(prefix)


@pytest.mark.parametrize("download", [False, True])
def test_ensure_weights_asks_for_both_repos_and_returns_run_folder(tmp_path, monkeypatch, download):
    recorded: list[tuple] = []
    folder_a = tmp_path / "unimate_repo"
    folder_b = tmp_path / "text_encoder_repo"
    folder_a.mkdir()
    folder_b.mkdir()

    def fake(job, repos, download=True):
        recorded.append((repos, download))
        return folder_a, folder_b

    monkeypatch.setattr("glaise_animation.weights.weights.ensure", fake)

    class FakeJob:
        id = "test"

    result = ensure_weights(FakeJob(), download)
    assert len(recorded) == 1
    repos, dl = recorded[0]
    assert repos == [UNIMATE, TEXT_ENCODER]
    assert dl is download
    assert result == Weights(folder_a / RUN, folder_b)
