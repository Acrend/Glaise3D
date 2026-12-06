"""What a worker author subclasses: the `Worker` base class and the `@task` decorator."""

from __future__ import annotations

import inspect
import typing
from collections.abc import Callable, Sequence
from dataclasses import dataclass, fields
from typing import Any, ClassVar, Literal

from .job import Job
from .model import Model
from .params import json_schema


@dataclass(frozen=True)
class TaskSpec:
    """A handler with what `@task` declared about it."""

    name: str
    title: str
    model: str | None
    lane: Literal["gpu", "cpu"]
    params_class: type
    func: Callable[..., Any]
    starts_creation: bool = False
    models: tuple[str, ...] = ()

    @property
    def model_ids(self) -> tuple[str, ...]:
        return self.models or ((self.model,) if self.model is not None else ())

    @property
    def has_model_input(self) -> bool:
        return any(field.name == "model" for field in fields(self.params_class))

    def schema(self) -> dict[str, Any]:
        schema = json_schema(self.params_class)
        if len(self.model_ids) > 1:
            if self.has_model_input:
                raise ValueError(
                    f"task {self.name} reserves the `model` parameter for model choice"
                )
            schema["properties"]["model"] = {
                "type": "string",
                "enum": list(self.model_ids),
                "default": self.model,
                "description": "Model to run this task with.",
            }
        return schema


def task(
    name: str,
    title: str,
    model: str | None = None,
    models: Sequence[str] = (),
    lane: Literal["gpu", "cpu"] = "gpu",
    starts_creation: bool = False,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Declare a task named `<family>.<verb>` and the models it can run with.

    `model` is the default model id. When alternatives are given in `models`, the default
    must be one of them and defaults to the first.

    The method receives `(self, params, job)`, where `params` is an instance of the dataclass its
    second parameter is annotated with. `starts_creation` is for a task whose result is a new
    entry of the library even though it is given a file of another job: a picture redrawn from
    a picture, a piece of a character.
    """

    choices = tuple(models)
    if choices:
        if model is None:
            model = choices[0]
        elif model not in choices:
            raise ValueError(f"task {name}: default model {model!r} must be listed in models")

    def declare(func: Callable[..., Any]) -> Callable[..., Any]:
        func._glaise_task = (name, title, model, lane, starts_creation, choices)  # type: ignore[attr-defined]
        return func

    return declare


class Worker:
    """Base class of a worker. Set `name` and `models`, write tasks, override the memory hooks."""

    name: ClassVar[str] = ""
    simulated: ClassVar[bool] = False  # True for a worker that fakes its results
    models: ClassVar[list[Model]] = []

    # Set by the SDK when the control plane sends `config`; None until then.
    vram_budget_mb: int | None = None
    ram_budget_mb: int | None = None

    def load(self, model: Model, job: Job) -> None:
        """Bring `model` to the GPU, from RAM (after `park`) or from disk. Default: nothing."""

    def park(self) -> None:
        """Move the model from the GPU to RAM. Default: nothing."""

    def unload(self) -> None:
        """Drop the model from memory. It may be called when nothing is loaded. Default: nothing."""

    def model_gone(self) -> bool:
        """True when the model the SDK placed on the GPU is no longer there. Default: False.

        Override it when the model lives in something that can stop on its own, such as a child
        process that a cancellation kills or that the system ends: the SDK then reports no model
        and calls `load` again before the next job that needs it.
        """
        return False

    def on_config(self) -> None:
        """Called after the budgets changed: adjust what you can (batch sizes, offloading)."""

    def vram_used_mb(self) -> int | None:
        """VRAM used by this process in MiB, or None when you cannot tell (reported as 0).

        It is read after each job for the peak, so return the peak if you can, for example from
        `torch.cuda.max_memory_allocated()`; it is also read for the status report.
        """
        return None

    def reset_vram_peak(self) -> None:
        """Called when a job starts: make `vram_peak_mb()` count from now on. Default: nothing."""

    def vram_peak_mb(self) -> int | None:
        """Highest VRAM used by this process since `reset_vram_peak()`, reported as the job's peak.

        Default: `vram_used_mb()`, which is only the value at the end of the job.
        """
        return self.vram_used_mb()

    def tasks(self) -> list[TaskSpec]:
        return _collect_tasks(self)


def _collect_tasks(worker: Worker) -> list[TaskSpec]:
    specs: list[TaskSpec] = []
    seen: set[str] = set()
    for cls in type(worker).__mro__:  # the most derived definition of a name wins
        for attribute, func in vars(cls).items():
            declared = getattr(func, "_glaise_task", None)
            if declared is None or attribute in seen:
                continue
            seen.add(attribute)
            name, title, model, lane, starts_creation, models = declared
            params_class = _params_class(func, name)
            specs.append(
                TaskSpec(name, title, model, lane, params_class, func, starts_creation, models)
            )
    return specs


def _params_class(func: Callable[..., Any], task_name: str) -> type:
    parameters = list(inspect.signature(func).parameters.values())
    if len(parameters) != 3:
        raise TypeError(
            f"task {task_name}: expected (self, params, job), got {len(parameters)} parameters"
        )
    hint = typing.get_type_hints(func).get(parameters[1].name)
    if not isinstance(hint, type):
        raise TypeError(
            f"task {task_name}: annotate `{parameters[1].name}` with its parameters dataclass"
        )
    return hint
