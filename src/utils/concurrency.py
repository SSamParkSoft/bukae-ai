from __future__ import annotations

import asyncio
import logging
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from typing import Iterator


_ASYNC_LIMITERS: dict[tuple[str, int], tuple[int, asyncio.Semaphore]] = {}
_THREAD_LIMITERS: dict[str, tuple[int, threading.Semaphore]] = {}
_THREAD_LIMITERS_LOCK = threading.Lock()


def positive_limit_or_none(value: object) -> int | None:
    try:
        numeric = int(value)
    except (TypeError, ValueError):
        return None
    return numeric if numeric > 0 else None


def _wait_ms(started_at: float) -> int:
    return int((time.perf_counter() - started_at) * 1000)


def _log_wait(
    *,
    logger: logging.Logger | logging.LoggerAdapter | None,
    name: str,
    limit: int,
    wait_ms: int,
) -> None:
    if logger is None or wait_ms < 50:
        return
    logger.info(
        "concurrency limiter wait: name=%s limit=%s wait_ms=%s",
        name,
        limit,
        wait_ms,
        extra={"limiter_name": name, "limiter_limit": limit, "limiter_wait_ms": wait_ms},
    )


def _async_limiter(name: str, limit: int) -> asyncio.Semaphore:
    loop_key = id(asyncio.get_running_loop())
    key = (name, loop_key)
    current = _ASYNC_LIMITERS.get(key)
    if current is None or current[0] != limit:
        current = (limit, asyncio.Semaphore(limit))
        _ASYNC_LIMITERS[key] = current
    return current[1]


def _thread_limiter(name: str, limit: int) -> threading.Semaphore:
    with _THREAD_LIMITERS_LOCK:
        current = _THREAD_LIMITERS.get(name)
        if current is None or current[0] != limit:
            current = (limit, threading.Semaphore(limit))
            _THREAD_LIMITERS[name] = current
        return current[1]


@asynccontextmanager
async def async_concurrency_limit(
    name: str,
    limit: object,
    *,
    logger: logging.Logger | logging.LoggerAdapter | None = None,
) -> Iterator[None]:
    normalized_limit = positive_limit_or_none(limit)
    if normalized_limit is None:
        yield
        return

    semaphore = _async_limiter(name, normalized_limit)
    started_at = time.perf_counter()
    await semaphore.acquire()
    wait_ms = _wait_ms(started_at)
    _log_wait(logger=logger, name=name, limit=normalized_limit, wait_ms=wait_ms)
    try:
        yield
    finally:
        semaphore.release()


@contextmanager
def thread_concurrency_limit(
    name: str,
    limit: object,
    *,
    logger: logging.Logger | logging.LoggerAdapter | None = None,
) -> Iterator[None]:
    normalized_limit = positive_limit_or_none(limit)
    if normalized_limit is None:
        yield
        return

    semaphore = _thread_limiter(name, normalized_limit)
    started_at = time.perf_counter()
    semaphore.acquire()
    wait_ms = _wait_ms(started_at)
    _log_wait(logger=logger, name=name, limit=normalized_limit, wait_ms=wait_ms)
    try:
        yield
    finally:
        semaphore.release()
