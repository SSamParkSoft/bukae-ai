"""
Runtime-wide Python logger.

RabbitMQ publisher와 분리된 순수 로깅 진입점이다.
"""
from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from src.utils.settings import settings


logging.Formatter.converter = lambda *args: datetime.now(tz=ZoneInfo("Asia/Seoul")).timetuple()

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

logger = logging.getLogger("BukaeWorker")


__all__ = ["logger"]
