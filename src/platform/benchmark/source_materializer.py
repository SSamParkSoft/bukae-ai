from __future__ import annotations

import json
import logging
import mimetypes
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID

from src.platform.reference_intelligence.source_metadata import normalize_source_metadata
from src.utils.concurrency import thread_concurrency_limit
from src.utils.settings import settings
from src.utils.supabase_storage import is_supabase_storage_configured
from src.platform.reference_intelligence.youtube_data_api import (
    YouTubeDataApiError,
    fetch_youtube_video_duration,
)


BENCHMARK_SOURCE_TOO_LONG_MESSAGE = "영상이 3분을 초과했습니다. 3분 이하 영상만 분석할 수 있습니다."
_COOKIE_FILE_UNSET = object()
_LOGGER = logging.getLogger("BukaeWorker")


class BenchmarkSourceMaterializationError(RuntimeError):
    pass


class BenchmarkSourceAccessRestrictedError(BenchmarkSourceMaterializationError):
    retryable = False

    def __init__(self, *, age_restricted: bool = False) -> None:
        self.code = "SOURCE_AGE_RESTRICTED" if age_restricted else "SOURCE_ACCESS_RESTRICTED"
        super().__init__(self.code)


class BenchmarkSourceDownloaderError(BenchmarkSourceMaterializationError):
    def __init__(self, message: str, *, provider: str = "", stderr: str = "") -> None:
        super().__init__(message)
        self.provider = provider
        self.stderr = stderr


class BenchmarkSourceAuthenticationError(BenchmarkSourceDownloaderError):
    pass


class BenchmarkSourceRateLimitedError(BenchmarkSourceDownloaderError):
    pass


class BenchmarkSourceDownloadTimeoutError(BenchmarkSourceDownloaderError):
    pass


class BenchmarkSourceProbeTimeoutError(BenchmarkSourceMaterializationError):
    pass


class BenchmarkSourceDurationExceededError(BenchmarkSourceMaterializationError):
    def __init__(self, *, duration_sec: float, max_duration_sec: float) -> None:
        super().__init__(BENCHMARK_SOURCE_TOO_LONG_MESSAGE)
        self.duration_sec = duration_sec
        self.max_duration_sec = max_duration_sec


class BenchmarkSourceUnsupportedUrlError(BenchmarkSourceMaterializationError):
    pass


@dataclass(frozen=True)
class PreparedBenchmarkSource:
    mode: str
    file_uri: str
    mime_type: str
    local_path: Path | None = None
    cleanup_dir: Path | None = None
    duration_sec: float | None = None
    thumbnail_url: str = ""
    external_uri_platform: str = ""
    external_uri_selected_field: str = ""
    apify_kvs_store_id: str | None = None
    apify_kvs_record_key: str | None = None
    source_text: str | None = field(default=None, repr=False)
    source_metadata: dict | None = field(default=None, repr=False)


PREPARED_REFERENCE_SOURCE_VERSION = "reference-prepared-source.v1"


def prepared_source_to_payload(
    source: PreparedBenchmarkSource, *, reference_analysis_id: str, source_id: str, source_url: str,
) -> dict:
    payload = {
        "schemaVersion": PREPARED_REFERENCE_SOURCE_VERSION,
        "referenceAnalysisId": str(UUID(reference_analysis_id)), "sourceId": str(UUID(source_id)),
        "originalUrl": source_url.strip(), "platform": source.external_uri_platform,
        "mode": source.mode, "fileUri": source.file_uri, "mimeType": source.mime_type,
        "durationSec": float(normalize_duration_sec(source.duration_sec)),
        "selectedField": source.external_uri_selected_field,
        "kvsStoreId": source.apify_kvs_store_id or "", "kvsRecordKey": source.apify_kvs_record_key or "",
    }
    prepared_source_from_payload(payload, reference_analysis_id=reference_analysis_id, source_id=source_id,
                                 source_url=source_url, platform_type=source.external_uri_platform,
                                 duration_sec=source.duration_sec)
    return payload


