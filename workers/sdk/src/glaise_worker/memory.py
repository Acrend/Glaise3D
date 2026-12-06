"""Measuring the process, and giving memory back to the system."""

from __future__ import annotations

import ctypes
import gc
import logging
import sys

log = logging.getLogger(__name__)

_STATUS_FILE = "/proc/self/status"


def _status_mb(field: str) -> int:
    """Read one `Vm...` line of /proc/self/status, in mebibytes; 0 where /proc does not exist."""
    try:
        with open(_STATUS_FILE, encoding="ascii") as status:
            for line in status:
                if line.startswith(field + ":"):
                    return int(line.split()[1]) // 1024  # the file counts in kibibytes
    except (OSError, ValueError, IndexError):
        pass
    return 0


def ram_used_mb() -> int:
    """Resident memory of this process now."""
    return _status_mb("VmRSS")


def ram_peak_mb() -> int:
    """Highest resident memory of this process since `reset_ram_peak()` (or since it started)."""
    return _status_mb("VmHWM")


def reset_ram_peak() -> None:
    """Make `ram_peak_mb()` count from now on, so that a job reports its own peak, not the worker's.

    Writing 5 to `clear_refs` resets the high-water mark (Linux 4.0 and later). It is allowed for
    a process on itself; where it is not, the peak simply stays a lifetime peak.
    """
    try:
        with open("/proc/self/clear_refs", "w", encoding="ascii") as clear_refs:
            clear_refs.write("5")
    except OSError:
        pass


def release_memory() -> None:
    """Return freed memory to the operating system.

    After a model is dropped, Python's garbage collector frees the objects but glibc's allocator
    keeps the pages it got from the system: the prototype measured tens of GB of RAM still held
    after unloading models, until `malloc_trim` was called. Neither call hurts when there is
    nothing to give back.
    """
    gc.collect()
    if not sys.platform.startswith("linux"):
        return
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):  # not glibc (musl has no malloc_trim)
        log.debug("malloc_trim is not available here")
