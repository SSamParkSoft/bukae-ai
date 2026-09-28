from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote, unquote, urlparse

import requests

from src.platform.benchmark.apify_instagram_source import BenchmarkSourceProviderResponseError
from src.platform.benchmark.source_materializer import normalize_duration_sec
from src.utils.settings import settings


@dataclass(frozen=True)
class TrustedExternalVideoUri:
    platform: str
    uri: str
    selected_field: str
    kvs_store_id: str = ""
    kvs_record_key: str = ""
    duration_seconds: float = 0.0
    mime_type: str = "video/mp4"


def parse_tiktok_kvs_download_addr(value: object) -> tuple[str, str] | None:
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    if parsed.scheme != "https" or parsed.netloc != "api.apify.com" or parsed.username or parsed.password or parsed.port or parsed.query or parsed.fragment:
        return None
    parts = parsed.path.split("/")
    if len(parts) != 6 or parts[:3] != ["", "v2", "key-value-stores"] or parts[4] != "records":
        return None
    store_id, record_key = parts[3], unquote(parts[5])
    if not store_id.isalnum() or not record_key or not record_key.endswith(".mp4") or "/" in record_key or "\\" in record_key or ".." in record_key or any(ord(char) < 32 for char in record_key):
        return None
    return store_id, record_key


def cleanup_tiktok_kvs_record(*, store_id: str, record_key: str, token: str) -> None:
    endpoint = "https://api.apify.com/v2/key-value-stores/%s/records/%s" % (quote(store_id, safe=""), quote(record_key, safe=""))
    try:
        response = requests.delete(endpoint, headers={"Authorization": "Bearer " + token}, timeout=float(settings.apify_kvs_cleanup_timeout_seconds))
        if response.status_code == 404 or 200 <= response.status_code < 300:
            return
    except requests.RequestException:
        return


def resolve_apify_external_video_uri(*, platform_type: str, source_url: str) -> TrustedExternalVideoUri:
    platform = str(platform_type).upper()
    token = str(settings.apify_token or "").strip()
    if not token:
        raise BenchmarkSourceProviderResponseError("Apify token is not configured", provider="apify")
    params = {"maxItems": "1", "clean": "true"}
    if platform == "INSTAGRAM":
        params["maxTotalChargeUsd"] = str(float(settings.apify_instagram_max_total_charge_usd or 0.05))
        actor_id = str(settings.apify_instagram_actor_id)
        payload = {"username": [source_url], "resultsLimit": 1,
                   "includeTranscript": bool(settings.apify_instagram_include_transcript),
                   "includeSharesCount": False, "includeDownloadedVideo": False}
        timeout = float(settings.apify_instagram_timeout_seconds)
    elif platform == "TIKTOK":
        actor_id = str(settings.apify_tiktok_actor_id)
        payload = {"postURLs": [source_url], "resultsPerPage": 1,
                   "scrapeRelatedVideos": False, "shouldDownloadVideos": True,
                   "shouldDownloadCovers": False, "shouldDownloadSlideshowImages": False,
                   "shouldDownloadAvatars": False, "shouldDownloadMusicCovers": False,
                   "downloadSubtitlesOptions": "NEVER_DOWNLOAD_SUBTITLES", "commentsPerPost": 0,
                   "topLevelCommentsPerPost": 0, "maxRepliesPerComment": 0}
        timeout = float(settings.apify_tiktok_timeout_seconds)
    else:
        raise BenchmarkSourceProviderResponseError("unsupported social platform", provider="apify")
    endpoint = "https://api.apify.com/v2/acts/%s/run-sync-get-dataset-items" % actor_id.replace("/", "~")
    try:
        response = requests.post(endpoint, params=params, json=payload, headers={"Content-Type": "application/json", "Authorization": "Bearer " + token}, timeout=timeout)
        response.raise_for_status()
        item = response.json()[0]
    except (requests.RequestException, ValueError, IndexError, TypeError) as exc:
        raise BenchmarkSourceProviderResponseError("Apify social URI resolution failed", provider="apify") from exc
    if platform == "INSTAGRAM":
        value, field = item.get("videoUrl"), "videoUrl"
        kvs = None
        raw_duration = item.get("videoDuration")
    else:
        meta = item.get("videoMeta") if isinstance(item.get("videoMeta"), dict) else {}
        value, field = meta.get("downloadAddr"), "videoMeta.downloadAddr"
        raw_duration = meta.get("duration")
        kvs = parse_tiktok_kvs_download_addr(value)
        if kvs is None:
            urls = item.get("mediaUrls")
            value, field = (urls[0], "mediaUrls[0]") if isinstance(urls, list) and urls else (None, "mediaUrls[0]")
    if not isinstance(value, str) or not value.strip():
        raise BenchmarkSourceProviderResponseError("Apify social response has no trusted video URI", provider="apify")
    parsed = urlparse(value.strip())
    if parsed.scheme != "https" or not parsed.netloc:
        raise BenchmarkSourceProviderResponseError("Apify social video URI must be HTTPS", provider="apify")
    if isinstance(raw_duration, bool) or not isinstance(raw_duration, (int, float)):
        raise BenchmarkSourceProviderResponseError("Apify social duration is invalid", provider="apify")
    try:
        duration_seconds = float(normalize_duration_sec(raw_duration))
    except Exception as exc:
        raise BenchmarkSourceProviderResponseError("Apify social duration is invalid", provider="apify") from exc
    return TrustedExternalVideoUri(platform=platform, uri=value.strip(), selected_field=field,
                                   kvs_store_id=kvs[0] if kvs else "", kvs_record_key=kvs[1] if kvs else "",
                                   duration_seconds=duration_seconds)