def prepared_source_from_payload(
    payload: object, *, reference_analysis_id: str, source_id: str, source_url: str,
    platform_type: str, duration_sec: object | None = None,
) -> PreparedBenchmarkSource:
    from src.platform.benchmark.apify_social_video_uri import parse_tiktok_kvs_download_addr

    fields = {"schemaVersion", "referenceAnalysisId", "sourceId", "originalUrl", "platform", "mode",
              "fileUri", "mimeType", "durationSec", "selectedField", "kvsStoreId", "kvsRecordKey"}
    try:
        if not isinstance(payload, dict) or set(payload) != fields:
            raise ValueError()
        platform = str(platform_type).upper()
        if (payload["schemaVersion"] != PREPARED_REFERENCE_SOURCE_VERSION
                or str(UUID(payload["referenceAnalysisId"])) != str(UUID(reference_analysis_id))
                or str(UUID(payload["sourceId"])) != str(UUID(source_id))
                or payload["originalUrl"] != source_url.strip()
                or platform not in {"INSTAGRAM", "TIKTOK"} or payload["platform"] != platform
                or payload["mode"] != "apify_external_uri" or payload["mimeType"] != "video/mp4"):
            raise ValueError()
        _validate_single_content_url(source_url.strip(), platform_type=platform)
        uri = payload["fileUri"]
        parsed = urlparse(uri)
        if not isinstance(uri, str) or parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError()
        canonical_duration = normalize_duration_sec(payload["durationSec"])
        if duration_sec is not None and canonical_duration != normalize_duration_sec(duration_sec):
            raise ValueError()
        if not isinstance(payload["selectedField"], str) or not payload["selectedField"].strip():
            raise ValueError()
        store_id, record_key = payload["kvsStoreId"], payload["kvsRecordKey"]
        if not isinstance(store_id, str) or not isinstance(record_key, str):
            raise ValueError()
        if platform == "TIKTOK":
            if parse_tiktok_kvs_download_addr(uri) != (store_id, record_key):
                raise ValueError()
        elif store_id or record_key:
            raise ValueError()
    except (ValueError, TypeError, AttributeError, BenchmarkSourceMaterializationError) as exc:
        raise BenchmarkSourceMaterializationError("prepared source payload is invalid or mismatched") from exc
    return PreparedBenchmarkSource(
        mode="apify_external_uri", file_uri=uri, mime_type="video/mp4", duration_sec=float(canonical_duration),
        external_uri_platform=platform, external_uri_selected_field=payload["selectedField"],
        apify_kvs_store_id=store_id or None, apify_kvs_record_key=record_key or None,
    )


def cleanup_prepared_source_external_uri(source: PreparedBenchmarkSource) -> None:
    if source.apify_kvs_store_id and source.apify_kvs_record_key:
        from src.platform.benchmark.apify_social_video_uri import cleanup_tiktok_kvs_record

        cleanup_tiktok_kvs_record(store_id=source.apify_kvs_store_id, record_key=source.apify_kvs_record_key,
                                 token=str(settings.apify_tiktok_token or ""))


def prepare_benchmark_source(
    *,
    source_url: str,
    platform_type: str,
    project_id: str,
    benchmark_submission_id: str,
    duration_sec: object | None = None,
) -> PreparedBenchmarkSource:
    try:
        platform = _social_platform(source_url=source_url, platform_type=platform_type)
    except ValueError:
        platform = ""
    if platform == "INSTAGRAM":
        name, limit = "source_materialization_instagram", settings.source_materialization_instagram_concurrency
    elif platform == "TIKTOK":
        name, limit = "source_materialization_tiktok", settings.source_materialization_tiktok_concurrency
    else:
        name, limit = "source_materialization", settings.source_materialization_concurrency
    with thread_concurrency_limit(name, limit):
        return _prepare_benchmark_source_unlimited(
            source_url=source_url,
            platform_type=platform_type,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            duration_sec=duration_sec,
        )


