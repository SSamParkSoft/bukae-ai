"""
runtime_lock.py

Debug-only runtime lock utility.

프로덕션 correctness는 Spring DB control plane의
`command_version + checkpoint + recovery`로 보장해야 하며,
이 모듈은 로컬 개발/실험 환경에서만 중복 실행을 완화하는 보조 유틸입니다.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from typing import Iterator

from src.utils.settings import settings
from src.utils.runtime_logger import logger

try:
    import redis
except Exception:  # pragma: no cover - optional dependency
    redis = None


_IN_MEMORY_GUARD = threading.Lock()
_IN_MEMORY_LOCKS: dict[str, tuple[str, float]] = {}


@dataclass(frozen=True)
class RuntimeLockResult:
    acquired: bool
    backend: str
    key: str


@lru_cache(maxsize=1)
def _get_redis_client():
    if redis is None or not settings.redis_url:
        return None
    try:
        return redis.Redis.from_url(settings.redis_url, decode_responses=True)
    except Exception as exc:  # pragma: no cover
        logger.warning(f"[runtime_lock] Redis 초기화를 건너뜁니다: {exc}")
        return None


def _acquire_in_memory_lock(key: str, token: str, ttl_seconds: int) -> bool:
    now = time.time()
    with _IN_MEMORY_GUARD:
        current = _IN_MEMORY_LOCKS.get(key)
        if current and current[1] > now and current[0] != token:
            return False
        _IN_MEMORY_LOCKS[key] = (token, now + ttl_seconds)
        return True


def _release_in_memory_lock(key: str, token: str) -> None:
    with _IN_MEMORY_GUARD:
        current = _IN_MEMORY_LOCKS.get(key)
        if current and current[0] == token:
            _IN_MEMORY_LOCKS.pop(key, None)


def acquire_job_lock(job_id: str, token: str, *, ttl_seconds: int = 900) -> RuntimeLockResult:
    key = f"agent:job-lock:{job_id}"
    client = _get_redis_client()
    if client is not None:
        try:
            acquired = bool(client.set(key, token, nx=True, ex=ttl_seconds))
            return RuntimeLockResult(acquired=acquired, backend="redis", key=key)
        except Exception as exc:  # pragma: no cover
            logger.warning(f"[runtime_lock] Redis 락 획득에 실패해 로컬 락으로 대체합니다: {exc}")

    acquired = _acquire_in_memory_lock(key, token, ttl_seconds)
    return RuntimeLockResult(acquired=acquired, backend="memory", key=key)


def release_job_lock(result: RuntimeLockResult, token: str) -> None:
    if result.backend == "redis":
        client = _get_redis_client()
        if client is None:
            return
        try:
            current = client.get(result.key)
            if current == token:
                client.delete(result.key)
        except Exception as exc:  # pragma: no cover
            logger.warning(f"[runtime_lock] Redis 락 해제에 실패했습니다: {exc}")
        return

    _release_in_memory_lock(result.key, token)


@contextmanager
def job_runtime_guard(job_id: str, run_id: str, *, ttl_seconds: int = 900) -> Iterator[RuntimeLockResult]:
    result = acquire_job_lock(job_id, run_id, ttl_seconds=ttl_seconds)
    try:
        yield result
    finally:
        if result.acquired:
            release_job_lock(result, run_id)


__all__ = ["RuntimeLockResult", "job_runtime_guard", "acquire_job_lock", "release_job_lock"]
