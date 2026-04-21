from __future__ import annotations

import http.cookiejar
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin

import requests

from src.utils.settings import settings
from src.utils.runtime_logger import logger


@dataclass(frozen=True)
class ThumbnailCandidate:
    source: str
    url: str = ""
    local_path: str = ""
    priority: int = 100
    platform: str = ""
    origin: str = ""
    width: int = 0
    height: int = 0
    content_type: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def thumbnail_candidates_to_dicts(candidates: list[ThumbnailCandidate]) -> list[dict[str, Any]]:
    return [candidate.to_dict() for candidate in candidates]


def thumbnail_candidates_from_dicts(raw_candidates: list[dict[str, Any]] | None) -> list[ThumbnailCandidate]:
    candidates: list[ThumbnailCandidate] = []
    for raw in raw_candidates or []:
        if not isinstance(raw, dict):
            continue
        source = str(raw.get("source") or "").strip()
        url = str(raw.get("url") or "").strip()
        local_path = str(raw.get("local_path") or "").strip()
        if not source or (not url and not local_path):
            continue
        candidates.append(
            ThumbnailCandidate(
                source=source,
                url=url,
                local_path=local_path,
                priority=_safe_int(raw.get("priority"), 100),
                platform=str(raw.get("platform") or "").strip(),
                origin=str(raw.get("origin") or "").strip(),
                width=_safe_int(raw.get("width"), 0),
                height=_safe_int(raw.get("height"), 0),
                content_type=str(raw.get("content_type") or "").strip(),
            )
        )
    return _dedupe_and_sort_candidates(candidates)


def resolve_thumbnail_candidates(
    *,
    source_url: str,
    platform: str,
    metadata: dict[str, Any],
    work_dir: str,
) -> list[dict[str, Any]]:
    candidates: list[ThumbnailCandidate] = []
    candidates.extend(extract_ytdlp_thumbnail_candidates(metadata, platform=platform))
    native_candidate = fetch_thumbnail_with_ytdlp(source_url, output_dir=work_dir, platform=platform)
    if native_candidate:
        candidates.append(native_candidate)
    candidates.extend(extract_gallery_dl_thumbnail_candidates(source_url, platform=platform))
    candidates.extend(extract_page_meta_image_candidates(source_url, platform=platform))
    return thumbnail_candidates_to_dicts(_dedupe_and_sort_candidates(candidates))


def extract_ytdlp_thumbnail_candidates(metadata: dict[str, Any], *, platform: str) -> list[ThumbnailCandidate]:
    candidates: list[ThumbnailCandidate] = []
    direct_url = str(metadata.get("thumbnail") or "").strip()
    if direct_url:
        candidates.append(
            ThumbnailCandidate(
                source="ytdlp_thumbnail",
                url=direct_url,
                priority=10,
                platform=platform,
                origin="metadata.thumbnail",
            )
        )

    for index, item in enumerate(metadata.get("thumbnails") or []):
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        width = _safe_int(item.get("width"), 0)
        height = _safe_int(item.get("height"), 0)
        preference = _safe_int(item.get("preference"), 0)
        # Higher quality thumbnails should be tried earlier, but direct
        # metadata.thumbnail remains the fastest and least surprising path.
        quality_rank = min(35, max(0, 35 - preference))
        area_rank = 0 if width * height >= 720 * 720 else 8 if width * height >= 320 * 320 else 14
        extension_rank = _extension_rank(url)
        candidates.append(
            ThumbnailCandidate(
                source="ytdlp_thumbnails",
                url=url,
                priority=20 + quality_rank + area_rank + extension_rank,
                platform=platform,
                origin=f"metadata.thumbnails[{index}]",
                width=width,
                height=height,
            )
        )
    return _dedupe_and_sort_candidates(candidates)


def fetch_thumbnail_with_ytdlp(
    source_url: str,
    *,
    output_dir: str,
    platform: str,
) -> ThumbnailCandidate | None:
    os.makedirs(output_dir, exist_ok=True)
    node_path = shutil.which("node")
    output_template = os.path.join(output_dir, "ytdlp_thumbnail_%(id)s.%(ext)s")
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--skip-download",
        "--write-thumbnail",
        "--write-all-thumbnails",
        "--convert-thumbnails",
        "jpg",
        "--no-warnings",
        "--no-playlist",
        "--output",
        output_template,
    ]
    cookies_file = _resolve_cookies_file(platform)
    if cookies_file:
        cmd.extend(["--cookies", cookies_file])
    if platform == "YouTube" and node_path:
        cmd.extend([
            "--js-runtimes",
            f"node:{node_path}",
            "--remote-components",
            "ejs:github",
        ])
    cmd.append(source_url)

    before = _image_files(output_dir)
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        logger.warning(f"[{platform}] yt-dlp native thumbnail extraction skipped: {exc}")
        return None

    if result.returncode != 0:
        combined_output = "\n".join(part for part in (result.stdout, result.stderr) if part).strip()
        logger.warning(
            f"[{platform}] yt-dlp native thumbnail extraction failed "
            f"(returncode={result.returncode}): {combined_output[-240:] if combined_output else 'no output'}"
        )
        return None

    after = _image_files(output_dir)
    new_files = [path for path in after if path not in before]
    candidates = new_files or after
    if not candidates:
        return None
    local_path = max(candidates, key=lambda path: (os.path.getsize(path), os.path.getmtime(path)))
    return ThumbnailCandidate(
        source="ytdlp_written_thumbnail",
        local_path=local_path,
        priority=45,
        platform=platform,
        origin="yt-dlp --write-thumbnail",
        content_type="image/jpeg",
    )