def _prepare_benchmark_source_unlimited(
    *,
    source_url: str,
    platform_type: str,
    project_id: str,
    benchmark_submission_id: str,
    duration_sec: object | None = None,
) -> PreparedBenchmarkSource:
    normalized_url = str(source_url or "").strip()
    if not normalized_url:
        raise BenchmarkSourceMaterializationError("benchmark source_url is empty")
    _validate_single_content_url(normalized_url, platform_type=platform_type)

    if _social_external_uri_enabled(source_url=normalized_url, platform_type=platform_type):
        from src.platform.benchmark.apify_social_video_uri import resolve_apify_external_video_uri

        resolved = resolve_apify_external_video_uri(
            platform_type=_social_platform(source_url=normalized_url, platform_type=platform_type),
            source_url=normalized_url,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
        )
        return PreparedBenchmarkSource(
            mode="apify_external_uri",
            file_uri=resolved.uri,
            mime_type="video/mp4",
            duration_sec=resolved.duration_seconds,
            source_text=resolved.source_text,
            source_metadata=normalize_source_metadata(getattr(resolved, "source_metadata", None)),
            external_uri_platform=resolved.platform,
            external_uri_selected_field=resolved.selected_field,
            apify_kvs_store_id=resolved.kvs_store_id or None,
            apify_kvs_record_key=resolved.kvs_record_key or None,
        )

    if not _should_materialize_local_source(source_url=normalized_url, platform_type=platform_type):
        if _is_youtube_source(source_url=normalized_url, platform_type=platform_type) and duration_sec is not None:
            canonical_duration_sec = _normalize_youtube_duration(duration_sec)
            duration_sec = float(canonical_duration_sec)
            metadata = {"duration": duration_sec}
        else:
            metadata = _probe_direct_video_metadata(normalized_url, project_id=project_id, benchmark_submission_id=benchmark_submission_id)
        duration_sec = _duration_from_metadata(metadata)
        if _is_youtube_source(source_url=normalized_url, platform_type=platform_type):
            duration_sec = float(_normalize_youtube_duration(duration_sec))
        else:
            _validate_video_duration(duration_sec)
        return PreparedBenchmarkSource(
            mode="direct-url",
            file_uri=normalized_url,
            mime_type="video/*",
            duration_sec=duration_sec,
            thumbnail_url=_thumbnail_url_from_metadata(metadata),
        )

    if not requires_local_video_upload(source_url=normalized_url, platform_type=platform_type):
        metadata = _probe_direct_video_metadata(normalized_url, project_id=project_id, benchmark_submission_id=benchmark_submission_id)
        _validate_video_duration(_duration_from_metadata(metadata))

    work_dir = _source_work_dir(project_id=project_id, benchmark_submission_id=benchmark_submission_id)
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        source_data = _download_local_video_source(
            source_url=normalized_url,
            platform_type=platform_type,
            output_dir=work_dir,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
        )

        local_path = _find_downloaded_video(work_dir)
        if local_path is None:
            raise BenchmarkSourceDownloaderError("benchmark source downloader completed but no video file was produced")

        duration_sec = _probe_local_video_duration_sec(local_path)
        _validate_video_duration(duration_sec)
        return PreparedBenchmarkSource(
            mode="downloaded-video",
            source_metadata=normalize_source_metadata(source_data.get("sourceMetadata")) if isinstance(source_data, dict) else None,
            source_text=source_data.get("sourceText") if isinstance(source_data, dict) and isinstance(source_data.get("sourceText"), str) else None,
            file_uri=str(local_path),
            mime_type=_guess_video_mime_type(local_path),
            local_path=local_path,
            cleanup_dir=work_dir,
            duration_sec=duration_sec,
        )
    except Exception:
        shutil.rmtree(work_dir, ignore_errors=True)
        _remove_empty_reference_namespace_parent(work_dir)
        raise


def cleanup_prepared_benchmark_source(source: PreparedBenchmarkSource) -> None:
    if source.cleanup_dir is not None:
        shutil.rmtree(source.cleanup_dir, ignore_errors=True)
        _remove_empty_reference_namespace_parent(source.cleanup_dir)


def _remove_empty_reference_namespace_parent(work_dir: Path) -> None:
    if work_dir.name != work_dir.parent.name:
        return
    try:
        work_dir.parent.rmdir()
    except OSError:
        return


def requires_local_video_upload(*, source_url: str, platform_type: str) -> bool:
    platform = str(platform_type or "").strip().upper()
    host = urlparse(str(source_url or "").strip()).netloc.lower()
    return (
        platform in {"INSTAGRAM", "TIKTOK"}
        or "instagram.com" in host
        or "tiktok.com" in host
    )


def _should_materialize_local_source(*, source_url: str, platform_type: str) -> bool:
    if _is_youtube_source(source_url=source_url, platform_type=platform_type):
        return False
    if requires_local_video_upload(source_url=source_url, platform_type=platform_type):
        return True
    if not bool(settings.benchmark_source_video_asset_enabled):
        return False
    if not is_supabase_storage_configured():
        return False
    parsed = urlparse(str(source_url or "").strip())
    if parsed.scheme.lower() not in {"http", "https"}:
        return False
    return True


def _is_youtube_source(*, source_url: str, platform_type: str) -> bool:
    platform = str(platform_type or "").strip().upper()
    host = urlparse(str(source_url or "").strip()).netloc.lower()
    return platform == "YOUTUBE" or host == "youtube.com" or host.endswith(".youtube.com") or host in {"youtu.be", "www.youtu.be"}


