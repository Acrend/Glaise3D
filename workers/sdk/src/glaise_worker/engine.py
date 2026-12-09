"""The job life cycle: one job at a time, model placement, cancellation, errors, measurement.

`Engine` implements the operations of the protocol as plain methods that take and return
the generated protocol shapes. It knows nothing about HTTP: `server.py` maps these methods to
paths and `ApiError` to status codes.
"""

from __future__ import annotations

import logging
import threading
import time
import traceback
from dataclasses import replace
from pathlib import Path
from typing import Any

from . import archives, gpu, memory, params, weights
from .errors import Cancelled, InvalidParams, error_info
from .job import Job, Result
from .model import Model
from .protocol import (
    Accepted,
    Ack,
    ErrorCode,
    ErrorInfo,
    Licence,
    Measure,
    MemoryNeed,
    MemoryReport,
    ModelDescriptor,
    ModelFiles,
    ModelStatus,
    ParamNeed,
    Placement,
    Progress,
    ProtocolVersion,
    TaskDescriptor,
    TaskResult,
    WorkerJob,
    WorkerJobKind,
    WorkerManifest,
    WorkerStatus,
)
from .worker import TaskSpec, Worker

log = logging.getLogger(__name__)

PROTOCOL_VERSION = ProtocolVersion(major=1, minor=4)
# When a run has to load its model first, loading takes this share of the progress bar.
LOADING_SHARE = 0.2
LOADING_LABEL = "Loading the model"


