from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import urlparse

import requests

from src.platform.benchmark.source_materializer import (
    BenchmarkSourceAccessRestrictedError,
    BenchmarkSourceDownloadTimeoutError,
    BenchmarkSourceDownloaderError,
    BenchmarkSourceRateLimitedError,
)
from src.platform.reference_intelligence.source_metadata import collect_source_metadata
from src.utils.runtime_logger import logger
from src.utils.settings import settings


class BenchmarkSourceProviderBillingError(BenchmarkSourceDownloaderError):
    pass


class BenchmarkSourceProviderAuthenticationError(BenchmarkSourceDownloaderError):
    pass


class BenchmarkSourceProviderResponseError(BenchmarkSourceDownloaderError):
    pass


def raise_for_apify_item_error(item: dict) -> None:
    error = item.get("error")
    if not error:
        return
    if isinstance(error, str) and error.strip().lower() == "restricted_page":
        description = item.get("errorDescription")
        raise BenchmarkSourceAccessRestrictedError(
            age_restricted=isinstance(description, str)
            and "this content is age-restricted" in description.lower(),
        )
    raise BenchmarkSourceProviderResponseError("Apify source item returned an error", provider="apify")


def download_instagram_source_with_apify(
    *,
    source_url: str,
    output_dir: Path,
    project_id: str,
    benchmark_submission_id: str,
    source_metadata_out: dict | None = None,
) -> Path:
    started_at = time.perf_counter()
    token = str(settings.apify_token or "").strip()
    if not token:
        raise BenchmarkSourceProviderAuthenticationError(
            "Apify token is not configured for Instagram benchmark source provider",
            provider="apify",
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    actor_id = str(settings.apify_instagram_actor_id or "apify/instagram-reel-scraper").strip()
    items = _run_instagram_actor(source_url=source_url, actor_id=actor_id, token=token)
    item = _select_single_item(items)
    if source_metadata_out is not None:
        source_metadata_out["sourceMetadata"] = collect_source_metadata("INSTAGRAM", item)
        source_metadata_out["sourceText"] = item.get("caption") if isinstance(item.get("caption"), str) else None
    raise_for_apify_item_error(item)
    selected_field, selected_url = _select_video_url(item)
    local_path = _download_video_url(
        video_url=selected_url,
        output_dir=output_dir,
        timeout_seconds=float(settings.apify_instagram_download_timeout_seconds or 180.0),
    )
    elapsed_ms = int((time.perf_counter() - started_at) * 1000)
    logger.info(
        "[ApifyInstagramSource] source resolved "
        f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
        f"actor_id={actor_id} items={len(items)} selected_url_field={selected_field} "
        f"short_code={str(item.get('shortCode') or '')[:80]} "
        f"owner_username={str(item.get('ownerUsername') or '')[:80]} "
        f"video_duration={item.get('videoDuration')} "
        f"download_size_bytes={local_path.stat().st_size if local_path.exists() else 0} "
        f"elapsed_ms={elapsed_ms}"
    )
    return local_path


def _run_instagram_actor(*, source_url: str, actor_id: str, token: str) -> list[dict]:
    encoded_actor_id = actor_id.replace("/", "~")
    endpoint = f"https://api.apify.com/v2/acts/{encoded_actor_id}/run-sync-get-dataset-items"
    params = {
        "token": token,
        "maxItems": "1",
        "maxTotalChargeUsd": str(float(settings.apify_instagram_max_total_charge_usd or 0.05)),
        "clean": "true",
    }
    payload = {
        "username": [source_url],
        "resultsLimit": 1,
        "includeTranscript": bool(settings.apify_instagram_include_transcript),
        "includeSharesCount": False,
        "includeDownloadedVideo": bool(settings.apify_instagram_include_downloaded_video),
    }
    try:
        response = requests.post(
            endpoint,
            params=params,
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=float(settings.apify_instagram_timeout_seconds or 120.0),
        )
    except requests.Timeout as exc:
        raise BenchmarkSourceDownloadTimeoutError(
            "Apify timed out while resolving Instagram benchmark source",
            provider="apify",
        ) from exc
    except requests.RequestException as exc:
        raise BenchmarkSourceDownloaderError(
            f"Apify request failed while resolving Instagram benchmark source: {type(exc).__name__}",
            provider="apify",
        ) from exc

    if response.status_code in {401, 403}:
        raise BenchmarkSourceProviderAuthenticationError(
            f"Apify authentication failed while resolving Instagram benchmark source: status={response.status_code}",
            provider="apify",
            stderr=_safe_apify_error(response),
        )
    if response.status_code == 402:
        raise BenchmarkSourceProviderBillingError(
            "Apify billing or payment authorization is required for Instagram benchmark source provider",
            provider="apify",
            stderr=_safe_apify_error(response),
        )
    if response.status_code == 429:
        raise BenchmarkSourceRateLimitedError(
            "Apify rate limited Instagram benchmark source provider",
            provider="apify",
            stderr=_safe_apify_error(response),
        )
    if response.status_code >= 400:
        raise BenchmarkSourceDownloaderError(
            f"Apify failed to resolve Instagram benchmark source: status={response.status_code}",
            provider="apify",
            stderr=_safe_apify_error(response),
        )

    try:
        payload_json = response.json()
    except ValueError as exc:
        raise BenchmarkSourceProviderResponseError(
            "Apify returned invalid JSON for Instagram benchmark source provider",
            provider="apify",
        ) from exc
    if not isinstance(payload_json, list):
        raise BenchmarkSourceProviderResponseError(
            "Apify returned an unexpected Instagram benchmark source response shape",
            provider="apify",
        )
    return [item for item in payload_json if isinstance(item, dict)]


def _select_single_item(items: list[dict]) -> dict:
    if not items:
        raise BenchmarkSourceProviderResponseError(
            "Apify returned no Instagram benchmark source items",
            provider="apify",
        )
    return items[0]


def _select_video_url(item: dict) -> tuple[str, str]:
    for key in ("downloadedVideo", "videoUrl"):
        value = str(item.get(key) or "").strip()
        if not value:
            continue
        parsed = urlparse(value)
        if parsed.scheme.lower() in {"http", "https"} and parsed.netloc:
            return key, value
    raise BenchmarkSourceProviderResponseError(
        "Apify Instagram benchmark source item did not include a downloadable video URL",
        provider="apify",
    )


def _download_video_url(*, video_url: str, output_dir: Path, timeout_seconds: float) -> Path:
    target = output_dir / "source.mp4"
    partial = output_dir / "source.mp4.part"
    if partial.exists():
        partial.unlink(missing_ok=True)
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/125.0.0.0 Safari/537.36"
        )
    }
    try:
        with requests.get(
            video_url,
            stream=True,
            allow_redirects=True,
            headers=headers,
            timeout=(10, timeout_seconds),
        ) as response:
            if response.status_code == 429:
                raise BenchmarkSourceRateLimitedError(
                    "Apify Instagram video URL was rate limited during download",
                    provider="apify",
                )
            if response.status_code >= 400:
                raise BenchmarkSourceDownloaderError(
                    f"Apify Instagram video URL download failed: status={response.status_code}",
                    provider="apify",
                )
            with partial.open("wb") as file:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        file.write(chunk)
    except requests.Timeout as exc:
        partial.unlink(missing_ok=True)
        raise BenchmarkSourceDownloadTimeoutError(
            "Apify Instagram video URL timed out while downloading benchmark source",
            provider="apify",
        ) from exc
    except requests.RequestException as exc:
        partial.unlink(missing_ok=True)
        raise BenchmarkSourceDownloaderError(
            f"Apify Instagram video URL request failed: {type(exc).__name__}",
            provider="apify",
        ) from exc
    except Exception:
        partial.unlink(missing_ok=True)
        raise

    if not partial.is_file() or partial.stat().st_size <= 0:
        partial.unlink(missing_ok=True)
        raise BenchmarkSourceDownloaderError(
            "Apify Instagram video URL download produced an empty file",
            provider="apify",
        )
    partial.replace(target)
    return target


def _safe_apify_error(response: requests.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            error_type = str(error.get("type") or "").strip()
            message = str(error.get("message") or "").strip()
            return " ".join(part for part in (error_type, message) if part)[:300]
    return str(response.text or "")[:300]