def normalize_duration_sec(raw_duration: object) -> Decimal:
    """Return the Reference-only canonical duration without changing shared source data."""
    try:
        raw = Decimal(str(raw_duration))
    except (InvalidOperation, ValueError):
        raise BenchmarkSourceMaterializationError("durationSec is not a decimal") from None
    if not raw.is_finite() or raw <= 0:
        raise BenchmarkSourceMaterializationError("durationSec must be finite and positive")
    canonical = raw.quantize(Decimal("0.001"), rounding=ROUND_DOWN)
    if canonical <= 0 or canonical > Decimal("180.000"):
        raise BenchmarkSourceMaterializationError("durationSec must be in (0, 180.000]")
    return canonical


def _normalize_youtube_duration(raw_duration: object) -> Decimal:
    try:
        return normalize_duration_sec(raw_duration)
    except BenchmarkSourceMaterializationError:
        try:
            numeric_duration = float(raw_duration)
        except (TypeError, ValueError):
            raise
        if numeric_duration > 180.0:
            raise BenchmarkSourceDurationExceededError(
                duration_sec=numeric_duration,
                max_duration_sec=180.0,
            ) from None
        raise


def build_gallery_dl_command(
    *,
    source_url: str,
    platform_type: str,
    output_dir: Path,
    cookies_file: str | object = _COOKIE_FILE_UNSET,
) -> list[str]:
    command = [
        "gallery-dl",
        "--dest",
        str(output_dir),
        "--filename",
        "source.{extension}",
    ]
    resolved_cookies_file = (
        _cookies_file_for_platform(platform_type=platform_type, source_url=source_url)
        if cookies_file is _COOKIE_FILE_UNSET
        else str(cookies_file or "").strip()
    )
    if resolved_cookies_file:
        command.extend(["--cookies", resolved_cookies_file])
    command.append(source_url)
    return command


def build_yt_dlp_download_command(
    *,
    source_url: str,
    platform_type: str,
    output_dir: Path,
    cookies_file: str | object = _COOKIE_FILE_UNSET,
) -> list[str]:
    command = [
        "yt-dlp",
        "--no-playlist",
        "--paths",
        str(output_dir),
        "--output",
        "source.%(ext)s",
    ]
    resolved_cookies_file = (
        _cookies_file_for_platform(platform_type=platform_type, source_url=source_url)
        if cookies_file is _COOKIE_FILE_UNSET
        else str(cookies_file or "").strip()
    )
    if resolved_cookies_file:
        command.extend(["--cookies", resolved_cookies_file])
    command.append(source_url)
    return command


def _download_local_video_source(
    *,
    source_url: str,
    platform_type: str,
    output_dir: Path,
    project_id: str = "",
    benchmark_submission_id: str = "",
) -> dict | None:
    if _is_social_source(source_url=source_url, platform_type=platform_type):
        with thread_concurrency_limit("social.local_rollback", settings.social_local_rollback_concurrency):
            return _download_local_video_source_unlimited(
                source_url=source_url, platform_type=platform_type, output_dir=output_dir,
                project_id=project_id, benchmark_submission_id=benchmark_submission_id,
            )
    return _download_local_video_source_unlimited(
        source_url=source_url, platform_type=platform_type, output_dir=output_dir,
        project_id=project_id, benchmark_submission_id=benchmark_submission_id,
    )


