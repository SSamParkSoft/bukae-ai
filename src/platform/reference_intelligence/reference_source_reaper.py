from __future__ import annotations

import logging
import os
import re
import shutil
import time
from datetime import datetime
from pathlib import Path
from uuid import UUID

from src.utils.settings import settings


logger = logging.getLogger("BukaeReferenceSourceReaper")
REFERENCE_WORKDIR_MAX_AGE_SECONDS = 86400
REFERENCE_WORKDIR_ROOTS = ("benchmark_sources", "benchmark_thumbnails")
_REFERENCE_NAMESPACE_PATTERN = re.compile(
    r"^reference-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$"
)


def reap_expired_reference_workdirs(
    now: float | int | datetime | None = None,
    max_age_seconds: float = REFERENCE_WORKDIR_MAX_AGE_SECONDS,
) -> dict[str, int]:
    """Delete only expired, local Reference V1 work namespaces.

    Reference work directories have the exact layout
    ``reference-{UUID}/reference-{UUID}`` under each of the two benchmark
    temporary roots. Eligibility is based on the newest entry mtime, so a
    partially active namespace is retained even when an older child is stale.
    """

    now_seconds = _timestamp(now)
    cutoff = now_seconds - max(0.0, float(max_age_seconds))
    counts = {
        "roots": 0,
        "scanned": 0,
        "eligible": 0,
        "deleted": 0,
        "skipped": 0,
        "errors": 0,
    }

    for root_name in REFERENCE_WORKDIR_ROOTS:
        root = Path(settings.temp_dir) / root_name
        counts["roots"] += 1
        if root.is_symlink() or not root.is_dir():
            continue
        try:
            entries = list(root.iterdir())
        except OSError as exc:
            counts["errors"] += 1
            logger.warning(
                "reference source reaper root scan failed: root=%s error_type=%s",
                root_name,
                type(exc).__name__,
            )
            continue

        for namespace_root in entries:
            candidate = _validated_namespace(root, namespace_root)
            if candidate is None:
                if namespace_root.name.startswith("reference-"):
                    counts["skipped"] += 1
                continue
            counts["scanned"] += 1
            newest_mtime = _newest_entry_mtime(candidate)
            if newest_mtime is None:
                counts["skipped"] += 1
                continue
            if newest_mtime >= cutoff:
                counts["skipped"] += 1
                continue
            counts["eligible"] += 1
            try:
                if candidate.is_symlink():
                    counts["skipped"] += 1
                    continue
                shutil.rmtree(candidate)
                _remove_empty_namespace_parent(candidate)
            except FileNotFoundError:
                # A concurrent cleanup is an idempotent success.
                counts["skipped"] += 1
            except OSError as exc:
                counts["errors"] += 1
                logger.warning(
                    "reference source reaper deletion failed: root=%s error_type=%s",
                    root_name,
                    type(exc).__name__,
                )
            else:
                counts["deleted"] += 1

    logger.info(
        "reference source reaper sweep: roots=%d scanned=%d eligible=%d deleted=%d skipped=%d errors=%d",
        counts["roots"],
        counts["scanned"],
        counts["eligible"],
        counts["deleted"],
        counts["skipped"],
        counts["errors"],
    )
    return counts


def _timestamp(value: float | int | datetime | None) -> float:
    if value is None:
        return time.time()
    if isinstance(value, datetime):
        return value.timestamp()
    return float(value)


def _validated_namespace(root: Path, namespace_root: Path) -> Path | None:
    match = _REFERENCE_NAMESPACE_PATTERN.fullmatch(namespace_root.name)
    if match is None:
        return None
    try:
        parsed = UUID(match.group(1))
    except ValueError:
        return None
    if str(parsed) != match.group(1):
        return None
    if namespace_root.is_symlink() or not namespace_root.is_dir():
        return None

    inner = namespace_root / namespace_root.name
    if inner.is_symlink() or not inner.is_dir():
        return None
    try:
        if any(entry.name != inner.name for entry in namespace_root.iterdir()):
            return None
    except OSError:
        return None
    try:
        resolved_root = root.resolve(strict=True)
        resolved_outer = namespace_root.resolve(strict=True)
        resolved_inner = inner.resolve(strict=True)
    except OSError:
        return None
    if resolved_outer.parent != resolved_root:
        return None
    if resolved_inner.parent != resolved_outer or resolved_inner.name != namespace_root.name:
        return None
    if _contains_symlink(namespace_root):
        return None
    return inner


def _contains_symlink(directory: Path) -> bool:
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.is_symlink():
                    return True
                if entry.is_dir(follow_symlinks=False) and _contains_symlink(Path(entry.path)):
                    return True
    except OSError:
        return True
    return False


def _newest_entry_mtime(directory: Path) -> float | None:
    newest: float | None = None
    pending = [directory]
    while pending:
        current = pending.pop()
        try:
            current_stat = current.stat(follow_symlinks=False)
        except OSError:
            return None
        newest = current_stat.st_mtime if newest is None else max(newest, current_stat.st_mtime)
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    if entry.is_symlink():
                        return None
                    entry_stat = entry.stat(follow_symlinks=False)
                    newest = max(newest, entry_stat.st_mtime)
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(Path(entry.path))
        except OSError:
            return None
    return newest


def _remove_empty_namespace_parent(candidate: Path) -> None:
    parent = candidate.parent
    if parent.name != candidate.name:
        return
    try:
        parent.rmdir()
    except OSError:
        return


__all__ = [
    "REFERENCE_WORKDIR_MAX_AGE_SECONDS",
    "REFERENCE_WORKDIR_ROOTS",
    "reap_expired_reference_workdirs",
]
