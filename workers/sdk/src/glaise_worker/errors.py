"""Exceptions of the SDK, and the rule that turns any exception into a protocol error."""

from __future__ import annotations

from .protocol import ErrorInfo


class Cancelled(Exception):
    """Raised by `Job.check()` and `Job.progress()` once the control plane asked to cancel."""


class InvalidParams(Exception):
    """The request does not fit what the task accepts. A handler may raise it too."""


def error_info(exc: BaseException) -> ErrorInfo:
    """Map an exception raised by a handler to the error the control plane will see.

    `Cancelled` is not an error and must be handled by the caller before this is reached.
    """
    if isinstance(exc, InvalidParams):
        return ErrorInfo(code="invalid_params", message=str(exc))
    if isinstance(exc, MemoryError) or _is_cuda_out_of_memory(exc):
        return ErrorInfo(code="out_of_memory", message=str(exc) or "out of memory")
    return ErrorInfo(code="internal", message=str(exc) or type(exc).__name__)


def _is_cuda_out_of_memory(exc: BaseException) -> bool:
    # PyTorch's `OutOfMemoryError` is recognised by name: importing torch here would make the SDK
    # depend on it, and would load CUDA in processes that only wanted to answer a manifest.
    return any(cls.__name__ == "OutOfMemoryError" for cls in type(exc).__mro__)