def _download_local_video_source_unlimited(
    *, source_url: str, platform_type: str, output_dir: Path,
    project_id: str = "", benchmark_submission_id: str = "",
) -> dict | None:
    if _is_instagram_source(source_url=source_url, platform_type=platform_type):
        policy = _instagram_source_provider_policy()
        if "apify" in policy:
            try:
                from src.platform.benchmark.apify_instagram_source import download_instagram_source_with_apify

                source_metadata = {}
                download_instagram_source_with_apify(
                    source_url=source_url,
                    output_dir=output_dir,
                    project_id=project_id,
                    benchmark_submission_id=benchmark_submission_id,
                    source_metadata_out=source_metadata,
                )
                if _find_downloaded_video(output_dir) is not None:
                    return source_metadata
            except BenchmarkSourceDownloaderError:
                if "local" not in policy:
                    raise
        if "local" not in policy:
            raise BenchmarkSourceDownloaderError("no Instagram benchmark source provider produced a video file")

    errors: list[BenchmarkSourceDownloaderError] = []
    cookie_attempts = _cookie_file_attempts_for_platform(platform_type=platform_type, source_url=source_url)
    has_public_fallback = "" in cookie_attempts and any(cookie_attempts)
    for cookies_file in cookie_attempts:
        if cookies_file:
            _validate_cookie_file_for_platform(
                platform_type=platform_type,
                source_url=source_url,
                cookies_file=cookies_file,
            )

        for provider in _configured_local_download_providers():
            command = _download_command_for_provider(
                provider=provider,
                source_url=source_url,
                platform_type=platform_type,
                output_dir=output_dir,
                cookies_file=cookies_file,
            )
            try:
                subprocess.run(
                    command,
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
                if _find_downloaded_video(output_dir) is not None:
                    return
                errors.append(
                    BenchmarkSourceDownloaderError(
                        f"{provider} completed but no video file was produced",
                        provider=provider,
                    )
                )
            except FileNotFoundError:
                errors.append(
                    BenchmarkSourceDownloaderError(
                        f"{provider} is required to analyze Instagram/TikTok benchmark URLs",
                        provider=provider,
                    )
                )
            except subprocess.TimeoutExpired:
                errors.append(
                    BenchmarkSourceDownloadTimeoutError(
                        f"{provider} timed out while downloading benchmark source: {source_url}",
                        provider=provider,
                    )
                )
            except subprocess.CalledProcessError as exc:
                stderr = " ".join(str(exc.stderr or "").split())
                error = _classify_provider_failure(provider=provider, stderr=stderr, returncode=exc.returncode)
                if has_public_fallback and cookies_file and isinstance(error, BenchmarkSourceAuthenticationError):
                    continue
                errors.append(error)

    if not errors:
        raise BenchmarkSourceDownloaderError("no local benchmark source downloader providers are configured")
    auth_error = next((error for error in errors if isinstance(error, BenchmarkSourceAuthenticationError)), None)
    if auth_error is not None:
        raise auth_error
    rate_error = next((error for error in errors if isinstance(error, BenchmarkSourceRateLimitedError)), None)
    if rate_error is not None:
        raise rate_error
    timeout_error = next((error for error in errors if isinstance(error, BenchmarkSourceDownloadTimeoutError)), None)
    if timeout_error is not None:
        raise timeout_error
    details = " | ".join(str(error) for error in errors)
    raise BenchmarkSourceDownloaderError(f"all benchmark source downloaders failed: {details}")


def _download_command_for_provider(
    *,
    provider: str,
    source_url: str,
    platform_type: str,
    output_dir: Path,
    cookies_file: str | object = _COOKIE_FILE_UNSET,
) -> list[str]:
    normalized = provider.strip().lower()
    if normalized == "gallery-dl":
        return build_gallery_dl_command(
            source_url=source_url,
            platform_type=platform_type,
            output_dir=output_dir,
            cookies_file=cookies_file,
        )
    if normalized == "yt-dlp":
        return build_yt_dlp_download_command(
            source_url=source_url,
            platform_type=platform_type,
            output_dir=output_dir,
            cookies_file=cookies_file,
        )
    raise BenchmarkSourceDownloaderError(f"unsupported benchmark source downloader provider: {provider}")


def _configured_local_download_providers() -> list[str]:
    raw = str(settings.benchmark_local_download_providers or "gallery-dl,yt-dlp")
    providers: list[str] = []
    for item in raw.split(","):
        provider = item.strip()
        if provider and provider not in providers:
            providers.append(provider)
    return providers


def _instagram_source_provider_policy() -> list[str]:
    raw = str(settings.instagram_source_provider or "apify")
    providers: list[str] = []
    for item in raw.split(","):
        provider = item.strip().lower()
        if provider and provider not in providers:
            providers.append(provider)
    return providers or ["apify"]


def _is_instagram_source(*, source_url: str, platform_type: str) -> bool:
    platform = str(platform_type or "").strip().upper()
    host = urlparse(str(source_url or "").strip()).netloc.lower()
    return platform == "INSTAGRAM" or "instagram.com" in host


def _social_platform(*, source_url: str, platform_type: str) -> str:
    platform = str(platform_type or "").strip().upper()
    host = urlparse(str(source_url or "").strip()).netloc.lower()
    if platform == "INSTAGRAM" or "instagram.com" in host:
        return "INSTAGRAM"
    if platform == "TIKTOK" or "tiktok.com" in host:
        return "TIKTOK"
    return ""


def _is_social_source(*, source_url: str, platform_type: str) -> bool:
    return bool(_social_platform(source_url=source_url, platform_type=platform_type))


def _social_external_uri_enabled(*, source_url: str, platform_type: str) -> bool:
    platform = _social_platform(source_url=source_url, platform_type=platform_type)
    return (platform == "INSTAGRAM" and bool(settings.social_external_uri_instagram_enabled)) or (
        platform == "TIKTOK" and bool(settings.social_external_uri_tiktok_enabled)
    )


def _classify_provider_failure(*, provider: str, stderr: str, returncode: int) -> BenchmarkSourceDownloaderError:
    text = stderr.lower()
    if _contains_any(
        text,
        (
            "accounts/login",
            "login page",
            "login_required",
            "authentication required",
            "not logged in",
            "challenge_required",
            "checkpoint_required",
            "checkpoint",
        ),
    ):
        return BenchmarkSourceAuthenticationError(
            (
                f"{provider} could not access the benchmark source because the platform session is not valid: "
                f"{stderr or returncode}"
            ),
            provider=provider,
            stderr=stderr,
        )
    if _contains_any(text, ("rate limit", "too many requests", "http error 429", " 429 ")):
        return BenchmarkSourceRateLimitedError(
            f"{provider} was rate limited while downloading benchmark source: {stderr or returncode}",
            provider=provider,
            stderr=stderr,
        )
    return BenchmarkSourceDownloaderError(
        f"{provider} failed to download benchmark source: {stderr or returncode}",
        provider=provider,
        stderr=stderr,
    )


def _contains_any(text: str, needles: tuple[str, ...]) -> bool:
    return any(needle in text for needle in needles)


def _cookies_file_for_platform(*, platform_type: str, source_url: str) -> str:
    platform = str(platform_type or "").strip().upper()
    host = urlparse(str(source_url or "").strip()).netloc.lower()
    if platform == "INSTAGRAM" or "instagram.com" in host:
        return str(settings.instagram_cookies_file or "").strip()
    if platform == "TIKTOK" or "tiktok.com" in host:
        return str(settings.tiktok_cookies_file or "").strip()
    return ""


def _cookie_file_attempts_for_platform(*, platform_type: str, source_url: str) -> list[str]:
    cookies_file = _cookies_file_for_platform(platform_type=platform_type, source_url=source_url)
    platform = str(platform_type or "").strip().upper()
    host = urlparse(str(source_url or "").strip()).netloc.lower()
    if platform == "TIKTOK" or "tiktok.com" in host:
        return [cookies_file, ""] if cookies_file else [""]
    return [cookies_file]


def _cookie_max_age_hours_for_platform(*, platform_type: str, source_url: str) -> float:
    platform = str(platform_type or "").strip().upper()
    host = urlparse(str(source_url or "").strip()).netloc.lower()
    if platform == "INSTAGRAM" or "instagram.com" in host:
        return float(settings.instagram_cookies_max_age_hours or 0.0)
    if platform == "TIKTOK" or "tiktok.com" in host:
        return float(settings.tiktok_cookies_max_age_hours or 0.0)
    return 0.0


def _validate_cookie_file_for_platform(
    *,
    platform_type: str,
    source_url: str,
    cookies_file: str | None = None,
) -> None:
    cookies_file = (
        _cookies_file_for_platform(platform_type=platform_type, source_url=source_url)
        if cookies_file is None
        else str(cookies_file or "").strip()
    )
    if not cookies_file:
        return
    path = Path(cookies_file).expanduser()
    if not path.is_file():
        raise BenchmarkSourceAuthenticationError(f"platform cookies file does not exist: {path}")
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        raise BenchmarkSourceAuthenticationError(f"platform cookies file is not readable: {path}") from exc
    if "instagram.com" in urlparse(source_url).netloc.lower() and "sessionid" not in text:
        raise BenchmarkSourceAuthenticationError(f"Instagram cookies file does not contain sessionid: {path}")
    max_age_hours = _cookie_max_age_hours_for_platform(platform_type=platform_type, source_url=source_url)
    if max_age_hours <= 0:
        return
    age_hours = (time.time() - path.stat().st_mtime) / 3600
    if age_hours > max_age_hours:
        raise BenchmarkSourceAuthenticationError(
            f"platform cookies file is stale: path={path} age_hours={age_hours:.1f} max_age_hours={max_age_hours:.1f}"
        )


def _source_work_dir(*, project_id: str, benchmark_submission_id: str) -> Path:
    safe_project_id = _safe_path_part(project_id or "project")
    safe_submission_id = _safe_path_part(benchmark_submission_id or "submission")
    return Path(settings.temp_dir) / "benchmark_sources" / safe_project_id / safe_submission_id


def _safe_path_part(value: str) -> str:
    sanitized = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in str(value or "").strip())
    return sanitized[:80] or "unknown"


