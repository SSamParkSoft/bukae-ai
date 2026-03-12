"""Runtime-only guards shared inside the interview worker process."""

from __future__ import annotations

from threading import Lock

_LOCK = Lock()
_TERMINAL_JOBS: dict[str, str] = {}


def mark_job_terminal(job_id: str, status: str) -> None:
    with _LOCK:
        _TERMINAL_JOBS[job_id] = status


def get_job_terminal_status(job_id: str) -> str | None:
    with _LOCK:
        return _TERMINAL_JOBS.get(job_id)


def is_job_terminal(job_id: str) -> bool:
    return get_job_terminal_status(job_id) is not None


def clear_runtime_registry() -> None:
    with _LOCK:
        _TERMINAL_JOBS.clear()
