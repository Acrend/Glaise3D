# GENERATED FILE. Do not edit.
# Source: protocol/worker-v1.openapi.json, itself generated from crates/glaise-protocol.
# Regenerate with `task protocol:generate`; `task lint:python` fails when this file is stale.
# Generator: datamodel-code-generator, producing standard-library dataclasses only.

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, TypeAlias


@dataclass
class Accepted:
    job_id: str


@dataclass
class Ack:
    pass


@dataclass
class Artefact:
    bytes: int
    media_type: str
    path: str
    role: str


CommercialUse: TypeAlias = Literal['allowed', 'conditional', 'forbidden']


@dataclass
class ConfigRequest:
    hugging_face_token: str | None = None
    ram_budget_mb: int | None = None
    vram_budget_mb: int | None = None


@dataclass
class CriterionMark:
    finding: str
    key: str
    weight: int
    mark: int | None = None


@dataclass
class DeleteFilesRequest:
    model: str | None = None


ErrorCode: TypeAlias = Literal[
    'invalid_params',
    'not_found',
    'conflict',
    'busy',
    'out_of_memory',
    'model_missing',
    'worker_unavailable',
    'interrupted',
    'unauthorized',
    'forbidden',
    'too_many_attempts',
    'internal',
]


@dataclass
class ErrorInfo:
    code: ErrorCode
    message: str


@dataclass
class FetchRequest:
    job_id: str
    model: str | None = None


FilesState: TypeAlias = Literal['missing', 'partial', 'complete']


@dataclass
class GpuReport:
    name: str
    vram_free_mb: int
    vram_total_mb: int


Lane: TypeAlias = Literal['gpu', 'cpu']


@dataclass
class Licence:
    commercial_use: CommercialUse
    name: str
    url: str | None = None


@dataclass
class LoadRequest:
    job_id: str
    model: str | None = None


@dataclass
class Measure:
    duration_ms: int
    ram_peak_mb: int
    vram_peak_mb: int


@dataclass
class MemoryNeed:
    ram_mb: int
    vram_mb: int


@dataclass
class MemoryReport:
    ram_used_mb: int
    vram_used_mb: int
    gpu: GpuReport | None = None


@dataclass
class ModelFiles:
    disk_mb: int
    model: str
    state: FilesState


@dataclass
class ParamNeed:
    at_least: float
    memory: MemoryNeed
    param: str
    reduced_memory: MemoryNeed | None = None


Placement: TypeAlias = Literal['gpu', 'ram', 'none']


@dataclass
class Progress:
    fraction: float
    label: str
    stage: str
    step: int
    total: int


@dataclass
class ProtocolVersion:
    major: int
    minor: int


@dataclass
class RunRequest:
    job_id: str
    output_dir: str
    params: dict[str, Any]
    task: str
    model: str | None = None


Severity: TypeAlias = Literal['blocking', 'major', 'minor']


@dataclass
class TaskDescriptor:
    lane: Lane
    name: str
    params_schema: dict[str, Any]
    title: str
    model: str | None = None
    models: list[str] | None = None
    starts_creation: bool | None = None


@dataclass
class TaskResult:
    artefacts: list[Artefact]
    metadata: dict[str, Any]
    measure: Measure | None = None


TimestampMs: TypeAlias = int


WorkerJobKind: TypeAlias = Literal['run', 'load', 'fetch']


WorkerJobState: TypeAlias = Literal['running', 'succeeded', 'failed', 'cancelled']


@dataclass
class Defect:
    description: str
    severity: Severity


@dataclass
class ModelDescriptor:
    id: str
    licence: Licence
    memory: MemoryNeed
    parked_ram_mb: int
    title: str
    access_url: str | None = None
    download_mb: int | None = None
    needs: list[ParamNeed] | None = None
    reduced_memory: MemoryNeed | None = None
    role: str | None = None
    summary: str | None = None
    variant: str | None = None
    variant_of: str | None = None


@dataclass
class ModelStatus:
    placement: Placement
    id: str | None = None


@dataclass
class Review:
    criteria: list[CriterionMark]
    defects: list[Defect]
    description: str
    language: str
    score: int
    summary: str


@dataclass
class WorkerJob:
    id: str
    kind: WorkerJobKind
    progress: Progress
    started_at: TimestampMs
    state: WorkerJobState
    ended_at: TimestampMs | None = None
    error: ErrorInfo | None = None
    model: str | None = None
    result: TaskResult | None = None


@dataclass
class WorkerManifest:
    models: list[ModelDescriptor]
    name: str
    protocol: ProtocolVersion
    simulated: bool
    tasks: list[TaskDescriptor]


@dataclass
class WorkerStatus:
    busy: bool
    model: ModelStatus
    name: str
    files: list[ModelFiles] | None = None
    files_disk_mb: int | None = None
    job: WorkerJob | None = None
    memory: MemoryReport | None = None