def _find_downloaded_video(work_dir: Path) -> Path | None:
    candidates: list[Path] = []
    for extension in ("*.mp4", "*.mov", "*.m4v", "*.webm", "*.mkv"):
        candidates.extend(path for path in work_dir.rglob(extension) if path.is_file())
    if not candidates:
        return None
    candidates.sort(key=lambda path: path.stat().st_size, reverse=True)
    return candidates[0]


def _probe_direct_video_duration_sec(source_url: str) -> float:
    return _duration_from_metadata(_probe_direct_video_metadata(source_url))


def _validate_single_content_url(source_url: str, *, platform_type: str) -> None:
    platform = str(platform_type or "").strip().upper()
    parsed = urlparse(source_url)
    if platform == "FIXTURE":
        return
    if platform == "YOUTUBE" and not _has_youtube_video_id(parsed):
        raise BenchmarkSourceUnsupportedUrlError("benchmark_source_invalid_url_type: expected a single YouTube video URL")
    if platform == "INSTAGRAM" and not _has_instagram_content_id(parsed):
        raise BenchmarkSourceUnsupportedUrlError("benchmark_source_invalid_url_type: expected a single Instagram post or reel URL")
    if platform == "TIKTOK" and not _has_tiktok_content_id(parsed):
        raise BenchmarkSourceUnsupportedUrlError("benchmark_source_invalid_url_type: expected a single TikTok video URL")


