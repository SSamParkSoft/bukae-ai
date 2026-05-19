"""
Console logging configuration for Bukae worker processes.
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from src.utils.json_safety import make_json_safe
from src.utils.settings import settings


LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"

_BASE_RECORD_KEYS = frozenset(logging.LogRecord("", 0, "", 0, "", (), None).__dict__)
_EXTRA_SKIP_KEYS = _BASE_RECORD_KEYS | {"message", "asctime", "taskName"}

_RESET = "\033[0m"
_DIM = "\033[2m"
_BOLD = "\033[1m"
_COLORS = {
    "DEBUG": "\033[36m",
    "INFO": "\033[32m",
    "WARNING": "\033[33m",
    "ERROR": "\033[31m",
    "CRITICAL": "\033[1;31m",
}
_LOGGER_COLORS = {
    "BukaeWorker": "\033[35m",
    "BukaeTemporalWorker": "\033[36m",
    "BukaePromptBudget": "\033[34m",
}


def _kst_converter(*_: Any) -> tuple[int, ...]:
    return datetime.now(tz=ZoneInfo("Asia/Seoul")).timetuple()


logging.Formatter.converter = _kst_converter


def _should_colorize() -> bool:
    mode = getattr(settings, "log_color", "auto").strip().lower()
    if mode in {"1", "true", "yes", "on", "always"}:
        return True
    if mode in {"0", "false", "no", "off", "never"}:
        return False
    return bool(getattr(sys.stderr, "isatty", lambda: False)())


def _format_value(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)
    text = str(value)
    if any(char.isspace() for char in text) or text == "":
        return json.dumps(text, ensure_ascii=False)
    return text


def _record_timestamp(record: logging.LogRecord) -> str:
    return datetime.fromtimestamp(
        record.created,
        tz=ZoneInfo("Asia/Seoul"),
    ).isoformat(timespec="milliseconds")


def _record_extra(record: logging.LogRecord) -> dict[str, Any]:
    return {
        key: value
        for key, value in sorted(record.__dict__.items())
        if key not in _EXTRA_SKIP_KEYS and not key.startswith("_")
    }


class BukaeConsoleFormatter(logging.Formatter):
    """Readable console formatter with stable key-value extras."""

    def __init__(self, *, colorize: bool | None = None) -> None:
        super().__init__(LOG_FORMAT)
        self.colorize = _should_colorize() if colorize is None else colorize

    def format(self, record: logging.LogRecord) -> str:
        line = super().format(record)
        extras = _record_extra(record)
        if extras:
            fields = " ".join(f"{key}={_format_value(value)}" for key, value in extras.items())
            line = f"{line} | {fields}"
        if not self.colorize:
            return line
        return self._colorize(record, line)

    def _colorize(self, record: logging.LogRecord, line: str) -> str:
        level_color = _COLORS.get(record.levelname, "")
        logger_color = _LOGGER_COLORS.get(record.name, _DIM)
        level_label = f"{level_color}{_BOLD}{record.levelname}{_RESET}"
        logger_label = f"{logger_color}{record.name}{_RESET}"
        colored = line.replace(f" - {record.name} - ", f" - {logger_label} - ", 1)
        colored = colored.replace(f" - {record.levelname} - ", f" - {level_label} - ", 1)
        if level_color and record.levelno >= logging.WARNING:
            return f"{level_color}{colored}{_RESET}"
        return colored


class BukaeJsonFormatter(logging.Formatter):
    """Structured JSON formatter for searchable production logs."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": _record_timestamp(record),
            "logger": record.name,
            "level": record.levelname,
            "message": record.getMessage(),
        }
        for key, value in _record_extra(record).items():
            if key not in payload:
                payload[key] = make_json_safe(value)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack_info"] = self.formatStack(record.stack_info)
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _build_runtime_formatter() -> logging.Formatter:
    log_format = getattr(settings, "log_format", "console").strip().lower()
    if log_format == "json":
        return BukaeJsonFormatter()
    return BukaeConsoleFormatter()


def configure_runtime_logging() -> None:
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    formatter = _build_runtime_formatter()
    root_logger = logging.getLogger()

    if not root_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(formatter)
        handler.setLevel(level)
        root_logger.addHandler(handler)
    else:
        for handler in root_logger.handlers:
            handler.setLevel(level)
            handler.setFormatter(formatter)

    root_logger.setLevel(level)
    logging.getLogger("BukaeWorker").setLevel(level)
    logging.getLogger("BukaeTemporalWorker").setLevel(level)
    logging.getLogger("temporalio").setLevel(level)


__all__ = ["BukaeConsoleFormatter", "BukaeJsonFormatter", "LOG_FORMAT", "configure_runtime_logging"]
