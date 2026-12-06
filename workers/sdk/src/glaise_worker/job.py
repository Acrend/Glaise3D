"""The job as a handler sees it: progress, cancellation, output directory and artefacts."""

from __future__ import annotations

import mimetypes
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .errors import Cancelled, InvalidParams
from .protocol import Artefact, Progress

if TYPE_CHECKING:
    from .model import Model


@dataclass
class Result:
    """What a task hands back. The SDK adds the measurements."""

    artefacts: list[Artefact] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class Job:
    """One run of a task (or one `load`). The SDK creates it; handlers receive it.

    For a standalone `load` there is no output directory: `output_dir` names a path that is not
    created, and `load` should not write files.
    """

    def __init__(
        self,
        job_id: str,
        data_dir: Path,
        output_dir: Path,
        cancel: threading.Event,
        publish: Callable[[Progress], None],
        model: Model | None = None,
    ) -> None:
        self.id = job_id
        self.data_dir = data_dir
        self.output_dir = output_dir
        self.model = model
        self._cancel = cancel
        self._publish = publish
        # The share of the whole job that the current phase covers: a task that first had to load
        # its model reports its own 0..1 inside the part of the bar that is left.
        self._span = (0.0, 1.0)
        self._forced_stage: str | None = None
        self._fraction = 0.0
        self._progress = Progress(stage="", label="", step=0, total=0, fraction=0.0)

    def progress(
        self,
        stage: str,
        label: str,
        step: int = 0,
        total: int = 0,
        fraction: float | None = None,
    ) -> None:
        """Report where the job is, then raise `Cancelled` if cancellation was asked.

        `stage` is a machine name, `label` text for people, `step` and `total` count inside the
        stage (0 when it has no steps) and `fraction` is the completion of your task from 0 to 1.
        Without `fraction`, `step / total` is used. It never goes down.
        """
        if fraction is None:
            fraction = step / total if total else 0.0
        low, high = self._span
        self._fraction = max(self._fraction, low + min(max(fraction, 0.0), 1.0) * (high - low))
        self._progress = Progress(
            stage=self._forced_stage or stage,
            label=label,
            step=step,
            total=total,
            fraction=self._fraction,
        )
        self._publish(self._progress)
        self.check()

    def check(self) -> None:
        """Raise `Cancelled` when the control plane asked to stop. Call it between heavy steps."""
        if self._cancel.is_set():
            raise Cancelled

    def input_file(self, path: str, name: str) -> Path:
        """The file a parameter names, for a task that reads what another job wrote.

        `path` is relative to the data directory, as artefacts are (`name` is the parameter, for
        the error message). Anything that leaves the data directory is refused, a symbolic link
        included: a request must not be able to make a worker read an arbitrary file.
        """
        root = self.data_dir.resolve()
        file = (root / path).resolve()
        if Path(path).is_absolute() or root not in file.parents:
            raise InvalidParams(f"`{name}` must be a path inside the data directory, got `{path}`")
        if not file.is_file():
            raise InvalidParams(f"`{name}`: no file `{path}` in the data directory")
        return file

    def artefact(self, role: str, path: str | Path, media_type: str | None = None) -> Artefact:
        """Describe a file you wrote. It must be inside the data directory."""
        file = Path(path).resolve()  # resolves symbolic links too, which could point outside
        try:
            relative = file.relative_to(self.data_dir.resolve())
        except ValueError:
            raise ValueError(f"{path} is outside the data directory {self.data_dir}") from None
        media_type = media_type or mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        return Artefact(
            role=role,
            path=relative.as_posix(),
            media_type=media_type,
            bytes=file.stat().st_size,
        )

    def result(
        self, artefacts: list[Artefact] | None = None, metadata: dict[str, Any] | None = None
    ) -> Result:
        """What to return from a task."""
        return Result(artefacts=list(artefacts or []), metadata=dict(metadata or {}))

    # Used by the SDK, not by handlers.

    def _enter_phase(self, low: float, high: float, stage: str | None = None) -> None:
        self._span = (low, high)
        self._forced_stage = stage