class ApiError(Exception):
    """An error answer: an HTTP status and the `ErrorInfo` body."""

    def __init__(self, status: int, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.info = ErrorInfo(code=code, message=message)


def _reduced(vram_mb: int | None, ram_mb: int | None) -> MemoryNeed | None:
    """A reduced need, declared only when both of its figures are."""
    if vram_mb is None or ram_mb is None:
        return None
    return MemoryNeed(vram_mb=vram_mb, ram_mb=ram_mb)


def _now_ms() -> int:
    return int(time.time() * 1000)


def _by_name(specs: list[TaskSpec]) -> dict[str, TaskSpec]:
    """The tasks by name. Two tasks of one name are refused: one would replace the other unseen."""
    tasks: dict[str, TaskSpec] = {}
    for spec in specs:
        if spec.name in tasks:
            raise ValueError(
                f"two tasks are named {spec.name!r} (the methods "
                f"`{tasks[spec.name].func.__name__}` and `{spec.func.__name__}`): "
                "the name of a task must be unique in a worker"
            )
        tasks[spec.name] = spec
    return tasks


class Engine:
    def __init__(self, worker: Worker, data_dir: Path) -> None:
        self.worker = worker
        self.data_dir = data_dir.resolve()
        self._tasks = _by_name(worker.tasks())
        self._models = {model.id: model for model in worker.models}
        self._manifest = self._build_manifest()  # also checks the declarations: fail at start-up

        self._lock = threading.Lock()  # guards everything below
        self._placement: Placement = "none"
        self._resident: Model | None = None  # the model that `_placement` talks about
        self._job: WorkerJob | None = None
        self._operation_running = False  # a memory or cache operation is in progress
        self._thread: threading.Thread | None = None
        self._cancel = threading.Event()

    # ─── Declarations ───────────────────────────────────────────────────────────────────────────

    def _build_manifest(self) -> WorkerManifest:
        if not self.worker.name:
            raise ValueError("a worker needs a `name` (for example name = 'image')")
        if not self._tasks:
            raise ValueError("a worker needs at least one @task")
        for spec in self._tasks.values():
            for model_id in spec.model_ids:
                if model_id not in self._models:
                    raise ValueError(f"task {spec.name} needs the unknown model {model_id!r}")
        for model in self._models.values():
            if model.repos and model.archives:
                raise ValueError(f"model {model.id!r} has repositories and archives: one or other")
        return WorkerManifest(
            protocol=PROTOCOL_VERSION,
            name=self.worker.name,
            simulated=self.worker.simulated,
            tasks=[
                TaskDescriptor(
                    name=s.name,
                    title=s.title,
                    lane=s.lane,
                    model=s.model,
                    models=list(s.models),
                    params_schema=s.schema(),
                    starts_creation=s.starts_creation,
                )
                for s in self._tasks.values()
            ],
            models=[
                ModelDescriptor(
                    id=m.id,
                    title=m.title,
                    licence=Licence(
                        name=m.licence.name,
                        url=m.licence.url,
                        commercial_use=m.licence.commercial_use,
                    ),
                    memory=MemoryNeed(vram_mb=m.vram_mb, ram_mb=m.ram_mb),
                    parked_ram_mb=m.parked_ram_mb,
                    reduced_memory=_reduced(m.reduced_vram_mb, m.reduced_ram_mb),
                    needs=[
                        ParamNeed(
                            param=n.param,
                            at_least=n.at_least,
                            memory=MemoryNeed(vram_mb=n.vram_mb, ram_mb=n.ram_mb),
                            reduced_memory=_reduced(n.reduced_vram_mb, n.reduced_ram_mb),
                        )
                        for n in m.needs
                    ],
                    download_mb=m.download_mb,
                    role=m.role,
                    variant_of=m.variant_of,
                    variant=m.variant,
                    summary=m.summary,
                    access_url=next((r.access_url for r in m.repos if r.access_url), None),
                )
                for m in self.worker.models
            ],
        )

    # ─── Reading ────────────────────────────────────────────────────────────────────────────────

    def manifest(self) -> WorkerManifest:
        return self._manifest

    def status(self) -> WorkerStatus:
        # The hook runs outside the lock: it may be slow, and must not block a job from ending.
        report = MemoryReport(
            vram_used_mb=self._vram_used_mb(), ram_used_mb=memory.ram_used_mb(), gpu=gpu.report()
        )
        managed = [model for model in self._models.values() if _managed(model)]
        files = [_model_files(model) for model in managed]
        files_disk_mb = (
            weights.disk_mb([repo for model in managed for repo in model.repos])
            + archives.disk_mb([archive for model in managed for archive in model.archives])
            if managed
            else None
        )
        gone = self._model_gone()
        with self._lock:
            resident = self._resident
            placement = "none" if gone and self._placement == "gpu" else self._placement
            job = replace(self._job, progress=replace(self._job.progress)) if self._job else None
            return WorkerStatus(
                name=self.worker.name,
                busy=self._is_busy(),
                model=ModelStatus(
                    placement=placement,
                    id=resident.id if resident and placement != "none" else None,
                ),
                job=job,
                memory=report,
                files=files,
                files_disk_mb=files_disk_mb,
            )

    def _is_busy(self) -> bool:
        return self._operation_running or (self._job is not None and self._job.state == "running")

    def _vram_used_mb(self) -> int:
        try:
            return max(0, int(self.worker.vram_used_mb() or 0))
        except Exception:
            log.exception("vram_used_mb() failed; reporting 0")
            return 0

    def _model_gone(self) -> bool:
        try:
            return bool(self.worker.model_gone())
        except Exception:
            log.exception("model_gone() failed; trusting the placement")
            return False

    def _vram_peak_mb(self) -> int:
        try:
            return max(0, int(self.worker.vram_peak_mb() or 0))
        except Exception:
            log.exception("vram_peak_mb() failed; reporting 0")
            return 0

    def _reset_vram_peak(self) -> None:
        try:
            self.worker.reset_vram_peak()
        except Exception:
            log.exception("reset_vram_peak() failed; the peak will be a lifetime peak")

    # ─── Starting jobs ──────────────────────────────────────────────────────────────────────────

    def run(self, request: Any) -> Accepted:
        body = _object(request)
        job_id = _text(body, "job_id")
        task_name = _text(body, "task")
        output_dir = _safe_relative(_text(body, "output_dir"), "output_dir")
        spec = self._tasks.get(task_name)
        if spec is None:
            raise _invalid_params(f"unknown task `{task_name}`")
        output_path = (self.data_dir / output_dir).resolve()
        if self.data_dir not in output_path.parents:  # a symbolic link inside the data directory
            raise _invalid_params("`output_dir` leads outside the data directory")
        raw_params = body.get("params", {})
        model_id = body.get("model")
        if isinstance(raw_params, dict) and "model" in raw_params and not spec.has_model_input:
            raw_params = raw_params.copy()
            choice = raw_params.pop("model")
            if not isinstance(choice, str):
                known = ", ".join(spec.model_ids) or "none"
                raise _invalid_params(f"`model` must be text; models on offer: {known}")
            if model_id is not None and model_id != choice:
                raise _invalid_params("`model` and `params.model` must agree")
            model_id = choice
        if model_id is not None and model_id not in spec.model_ids:
            known = ", ".join(spec.model_ids) or "none"
            raise _invalid_params(f"unknown model {model_id!r}; models on offer: {known}")
        model_id = spec.model if model_id is None else model_id
        try:
            values = params.parse(spec.params_class, raw_params)
        except InvalidParams as error:
            raise _invalid_params(str(error)) from error

        job = self._begin(job_id, "run", loading=self._must_load(model_id), model=model_id)
        self._start_thread(self._run_task, job, spec, values, output_path)
        return Accepted(job_id=job_id)

    def load(self, request: Any) -> Accepted:
        body = _object(request)
        job_id = _text(body, "job_id")
        model = self._requested_model(body)
        job = self._begin(job_id, "load", loading=self._must_load(model.id), model=model.id)
        self._start_thread(self._run_load, job, model)
        return Accepted(job_id=job_id)

    def fetch(self, request: Any) -> Accepted:
        body = _object(request)
        job_id = _text(body, "job_id")
        model = self._managed_model(body)
        record = self._begin(job_id, "fetch", loading=False, model=model.id)
        self._start_thread(self._run_fetch, record, model)
        return Accepted(job_id=job_id)

    def _managed_model(self, body: dict[str, Any]) -> Model:
        model = self._requested_model(body)
        if not _managed(model):
            raise _invalid_params(f"this worker does not manage files for {model.id!r}")
        return model

    def _requested_model(self, body: dict[str, Any]) -> Model:
        wanted = body.get("model")
        if wanted is not None and not isinstance(wanted, str):
            raise _invalid_params("`model` must be text")
        if wanted is None and self.worker.models:
            wanted = self.worker.models[0].id  # the default model
        model = self._models.get(wanted) if wanted else None
        if model is None:
            known = ", ".join(self._models) or "none"
            raise _invalid_params(f"unknown model {wanted!r}; this worker offers: {known}")
        return model

    def _must_load(self, model_id: str | None) -> bool:
        with self._lock:
            on_gpu = self._placement == "gpu" and self._resident and self._resident.id == model_id
        return model_id is not None and not (on_gpu and not self._model_gone())

    def _begin(
        self, job_id: str, kind: WorkerJobKind, loading: bool, model: str | None = None
    ) -> WorkerJob:
        # The first report is already the right stage, so that a poll right after `run` sees it.
        first = (
            Progress(stage="loading", label=LOADING_LABEL, step=0, total=0, fraction=0.0)
            if loading
            else Progress(stage="starting", label="Starting", step=0, total=0, fraction=0.0)
        )
        with self._lock:
            self._refuse_if_busy()
            self._cancel.clear()
            self._job = WorkerJob(
                id=job_id,
                kind=kind,
                model=model,
                state="running",
                progress=first,
                started_at=_now_ms(),
            )
            return self._job

    def _start_thread(self, target: Any, *args: Any) -> None:
        self._thread = threading.Thread(target=target, args=args, name="glaise-job", daemon=True)
        self._thread.start()

    def _refuse_if_busy(self) -> None:
        if self._is_busy():
            raise ApiError(409, "conflict", "the worker is busy with another job")

    # ─── Other operations ───────────────────────────────────────────────────────────────────────

    def cancel(self) -> Ack:
        """Always acknowledged: the job may well have finished since the control plane decided."""
        self._cancel.set()
        return Ack()

    def park(self) -> Ack:
        def park() -> None:
            if self._placement != "gpu":
                return
            try:
                self.worker.park()
            except Exception:
                self._lose_model()  # we no longer know where the model is
                raise
            self._set_placement(self._resident, "ram")

        return self._exclusive_operation(park)

    def unload(self) -> Ack:
        def unload() -> None:
            if self._placement == "none":
                return
            self.worker.unload()
            self._set_placement(None, "none")
            memory.release_memory()

        return self._exclusive_operation(unload)

    def delete_files(self, request: Any) -> Ack:
        model = self._managed_model(_object(request))

        def delete() -> None:
            if model.archives:
                # An archive belongs to its model alone: nothing to share, nothing to keep.
                if self._resident == model and self._placement != "none":
                    raise ApiError(409, "conflict", "unload the model before deleting its files")
                archives.delete(model.archives)
                return
            # A version that reads exactly the files of another (FLUX.2 klein 4B NF4 quantizes
            # the weights of FLUX.2 klein 4B while it loads) cannot keep them apart: both lose them.
            twins = [o for o in self.worker.models if o is not model and o.repos == model.repos]
            if self._resident == model and self._placement != "none":
                raise ApiError(409, "conflict", "unload the model before deleting its files")
            for twin in twins:
                if self._resident == twin and self._placement != "none":
                    raise ApiError(
                        409, "conflict", f"unload {twin.title} first: it reads these files"
                    )
            # Models of one worker often read the same repository: a lighter version keeps the
            # encoder of its full model. A file stays while another installed model wants it; a
            # model whose own files were deleted no longer holds the ones it shared.
            sharers = [
                other
                for other in self.worker.models
                if other is not model
                and all(other is not twin for twin in twins)
                and {r.id for r in other.repos} & {r.id for r in model.repos}
                and weights.model_files(other.id, other.repos).state == "complete"
            ]
            others = [repo for other in sharers for repo in other.repos]
            own = [repo for repo in model.repos if not weights.covered(repo, others)]
            if not own and model.repos:
                names = ", ".join(other.title for other in sharers)
                raise ApiError(
                    409,
                    "conflict",
                    f"{model.title} has no files of its own: they are those of {names}",
                )
            for repo in own:
                weights.delete_own_files(repo, others)

        return self._exclusive_operation(delete)

    def _exclusive_operation(self, operation: Any) -> Ack:
        # The worker's hooks may take seconds: mark the worker busy instead of holding the lock.
        with self._lock:
            self._refuse_if_busy()
            self._operation_running = True
        try:
            operation()
        except ApiError:
            raise
        except Exception as error:
            log.exception("worker operation failed")
            raise ApiError(500, "internal", str(error) or type(error).__name__) from error
        finally:
            with self._lock:
                self._operation_running = False
        return Ack()

    def config(self, request: Any) -> Ack:
        body = _object(request) if request else {}
        for key in ("vram_budget_mb", "ram_budget_mb"):
            value = body.get(key)
            if value is None:
                continue  # an absent budget keeps its value
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise _invalid_params(f"`{key}` must be a whole number of mebibytes")
            setattr(self.worker, key, value)
        # Unlike a budget, an absent token is a message: the user removed it.
        token = body.get("hugging_face_token")
        if token is not None and not isinstance(token, str):
            raise _invalid_params("`hugging_face_token` must be a string")
        weights.set_token(token)
        try:
            self.worker.on_config()
        except Exception as error:
            log.exception("on_config failed")
            raise ApiError(500, "internal", str(error) or type(error).__name__) from error
        return Ack()

    def shutdown(self, timeout: float = 30.0) -> None:
        """Ask the running job to stop and wait for it, so that the process leaves cleanly."""
        self._cancel.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    # ─── The job thread ─────────────────────────────────────────────────────────────────────────

    def _new_job(self, record: WorkerJob, output_dir: Path) -> Job:
        model = self._models[record.model] if record.model is not None else None
        return Job(
            record.id, self.data_dir, output_dir, self._cancel, self._publisher(record), model
        )

    def _publisher(self, record: WorkerJob) -> Any:
        def publish(progress: Progress) -> None:
            with self._lock:
                record.progress = progress

        return publish

    def _run_task(self, record: WorkerJob, spec: TaskSpec, values: Any, output_dir: Path) -> None:
        job = self._new_job(record, output_dir)
        started = time.monotonic()
        memory.reset_ram_peak()
        self._reset_vram_peak()
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
            needs_loading = self._bring_to_gpu(record.model, job, share=LOADING_SHARE)
            job._enter_phase(LOADING_SHARE if needs_loading else 0.0, 1.0)
            result = spec.func(self.worker, values, job)
            if not isinstance(result, Result):
                raise TypeError(f"task {spec.name} must return job.result(...), got {result!r}")
            self._finish(record, started, result=result)
        except BaseException as error:  # a job that dies silently would stay `running` for ever
            self._finish(record, started, error=error)

    def _run_load(self, record: WorkerJob, model: Model) -> None:
        job = self._new_job(record, self.data_dir / "loads" / record.id)
        started = time.monotonic()
        memory.reset_ram_peak()
        self._reset_vram_peak()
        try:
            self._bring_to_gpu(model.id, job, share=1.0)
            self._finish(record, started, result=Result())
        except BaseException as error:  # a job that dies silently would stay `running` for ever
            self._finish(record, started, error=error)

    def _run_fetch(self, record: WorkerJob, model: Model) -> None:
        job = self._new_job(record, self.data_dir)
        state, info = "succeeded", None
        try:
            job.check()
            if model.archives:
                archives.ensure(job, model.archives)
            else:
                weights.ensure(job, model.repos)
            job.check()
        except BaseException as error:
            state, info = self._classify(error)
        with self._lock:
            record.ended_at = _now_ms()
            record.state = state  # type: ignore[assignment]
            record.error = info
            if state == "succeeded":
                record.progress = replace(record.progress, fraction=1.0)

    def _bring_to_gpu(self, model_id: str | None, job: Job, share: float) -> bool:
        """Load the model if it is not on the GPU. Returns whether a loading phase took place."""
        if model_id is None:
            return False
        model = self._models[model_id]
        with self._lock:
            resident, placement = self._resident, self._placement
        if resident == model and placement == "gpu":
            if not self._model_gone():
                return False
            self._lose_model()  # it stopped on its own: clear what is left, then load it again
            resident = None
        if resident is not None and resident != model and placement != "none":
            self._lose_model()  # another model occupies the worker: it leaves first
            # The peak of the job is what its own model needs, not what the one before held.
            self._reset_vram_peak()
        job._enter_phase(0.0, share, stage="loading")
        job.progress("loading", LOADING_LABEL)
        try:
            self.worker.load(model, job)
        except BaseException:
            self._lose_model()  # a half-loaded model is of no use, and holds memory
            raise
        self._set_placement(model, "gpu")
        return True

    def _lose_model(self) -> None:
        """Drop the model, whatever state it is in: used after a failure, and by `unload`."""
        try:
            self.worker.unload()
        except Exception:
            log.exception("unload() failed while dropping the model")
        self._set_placement(None, "none")
        memory.release_memory()

    def _set_placement(self, model: Model | None, placement: Placement) -> None:
        with self._lock:
            self._resident, self._placement = model, placement

    def _finish(
        self,
        record: WorkerJob,
        started: float,
        result: Result | None = None,
        error: BaseException | None = None,
    ) -> None:
        """Close the job. Measures first, gives memory back, then publishes the outcome."""
        duration_ms = int((time.monotonic() - started) * 1000)
        measure = Measure(
            duration_ms=duration_ms,
            vram_peak_mb=self._vram_peak_mb(),
            ram_peak_mb=memory.ram_peak_mb(),
        )
        state, info = "succeeded", None
        if error is not None:
            state, info = self._classify(error)
            # The traceback is logged and has no reader left, but its frames still hold what the
            # job was working on: on a GPU worker, the tensors of the step that failed. Emptied
            # here, they can be freed by what follows. Left as they were, they lived until the
            # caller dropped the error, after the memory was given back: a 3D job that ran out of
            # memory kept 12 GB of the card, with no model loaded, until the next job ended.
            _forget_frames(error)
            if info is not None and info.code == "out_of_memory" and self._placement != "none":
                self._lose_model()  # an out-of-memory leaves the GPU in an unknown state
        memory.release_memory()
        with self._lock:
            record.ended_at = _now_ms()
            record.state = state  # type: ignore[assignment]
            record.error = info
            if state == "succeeded" and result is not None:
                record.progress = replace(record.progress, fraction=1.0)
                record.result = TaskResult(
                    artefacts=result.artefacts, metadata=result.metadata, measure=measure
                )

    @staticmethod
    def _classify(error: BaseException) -> tuple[str, ErrorInfo | None]:
        if isinstance(error, Cancelled):
            return "cancelled", None
        info = error_info(error)
        # The traceback is for the log. The client gets the code and the message only.
        log.error("job failed: %s", info.message, exc_info=error)
        return "failed", info


def _forget_frames(error: BaseException) -> None:
    """Empty the frames that an error, and the errors it came from, keep with their variables.

    A frame still running is left as it is: that is the frame of the engine that caught the error.
    """
    seen: set[int] = set()
    pending: list[BaseException | None] = [error]
    while pending:
        current = pending.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        traceback.clear_frames(current.__traceback__)
        pending += [current.__cause__, current.__context__]


# ─── Model files ───────────────────────────────────────────────────────────────────────────────


def _managed(model: Model) -> bool:
    """Whether the SDK downloads, reports and deletes the model's files."""
    return bool(model.repos or model.archives)


def _model_files(model: Model) -> ModelFiles:
    if model.archives:
        return archives.model_files(model.id, model.archives)
    return weights.model_files(model.id, model.repos)


# ─── Reading requests ──────────────────────────────────────────────────────────────────────────


def _invalid_params(message: str) -> ApiError:
    return ApiError(400, "invalid_params", message)


def _object(request: Any) -> dict[str, Any]:
    if not isinstance(request, dict):
        raise _invalid_params("the request body must be a JSON object")
    return request


def _text(body: dict[str, Any], key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value:
        raise _invalid_params(f"`{key}` is required and must be non-empty text")
    return value


def _safe_relative(path: str, name: str) -> Path:
    """A path below the data directory: not absolute, no `..`, no `.`, no empty part."""
    parts = path.split("/")
    if "\\" in path or any(part in ("", ".", "..") for part in parts):
        raise _invalid_params(f"`{name}` must be a relative path without `..`, got `{path}`")
    return Path(*parts)