def _has_youtube_video_id(parsed) -> bool:
    host = (parsed.netloc or "").lower()
    segments = _path_segments(parsed.path)
    if not _host_matches(host, "youtube.com") and not _host_matches(host, "youtu.be"):
        return False
    if _host_matches(host, "youtu.be"):
        return bool(segments and segments[0] and not segments[0].startswith("@"))
    if not segments:
        return False
    first = segments[0].lower()
    if first.startswith("@") or first in {"channel", "c", "user", "playlist", "results", "feed"}:
        return False
    if first == "watch":
        return _query_param(parsed.query, "v") != ""
    if first in {"shorts", "live", "embed", "v"}:
        return len(segments) >= 2 and bool(segments[1]) and not segments[1].startswith("@")
    return False


def _has_instagram_content_id(parsed) -> bool:
    host = (parsed.netloc or "").lower()
    if not _host_matches(host, "instagram.com"):
        return False
    segments = _path_segments(parsed.path)
    return len(segments) >= 2 and segments[0].lower() in {"reel", "reels", "p", "tv"} and bool(segments[1])


def _has_tiktok_content_id(parsed) -> bool:
    host = (parsed.netloc or "").lower()
    if not _host_matches(host, "tiktok.com"):
        return False
    segments = _path_segments(parsed.path)
    if not segments:
        return False
    if host in {"vm.tiktok.com", "vt.tiktok.com"}:
        return bool(segments[0])
    if len(segments) >= 3 and segments[0].startswith("@") and segments[1].lower() == "video":
        return bool(segments[2])
    return len(segments) >= 2 and segments[0].lower() == "t" and bool(segments[1])


def _host_matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith(f".{domain}")


def _path_segments(path: str) -> list[str]:
    return [segment.strip() for segment in str(path or "").split("/") if segment.strip()]


def _query_param(query: str, key: str) -> str:
    for part in str(query or "").split("&"):
        name, separator, value = part.partition("=")
        if separator and name == key:
            return value.strip()
    return ""


