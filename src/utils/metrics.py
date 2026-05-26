"""
Prometheus metrics for the Temporal worker runtime.

Metrics must never be a hard runtime dependency for the AI worker. Every public
function in this module is a safe no-op unless METRICS_ENABLED=true and
prometheus-client is installed.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from functools import wraps
from time import perf_counter, time
from typing import Any, AsyncIterator, Awaitable, Callable, TypeVar

from src.utils.settings import settings

logger = logging.getLogger("BukaeMetrics")

try:
    from prometheus_client import Counter, Gauge, Histogram, start_http_server
except ImportError:  # pragma: no cover - only relevant in stripped runtime images.
    Counter = Gauge = Histogram = None  # type: ignore[assignment]
    start_http_server = None  # type: ignore[assignment]

F = TypeVar("F", bound=Callable[..., Awaitable[Any]])

_started = False
_enabled = False

_WORKER_UP = (
    Gauge("bukae_worker_up", "Whether the Bukae AI Temporal worker process is running.")
    if Gauge is not None
    else None
)
_TEMPORAL_CLIENT_UP = (
    Gauge("bukae_temporal_client_up", "Whether the Bukae AI worker is connected to Temporal.")
    if Gauge is not None
    else None
)
_LAST_HEARTBEAT = (
    Gauge(
        "bukae_worker_last_heartbeat_timestamp_seconds",
        "Unix timestamp of the latest Bukae AI worker heartbeat.",
    )
    if Gauge is not None
    else None
)
_RUNNING_ACTIVITIES = (
    Gauge(
        "bukae_worker_running_activities",
        "Number of currently running Temporal activities.",
        ["activity_type"],
    )
    if Gauge is not None
    else None
)
_ACTIVITY_COMPLETED = (
    Counter(
        "bukae_activity_completed_total",
        "Completed Bukae AI Temporal activities.",
        ["activity_type"],
    )
    if Counter is not None
    else None
)
_ACTIVITY_FAILED = (
    Counter(
        "bukae_activity_failed_total",
        "Failed Bukae AI Temporal activities.",
        ["activity_type", "failure_category"],
    )
    if Counter is not None
    else None
)
_ACTIVITY_DURATION = (
    Histogram(
        "bukae_activity_duration_seconds",
        "Bukae AI Temporal activity duration in seconds.",
        ["activity_type"],
        buckets=(0.5, 1, 2.5, 5, 10, 30, 60, 120, 300, 600),
    )
    if Histogram is not None
    else None
)
_SOURCE_AUTH_HEALTH = (
    Gauge(
        "bukae_benchmark_source_auth_health",
        "Whether benchmark source auth cookies are locally healthy.",
        ["platform"],
    )
    if Gauge is not None
    else None
)
_SOURCE_AUTH_COOKIE_FILE_PRESENT = (
    Gauge(
        "bukae_benchmark_source_auth_cookie_file_present",
        "Whether benchmark source auth cookie file exists.",
        ["platform"],
    )
    if Gauge is not None
    else None
)
_SOURCE_AUTH_REQUIRED_COOKIE_PRESENT = (
    Gauge(
        "bukae_benchmark_source_auth_required_cookie_present",
        "Whether benchmark source auth cookie file contains the required session cookie name.",
        ["platform"],
    )
    if Gauge is not None
    else None
)
_SOURCE_AUTH_COOKIE_FILE_AGE_HOURS = (
    Gauge(
        "bukae_benchmark_source_auth_cookie_file_age_hours",
        "Age in hours of the configured benchmark source auth cookie file.",
        ["platform"],
    )
    if Gauge is not None
    else None
)


def start_metrics_server_once() -> bool:
    global _enabled, _started

    if not settings.metrics_enabled:
        _enabled = False
        return False
    if start_http_server is None:
        _enabled = False
        logger.warning("METRICS_ENABLED=true 이지만 prometheus-client가 설치되어 있지 않습니다.")
        return False
    if _started:
        return True

    start_http_server(int(settings.metrics_port), addr=str(settings.metrics_host))
    _started = True
    _enabled = True
    logger.info(
        "Prometheus metrics endpoint started: host=%s port=%s",
        settings.metrics_host,
        settings.metrics_port,
    )
    return True


def set_worker_up(is_up: bool) -> None:
    if _enabled and _WORKER_UP is not None:
        _WORKER_UP.set(1 if is_up else 0)


def set_temporal_client_up(is_up: bool) -> None:
    if _enabled and _TEMPORAL_CLIENT_UP is not None:
        _TEMPORAL_CLIENT_UP.set(1 if is_up else 0)


def mark_worker_heartbeat() -> None:
    if _enabled and _LAST_HEARTBEAT is not None:
        _LAST_HEARTBEAT.set(time())


def record_source_auth_health(
    *,
    platform: str,
    healthy: bool,
    cookie_file_present: bool,
    required_cookie_present: bool,
    cookie_file_age_hours: float | None,
) -> None:
    if not _enabled:
        return
    label = str(platform or "UNKNOWN").upper()
    if _SOURCE_AUTH_HEALTH is not None:
        _SOURCE_AUTH_HEALTH.labels(platform=label).set(1 if healthy else 0)
    if _SOURCE_AUTH_COOKIE_FILE_PRESENT is not None:
        _SOURCE_AUTH_COOKIE_FILE_PRESENT.labels(platform=label).set(1 if cookie_file_present else 0)
    if _SOURCE_AUTH_REQUIRED_COOKIE_PRESENT is not None:
        _SOURCE_AUTH_REQUIRED_COOKIE_PRESENT.labels(platform=label).set(1 if required_cookie_present else 0)
    if _SOURCE_AUTH_COOKIE_FILE_AGE_HOURS is not None:
        _SOURCE_AUTH_COOKIE_FILE_AGE_HOURS.labels(platform=label).set(
            float(cookie_file_age_hours) if cookie_file_age_hours is not None else -1.0
        )


async def worker_heartbeat_loop() -> None:
    interval = max(float(settings.metrics_heartbeat_interval_seconds or 15.0), 1.0)
    while True:
        mark_worker_heartbeat()
        await asyncio.sleep(interval)


@asynccontextmanager
async def track_activity(activity_type: str) -> AsyncIterator[None]:
    started_at = perf_counter()
    if _enabled and _RUNNING_ACTIVITIES is not None:
        _RUNNING_ACTIVITIES.labels(activity_type=activity_type).inc()

    try:
        yield
    except Exception as exc:
        if _enabled and _ACTIVITY_FAILED is not None:
            _ACTIVITY_FAILED.labels(
                activity_type=activity_type,
                failure_category=exc.__class__.__name__,
            ).inc()
        raise
    else:
        if _enabled and _ACTIVITY_COMPLETED is not None:
            _ACTIVITY_COMPLETED.labels(activity_type=activity_type).inc()
    finally:
        if _enabled and _ACTIVITY_DURATION is not None:
            _ACTIVITY_DURATION.labels(activity_type=activity_type).observe(perf_counter() - started_at)
        if _enabled and _RUNNING_ACTIVITIES is not None:
            _RUNNING_ACTIVITIES.labels(activity_type=activity_type).dec()


def track_temporal_activity(activity_type: str) -> Callable[[F], F]:
    def decorator(func: F) -> F:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            async with track_activity(activity_type):
                return await func(*args, **kwargs)

        return wrapper  # type: ignore[return-value]

    return decorator
