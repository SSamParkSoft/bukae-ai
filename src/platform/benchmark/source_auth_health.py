from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from src.utils.metrics import record_source_auth_health
from src.utils.settings import settings


@dataclass(frozen=True)
class SourceAuthHealth:
    platform: str
    cookie_file_path: str
    cookie_file_configured: bool
    cookie_file_present: bool
    cookie_file_readable: bool
    required_cookie_present: bool
    cookie_file_age_hours: float | None
    max_age_hours: float
    health_status: str


_INSTAGRAM_REQUIRED_COOKIES = ("sessionid",)
_TIKTOK_REQUIRED_COOKIES = ("sid_tt", "sessionid", "sessionid_ss")


def collect_source_auth_health() -> list[SourceAuthHealth]:
    instagram_provider_policy = _instagram_source_provider_policy()
    return [
        _managed_provider_health("INSTAGRAM")
        if "local" not in instagram_provider_policy
        else _collect_platform_health(
            platform="INSTAGRAM",
            cookie_file=str(settings.instagram_cookies_file or "").strip(),
            max_age_hours=float(settings.instagram_cookies_max_age_hours or 0.0),
            required_cookie_names=_INSTAGRAM_REQUIRED_COOKIES,
        ),
        _collect_platform_health(
            platform="TIKTOK",
            cookie_file=str(settings.tiktok_cookies_file or "").strip(),
            max_age_hours=float(settings.tiktok_cookies_max_age_hours or 0.0),
            required_cookie_names=_TIKTOK_REQUIRED_COOKIES,
        ),
    ]


def emit_source_auth_health_logs(*, logger: logging.Logger | logging.LoggerAdapter) -> list[SourceAuthHealth]:
    snapshots = collect_source_auth_health()
    for snapshot in snapshots:
        record_source_auth_health(
            platform=snapshot.platform,
            healthy=snapshot.health_status in {"ok", "managed_provider"},
            cookie_file_present=snapshot.cookie_file_present,
            required_cookie_present=snapshot.required_cookie_present,
            cookie_file_age_hours=snapshot.cookie_file_age_hours,
        )
        logger.info(
            "benchmark source auth health: "
            "platform=%s health_status=%s cookie_file_configured=%s cookie_file_present=%s "
            "cookie_file_readable=%s required_cookie_present=%s cookie_file_age_hours=%s "
            "max_age_hours=%s",
            snapshot.platform,
            snapshot.health_status,
            snapshot.cookie_file_configured,
            snapshot.cookie_file_present,
            snapshot.cookie_file_readable,
            snapshot.required_cookie_present,
            _format_optional_float(snapshot.cookie_file_age_hours),
            _format_optional_float(snapshot.max_age_hours),
        )
    return snapshots


def _instagram_source_provider_policy() -> set[str]:
    raw = str(settings.instagram_source_provider or "apify")
    providers = {item.strip().lower() for item in raw.split(",") if item.strip()}
    return providers or {"apify"}


def _managed_provider_health(platform: str) -> SourceAuthHealth:
    return SourceAuthHealth(
        platform=platform,
        cookie_file_path="",
        cookie_file_configured=False,
        cookie_file_present=False,
        cookie_file_readable=False,
        required_cookie_present=True,
        cookie_file_age_hours=None,
        max_age_hours=0.0,
        health_status="managed_provider",
    )


async def source_auth_health_loop(*, logger: logging.Logger | logging.LoggerAdapter) -> None:
    interval = max(float(settings.source_auth_health_interval_seconds or 0.0), 0.0)
    if interval <= 0:
        return
    while True:
        await asyncio.sleep(interval)
        try:
            emit_source_auth_health_logs(logger=logger)
        except Exception as exc:  # pragma: no cover - defensive observability guard.
            logger.warning("benchmark source auth health check failed: %s", exc)


def _collect_platform_health(
    *,
    platform: str,
    cookie_file: str,
    max_age_hours: float,
    required_cookie_names: Iterable[str],
) -> SourceAuthHealth:
    configured = bool(cookie_file)
    if not configured:
        return SourceAuthHealth(
            platform=platform,
            cookie_file_path="",
            cookie_file_configured=False,
            cookie_file_present=False,
            cookie_file_readable=False,
            required_cookie_present=False,
            cookie_file_age_hours=None,
            max_age_hours=max_age_hours,
            health_status="missing",
        )

    path = Path(cookie_file).expanduser()
    if not path.is_file():
        return SourceAuthHealth(
            platform=platform,
            cookie_file_path=str(path),
            cookie_file_configured=True,
            cookie_file_present=False,
            cookie_file_readable=False,
            required_cookie_present=False,
            cookie_file_age_hours=None,
            max_age_hours=max_age_hours,
            health_status="missing",
        )

    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return SourceAuthHealth(
            platform=platform,
            cookie_file_path=str(path),
            cookie_file_configured=True,
            cookie_file_present=True,
            cookie_file_readable=False,
            required_cookie_present=False,
            cookie_file_age_hours=_cookie_age_hours(path),
            max_age_hours=max_age_hours,
            health_status="unreadable",
        )

    required_present = _contains_cookie_name(text, required_cookie_names)
    age_hours = _cookie_age_hours(path)
    stale = max_age_hours > 0 and age_hours is not None and age_hours > max_age_hours
    if not required_present:
        status = "required_cookie_missing"
    elif stale:
        status = "stale"
    else:
        status = "ok"

    return SourceAuthHealth(
        platform=platform,
        cookie_file_path=str(path),
        cookie_file_configured=True,
        cookie_file_present=True,
        cookie_file_readable=True,
        required_cookie_present=required_present,
        cookie_file_age_hours=age_hours,
        max_age_hours=max_age_hours,
        health_status=status,
    )


def _contains_cookie_name(text: str, required_cookie_names: Iterable[str]) -> bool:
    names = {name.strip().lower() for name in required_cookie_names if name.strip()}
    if not names:
        return True
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        columns = line.split("\t")
        cookie_name = columns[5].strip().lower() if len(columns) >= 6 else ""
        if cookie_name in names:
            return True
    return any(_contains_cookie_assignment(text, name) for name in names)


def _contains_cookie_assignment(text: str, cookie_name: str) -> bool:
    escaped_name = re.escape(cookie_name.strip())
    if not escaped_name:
        return False
    return re.search(
        rf"(?<![A-Za-z0-9_-]){escaped_name}(?![A-Za-z0-9_-])\s*[=:]",
        str(text or ""),
        flags=re.IGNORECASE,
    ) is not None


def _cookie_age_hours(path: Path) -> float | None:
    try:
        return max(0.0, (time.time() - path.stat().st_mtime) / 3600)
    except OSError:
        return None


def _format_optional_float(value: float | None) -> str:
    if value is None:
        return "none"
    return f"{value:.2f}"
