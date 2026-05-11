"""
Runtime-wide Python logger.

RabbitMQ publisher와 분리된 순수 로깅 진입점이다.
"""
from __future__ import annotations

import logging

from src.utils.logging_config import configure_runtime_logging


configure_runtime_logging()

logger = logging.getLogger("BukaeWorker")


__all__ = ["logger"]