def extract_gallery_dl_thumbnail_candidates(source_url: str, *, platform: str) -> list[ThumbnailCandidate]:
    if str(platform or "").lower() not in {"instagram", "tiktok"}:
        return []
    if not shutil.which("gallery-dl"):
        logger.warning(f"[{platform}] gallery-dl metadata thumbnail extraction skipped: command not found")
        return []

    cmd = ["gallery-dl", "--dump-json", source_url]
    cookies_file = _resolve_cookies_file(platform)
    if cookies_file:
        cmd.extend(["--cookies", cookies_file])
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        logger.warning(f"[{platform}] gallery-dl metadata thumbnail extraction skipped: {exc}")
        return []

    if result.returncode != 0:
        combined_output = "\n".join(part for part in (result.stdout, result.stderr) if part).strip()
        logger.warning(
            f"[{platform}] gallery-dl metadata thumbnail extraction failed "
            f"(returncode={result.returncode}): {combined_output[-240:] if combined_output else 'no output'}"
        )
        return []

    urls: list[str] = []
    for line in str(result.stdout or "").splitlines():
        text = line.strip()
        if not text:
            continue
        urls.extend(_find_image_urls_in_text(text))

    candidates = [
        ThumbnailCandidate(
            source="gallery_dl_metadata",
            url=url,
            priority=52 + index,
            platform=platform,
            origin="gallery-dl --dump-json",
        )
        for index, url in enumerate(_dedupe_urls(urls))
    ]
    return _dedupe_and_sort_candidates(candidates)


def extract_page_meta_image_candidates(source_url: str, *, platform: str) -> list[ThumbnailCandidate]:
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    })
    cookies_file = _resolve_cookies_file(platform)
    if cookies_file:
        try:
            jar = http.cookiejar.MozillaCookieJar(cookies_file)
            jar.load(ignore_discard=True, ignore_expires=True)
            session.cookies.update(jar)
        except Exception as exc:
            logger.warning(f"[{platform}] page meta cookie load failed; continuing anonymous: {exc}")

    try:
        response = session.get(source_url, timeout=12, allow_redirects=True)
        response.raise_for_status()
    except requests.RequestException as exc:
        logger.warning(f"[{platform}] page meta image extraction skipped: {exc}")
        return []

    parser = _MetaImageParser(base_url=response.url or source_url)
    parser.feed(response.text or "")
    candidates: list[ThumbnailCandidate] = []
    for index, url in enumerate(parser.image_urls):
        candidates.append(
            ThumbnailCandidate(
                source="opengraph_image",
                url=url,
                priority=60 + index,
                platform=platform,
                origin="html meta image",
            )
        )
    return _dedupe_and_sort_candidates(candidates)


def _resolve_cookies_file(platform: str) -> str:
    normalized = str(platform or "").lower()
    candidates = []
    if normalized == "youtube":
        candidates.extend([settings.youtube_cookies_file, os.environ.get("YOUTUBE_COOKIES_FILE")])
    elif normalized == "instagram":
        candidates.extend([
            settings.instagram_cookies_file,
            os.environ.get("INSTAGRAM_COOKIES_FILE"),
            os.environ.get("GALLERY_DL_COOKIES_FILE"),
        ])
    elif normalized == "tiktok":
        candidates.extend([
            settings.tiktok_cookies_file,
            os.environ.get("TIKTOK_COOKIES_FILE"),
            os.environ.get("GALLERY_DL_COOKIES_FILE"),
        ])
    for candidate in candidates:
        path = str(candidate or "").strip()
        if path and os.path.exists(path):
            return path
    return ""


def _dedupe_and_sort_candidates(candidates: list[ThumbnailCandidate]) -> list[ThumbnailCandidate]:
    seen: set[str] = set()
    unique: list[ThumbnailCandidate] = []
    for candidate in sorted(candidates, key=lambda item: item.priority):
        key = candidate.local_path or candidate.url
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(candidate)
    return unique


def _image_files(directory: str) -> set[str]:
    image_paths: set[str] = set()
    if not os.path.isdir(directory):
        return image_paths
    for root, _, files in os.walk(directory):
        for filename in files:
            if filename.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                image_paths.add(os.path.join(root, filename))
    return image_paths


def _extension_rank(url: str) -> int:
    lowered = str(url or "").lower()
    if re.search(r"\.(jpe?g|png)(\?|$)", lowered):
        return 0
    if re.search(r"\.webp(\?|$)", lowered):
        return 2
    return 4


def _find_image_urls_in_text(text: str) -> list[str]:
    urls = re.findall(r"https?://[^\s\"'<>]+", text)
    return [
        url.rstrip(",)]}")
        for url in urls
        if re.search(r"\.(jpe?g|png|webp)(\?|$)", url.lower())
    ]


def _dedupe_urls(urls: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for url in urls:
        normalized = str(url or "").strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return result


def _safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class _MetaImageParser(HTMLParser):
    def __init__(self, *, base_url: str):
        super().__init__()
        self.base_url = base_url
        self.image_urls: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_map = {str(key).lower(): str(value or "").strip() for key, value in attrs}
        if tag.lower() == "meta":
            name = attrs_map.get("property") or attrs_map.get("name")
            content = attrs_map.get("content")
            if name in {"og:image", "og:image:secure_url", "twitter:image", "twitter:image:src"} and content:
                self._add(content)
        if tag.lower() == "link":
            rel = attrs_map.get("rel")
            href = attrs_map.get("href")
            if rel == "image_src" and href:
                self._add(href)

    def _add(self, raw_url: str) -> None:
        url = urljoin(self.base_url, raw_url)
        if url and url not in self.image_urls:
            self.image_urls.append(url)