def _probe_direct_video_metadata(source_url: str, *, project_id: str = "", benchmark_submission_id: str = "") -> dict[str, object]:
    if _is_youtube_source(source_url=source_url, platform_type=""):
        video_id = _youtube_video_id_from_url(source_url)
        try:
            duration_sec = fetch_youtube_video_duration(video_id=video_id, project_id=project_id, benchmark_submission_id=benchmark_submission_id)
        except YouTubeDataApiError as exc:
            raise BenchmarkSourceMaterializationError(
                f"youtube data api duration lookup failed: {exc.category}"
            ) from None
        return {"duration": float(duration_sec)}

    command = [
        "yt-dlp",
        "--dump-single-json",
        "--no-playlist",
        "--skip-download",
        source_url,
    ]
    try:
        result = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=float(settings.benchmark_source_duration_probe_timeout_seconds),
        )
    except FileNotFoundError as exc:
        raise BenchmarkSourceMaterializationError("yt-dlp is required to verify benchmark video duration") from exc
    except subprocess.TimeoutExpired as exc:
        raise BenchmarkSourceProbeTimeoutError("yt-dlp timed out while verifying benchmark video duration") from exc
    except subprocess.CalledProcessError as exc:
        stderr = " ".join(str(exc.stderr or "").split())
        raise BenchmarkSourceMaterializationError(
            f"yt-dlp failed to verify benchmark video duration: {stderr or exc.returncode}"
        ) from exc
    try:
        payload = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise BenchmarkSourceMaterializationError("yt-dlp returned invalid video metadata JSON") from exc
    return payload


def _youtube_video_id_from_url(source_url: str) -> str:
    parsed = urlparse(str(source_url or "").strip())
    host = (parsed.netloc or "").lower()
    segments = _path_segments(parsed.path)
    if _host_matches(host, "youtu.be"):
        return segments[0] if segments else ""
    if not _host_matches(host, "youtube.com") or not segments:
        return ""
    first = segments[0].lower()
    if first == "watch":
        return _query_param(parsed.query, "v")
    if first in {"shorts", "live", "embed", "v"} and len(segments) >= 2:
        return segments[1]
    return ""


def _duration_from_metadata(payload: dict[str, object]) -> float:
    duration_sec = _positive_float(payload.get("duration"))
    if duration_sec is None:
        raise BenchmarkSourceMaterializationError("benchmark video duration could not be verified")
    return duration_sec


def _thumbnail_url_from_metadata(payload: dict[str, object]) -> str:
    direct = str(payload.get("thumbnail") or "").strip()
    if direct:
        return direct
    thumbnails = payload.get("thumbnails")
    if not isinstance(thumbnails, list):
        return ""
    candidates: list[tuple[int, str]] = []
    for item in thumbnails:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        width = int(_positive_float(item.get("width")) or 0)
        height = int(_positive_float(item.get("height")) or 0)
        candidates.append((width * height, url))
    if not candidates:
        return ""
    candidates.sort(reverse=True)
    return candidates[0][1]


def _probe_local_video_duration_sec(path: Path) -> float:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(path),
    ]
    try:
        result = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=float(settings.benchmark_source_duration_probe_timeout_seconds),
        )
    except FileNotFoundError as exc:
        raise BenchmarkSourceMaterializationError("ffprobe is required to verify benchmark video duration") from exc
    except subprocess.TimeoutExpired as exc:
        raise BenchmarkSourceProbeTimeoutError("ffprobe timed out while verifying benchmark video duration") from exc
    except subprocess.CalledProcessError as exc:
        stderr = " ".join(str(exc.stderr or "").split())
        raise BenchmarkSourceMaterializationError(
            f"ffprobe failed to verify benchmark video duration: {stderr or exc.returncode}"
        ) from exc
    try:
        payload = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise BenchmarkSourceMaterializationError("ffprobe returned invalid video metadata JSON") from exc
    duration_sec = _positive_float((payload.get("format") or {}).get("duration"))
    if duration_sec is None:
        raise BenchmarkSourceMaterializationError("benchmark video duration could not be verified")
    return duration_sec


def _validate_video_duration(duration_sec: float) -> None:
    max_duration_sec = float(settings.benchmark_source_max_duration_seconds or 180.0)
    if max_duration_sec <= 0:
        return
    tolerance_sec = max(0.0, float(settings.benchmark_source_duration_limit_tolerance_seconds or 0.0))
    if float(duration_sec) > max_duration_sec + tolerance_sec:
        _LOGGER.warning(
            "benchmark source duration exceeded: duration_sec=%.3f max_duration_sec=%.3f tolerance_sec=%.3f",
            float(duration_sec),
            max_duration_sec,
            tolerance_sec,
        )
        raise BenchmarkSourceDurationExceededError(
            duration_sec=float(duration_sec),
            max_duration_sec=max_duration_sec,
        )


def _positive_float(value: object) -> float | None:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    return numeric if numeric > 0 else None


def _guess_video_mime_type(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(str(path))
    if guessed and guessed.startswith("video/"):
        return guessed
    return "video/mp4"
