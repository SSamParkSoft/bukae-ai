"""
runtime_monitoring.py

OpenTelemetry가 설치/설정된 환경에서는 trace/span을 기록하고,
그 외 환경에서는 no-op으로 동작하는 경량 모니터링 스캐폴드입니다.
"""
from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache
from typing import Any, Iterator

from src.utils.settings import settings
from src.utils.runtime_logger import logger

try:
    from opentelemetry import trace
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
except Exception:  # pragma: no cover - optional dependency
    trace = None
    Resource = None
    TracerProvider = None
    BatchSpanProcessor = None
    OTLPSpanExporter = None


@lru_cache(maxsize=1)
def _get_tracer():
    if trace is None or not settings.otel_exporter_otlp_endpoint:
        return None

    try:
        provider = TracerProvider(
            resource=Resource.create({"service.name": settings.otel_service_name})
        )
        provider.add_span_processor(
            BatchSpanProcessor(
                OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint)
            )
        )
        trace.set_tracer_provider(provider)
        return trace.get_tracer(settings.otel_service_name)
    except Exception as exc:  # pragma: no cover - telemetry failure must not break agent
        logger.warning(f"[runtime_monitoring] OTel tracer 초기화를 건너뜁니다: {exc}")
        return None


def _set_span_attributes(span, attributes: dict[str, Any] | None) -> None:
    if span is None or not attributes:
        return
    for key, value in attributes.items():
        if value is None:
            continue
        if isinstance(value, (bool, int, float, str)):
            span.set_attribute(key, value)
        else:
            span.set_attribute(key, str(value))


@contextmanager
def start_span(name: str, *, attributes: dict[str, Any] | None = None) -> Iterator[Any]:
    tracer = _get_tracer()
    if tracer is None:
        yield None
        return

    with tracer.start_as_current_span(name) as span:
        _set_span_attributes(span, attributes)
        yield span


__all__ = ["start_span"]
