"""
downloader.py

비디오 다운로드 유틸리티입니다.
플랫폼별로 최적화된 도구를 선택하여 최고 품질(1080p 이하 제한)의 영상을 로컬에 다운로드합니다.

[플랫폼별 다운로드 전략]
- Instagram / TikTok  → gallery-dl (subprocess 방식)
  · yt-dlp 대비 소셜 미디어 원본 화질 보존이 안정적
  · 비로그인 공개 콘텐츠 다운로드 지원
  · 쿠키 파일 연동 시 접근 제한 우회 가능
- YouTube (일반 플랫폼) → yt-dlp
  · 유튜브 숏츠/일반 영상 최고화질 다운로드에 최적
"""
import os
import subprocess
import shutil
import sys
import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from src.pipeline.thumbnail_resolver import (
    extract_ytdlp_thumbnail_candidates,
    resolve_thumbnail_candidates,
    thumbnail_candidates_to_dicts,
)
from src.utils.settings import settings
from src.utils.runtime_logger import logger


class DownloadAuthenticationRequiredError(RuntimeError):
    """Raised when a platform requires authenticated cookies to proceed."""


@dataclass
class SourceDownloadResult:
    source_url: str
    platform_type: str
    local_video_path: str
    title: str = ""
    description: str = ""
    uploader: str = ""
    uploader_id: str = ""
    duration_sec: float | None = None
    thumbnail_url: str = ""
    thumbnail_candidates: list[dict[str, Any]] = field(default_factory=list)
    like_count: int | None = None
    comment_count: int | None = None
    view_count: int | None = None
    extractor: str = ""
    auth_mode: str = "anonymous"
    raw_metadata_keys: list[str] = field(default_factory=list)

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "source_url": self.source_url,
            "platform_type": self.platform_type,
            "title": self.title,
            "description": self.description,
            "uploader": self.uploader,
            "uploader_id": self.uploader_id,
            "duration_sec": self.duration_sec,
            "thumbnail_url": self.thumbnail_url,
            "thumbnail_candidates": [
                {key: value for key, value in candidate.items() if key != "local_path"}
                for candidate in self.thumbnail_candidates
                if isinstance(candidate, dict)
            ],
            "like_count": self.like_count,
            "comment_count": self.comment_count,
            "view_count": self.view_count,
            "extractor": self.extractor,
            "auth_mode": self.auth_mode,
            "raw_metadata_keys": self.raw_metadata_keys,
        }


YTDLP_SAFE_YOUTUBE_FORMAT = (
    "best[height<=1080][ext=mp4]/"
    "best[ext=mp4]/"
    "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/"
    "best"
)


def _resolve_gallery_dl_cookies_file(platform: str) -> str | None:
    cookies_file = (
        getattr(settings, f"{platform.lower()}_cookies_file", None)
        or os.environ.get(f"{platform.upper()}_COOKIES_FILE")
        or os.environ.get("GALLERY_DL_COOKIES_FILE")
    )
    if cookies_file and not os.path.exists(cookies_file):
        logger.warning(f"⚠️ [{platform}] gallery-dl 쿠키 파일 경로가 설정됐지만 파일이 없습니다: {cookies_file}")
    if cookies_file and os.path.exists(cookies_file):
        return cookies_file
    return None


def _resolve_youtube_cookies_file() -> str | None:
    cookies_file = (
        getattr(settings, "youtube_cookies_file", None)
        or os.environ.get("YOUTUBE_COOKIES_FILE")
    )
    if cookies_file and os.path.exists(cookies_file):
        return cookies_file
    return None


def _resolve_metadata_cookies_file(platform: str) -> str | None:
    if platform == "YouTube":
        return _resolve_youtube_cookies_file()
    return _resolve_gallery_dl_cookies_file(platform)


def _is_authentication_block_error(message: str) -> bool:
    lowered = str(message or "").lower()
    needles = (
        "sign in to confirm you're not a bot",
        "sign in to confirm you’re not a bot",
        "use --cookies-from-browser",
        "use --cookies for the authentication",
        "authentication required",
        "login required",
        "the page needs to be reloaded",
        "redirect to login page",
        "/accounts/login",
    )
    return any(needle in lowered for needle in needles)


def _discover_downloaded_gallery_file(output_dir: str, base_name: str, stdout: str) -> str | None:
    output_lines = stdout.strip().split("\n") if stdout else []
    for line in reversed(output_lines):
        candidate = line.strip()
        if not candidate or candidate.startswith("#"):
            continue
        if os.path.exists(candidate) and candidate.lower().endswith((".mp4", ".mov", ".mkv", ".webm", ".m4v")):
            return candidate

    possible_files: list[str] = []
    for root, _, files in os.walk(output_dir):
        for file in files:
            if file.startswith(base_name) and file.lower().endswith((".mp4", ".mov", ".mkv", ".webm", ".m4v")):
                possible_files.append(os.path.join(root, file))
    if not possible_files:
        return None
    return max(possible_files, key=os.path.getsize)


def _platform_for_url(url: str) -> str:
    domain = urlparse(url).netloc.lower()
    if "instagram.com" in domain:
        return "Instagram"
    if "tiktok.com" in domain:
        return "TikTok"
    return "YouTube"


def _best_thumbnail_url(metadata: dict[str, Any]) -> str:
    candidates = extract_ytdlp_thumbnail_candidates(metadata, platform="")
    if not candidates:
        return ""
    return candidates[0].url


def _optional_int(value: Any) -> int | None:
    try:
        if value is None:
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def _optional_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _build_ytdlp_metadata_command(url: str, platform: str) -> list[str]:
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--dump-single-json",
        "--skip-download",
        "--no-warnings",
        "--no-playlist",
    ]
    cookies_file = _resolve_metadata_cookies_file(platform)
    if cookies_file:
        cmd.extend(["--cookies", cookies_file])

    node_path = shutil.which("node")
    if platform == "YouTube" and node_path:
        cmd.extend([
            "--js-runtimes",
            f"node:{node_path}",
            "--remote-components",
            "ejs:github",
        ])

    cmd.append(url)
    return cmd


def _extract_metadata_with_ytdlp(url: str, *, platform: str | None = None) -> dict[str, Any]:
    detected_platform = platform or _platform_for_url(url)
    cmd = _build_ytdlp_metadata_command(url, detected_platform)

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=75,
        )
    except subprocess.TimeoutExpired:
        logger.warning(f"[{detected_platform}] yt-dlp 메타데이터 추출 제한 시간 초과")
        return {}

    combined_output = "\n".join(part for part in (result.stdout, result.stderr) if part).strip()
    if result.returncode != 0:
        if _is_authentication_block_error(combined_output):
            logger.warning(f"[{detected_platform}] yt-dlp 메타데이터 추출이 인증 요구로 차단되었습니다.")
            return {}
        logger.warning(
            f"[{detected_platform}] yt-dlp 메타데이터 추출 실패 "
            f"(returncode={result.returncode}): {combined_output[-300:] if combined_output else '오류 메시지 없음'}"
        )
        return {}

    stdout = str(result.stdout or "").strip()
    if not stdout:
        return {}
    try:
        parsed = json.loads(stdout)
    except json.JSONDecodeError:
        json_start = stdout.find("{")
        if json_start < 0:
            logger.warning(f"[{detected_platform}] yt-dlp 메타데이터 JSON 파싱 실패")
            return {}
        try:
            parsed = json.loads(stdout[json_start:])
        except json.JSONDecodeError:
            logger.warning(f"[{detected_platform}] yt-dlp 메타데이터 JSON 파싱 실패")
            return {}
    return parsed if isinstance(parsed, dict) else {}


def _source_download_result_from_metadata(
    *,
    url: str,
    platform: str,
    output_path: str,
    metadata: dict[str, Any],
) -> SourceDownloadResult:
    auth_mode = "cookies" if _resolve_metadata_cookies_file(platform) else "anonymous"
    return SourceDownloadResult(
        source_url=url,
        platform_type=platform,
        local_video_path=output_path,
        title=str(metadata.get("title") or "").strip(),
        description=str(metadata.get("description") or "").strip(),
        uploader=str(metadata.get("uploader") or metadata.get("channel") or "").strip(),
        uploader_id=str(metadata.get("uploader_id") or metadata.get("channel_id") or "").strip(),
        duration_sec=_optional_float(metadata.get("duration")),
        thumbnail_url=_best_thumbnail_url(metadata),
        thumbnail_candidates=thumbnail_candidates_to_dicts(
            extract_ytdlp_thumbnail_candidates(metadata, platform=platform)
        ),
        like_count=_optional_int(metadata.get("like_count")),
        comment_count=_optional_int(metadata.get("comment_count")),
        view_count=_optional_int(metadata.get("view_count")),
        extractor=str(metadata.get("extractor") or metadata.get("extractor_key") or "").strip(),
        auth_mode=auth_mode,
        raw_metadata_keys=sorted(str(key) for key in metadata.keys())[:80],
    )


def _handle_gallery_dl(url: str, output_path: str, platform: str) -> None:
    """
    gallery-dl을 subprocess로 호출하여 Instagram/TikTok 영상을 다운로드합니다.

    [gallery-dl 선택 근거]
    - apify/instagram-reel-scraper: username 필수 오류 (2025 스펙 변경)
    - apify/instagram-post-scraper: username 필수 오류 (동일 문제)
    - simpleapi/instagram-*: 유료 렌트 Actor (pro 플랜 필요)
    - yt-dlp: 비로그인 시 매크로블로킹, login required 오류 잦음
    - gallery-dl: 무료 + 소셜 미디어 전문 + Instagram/TikTok 원본 화질 보존 ✔️

    [subprocess 방식을 선택한 이유]
    gallery-dl은 내부 Python API(gallery_dl.job.DownloadJob)를 제공하지만,
    공식 문서에서 내부 API의 안정성을 보장하지 않으므로 subprocess를 권장합니다.

    :param url: 다운로드할 대상 URL
    :param output_path: 저장될 로컬 파일 절대 경로 (확장자 없는 경로 또는 .mp4 경로)
    :param platform: 로그 구분용 플랫폼 명칭 ('Instagram' 또는 'TikTok')
    """
    # 쿠키 파일 경로: 환경변수 GALLERY_DL_COOKIES_FILE 또는 플랫폼별 환경변수로 관리
    # 비로그인 요청 제한(429, login required) 우회 시 쿠키 파일을 제공하세요.
    cookies_file = _resolve_gallery_dl_cookies_file(platform)

    # gallery-dl은 기본적으로 파일명에 플랫폼 고유 ID와 제목을 붙이므로,
    # 출력 디렉터리와 파일명 패턴을 명시적으로 제어해야 합니다.
    output_dir = os.path.dirname(output_path)
    # gallery-dl의 -o filename 옵션으로 파일명을 UUID 기반으로 고정
    base_name = os.path.splitext(os.path.basename(output_path))[0]

    # gallery-dl의 -d 옵션으로 기준 디렉터리 지정
    # 파일명은 UUID 기반으로 하되, 확장자는 gallery-dl 문법인 {extension} 사용
    cmd = [
        "gallery-dl",
        "--no-part",                        # 임시(.part) 파일 생성 금지
        "-d", output_dir,                   # root 출력 디렉터리
        "-o", f"filename={base_name}.{{extension}}",  # 파일명 (중괄호 이스케이프)
        url,
    ]

    # 쿠키 파일 존재 시 인증 우회 옵션 추가
    if cookies_file and os.path.exists(cookies_file):
        cmd.extend(["--cookies", cookies_file])
        logger.info(f"🍪 [{platform}] gallery-dl 쿠키 파일 적용: {cookies_file}")
    else:
        logger.info(f"📷 [{platform}] gallery-dl 비로그인 모드 시도")

    logger.info(f"📹 [{platform}] gallery-dl 다운로드 시작: {url}")

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=180  # 3분 타임아웃
    )

    # gallery-dl 종료 코드 (0 = 성공, 1 = 스킵 등, 2+ = 오류)
    if result.returncode >= 2:
        combined_output = "\n".join(part for part in (result.stdout, result.stderr) if part).strip()
        logger.error(
            f"[{platform}] gallery-dl 오류 (returncode={result.returncode})\n"
            f"stderr: {result.stderr[-500:] if result.stderr else ''}"
        )
        if _is_authentication_block_error(combined_output):
            raise DownloadAuthenticationRequiredError(
                f"{platform} 다운로드가 인증 요구로 차단되었습니다. "
                f"{platform.upper()}_COOKIES_FILE 또는 GALLERY_DL_COOKIES_FILE에 로그인 쿠키 파일을 설정한 뒤 다시 시도해주세요."
            )
        raise RuntimeError(
            f"gallery-dl {platform} 다운로드 실패 (returncode={result.returncode}): "
            f"{result.stderr[-200:] if result.stderr else '오류 메시지 없음'}"
        )

    # gallery-dl은 성공 시 다운로드된 파일의 '절대 경로'를 stdout에 한 줄씩 출력합니다.
    # 출력된 경로들을 파싱해서 실제 저장된 비디오 파일을 찾습니다.
    downloaded_file = _discover_downloaded_gallery_file(output_dir, base_name, result.stdout)

    if not downloaded_file:
        logger.error(f"[{platform}] 비디오 파일 탐색 실패. 출력 로그:\n{result.stdout}")
        raise FileNotFoundError(f"gallery-dl {platform} 완료이나 비디오 파일을 찾을 수 없습니다.")

    # 호출부 기대 경로와 실제 파일 경로가 다른 경우 최상위(output_path)로 치환 이동
    if downloaded_file != output_path:
        if os.path.exists(output_path):
            os.remove(output_path)
        os.rename(downloaded_file, output_path)
        logger.info(f"[{platform}] 파일 경로 정규화: {downloaded_file} → {output_path}")

    logger.info(f"✅ [{platform}] gallery-dl 다운로드 완료: {output_path} ({os.path.getsize(output_path)} bytes)")


def _download_with_ytdlp(url: str, output_path: str) -> None:
    """
    yt-dlp를 사용하여 비디오를 다운로드합니다 (YouTube 및 일반 플랫폼 지원).
    1080p 해상도 이하의 비디오와 오디오를 최적 병합하여 MP4로 추출합니다.
    """
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--format",
        YTDLP_SAFE_YOUTUBE_FORMAT,
        "--output",
        output_path,
        "--no-warnings",
        "--merge-output-format",
        "mp4",
    ]
    cookies_file = _resolve_youtube_cookies_file()
    if cookies_file:
        cmd.extend(["--cookies", cookies_file])
        logger.info(f"🍪 [YouTube] yt-dlp 쿠키 파일 적용: {cookies_file}")
    else:
        logger.info("📺 [YouTube] yt-dlp 비로그인 모드 시도")

    node_path = shutil.which("node")
    if node_path:
        # YouTube JS challenge 해석을 위해 CLI 검증 조합을 그대로 사용합니다.
        cmd.extend([
            "--js-runtimes",
            f"node:{node_path}",
            "--remote-components",
            "ejs:github",
        ])
        logger.info(f"🧠 [YouTube] yt-dlp JS runtime 활성화: {node_path}")
    else:
        logger.warning("⚠️ [YouTube] node 런타임을 찾지 못해 JS challenge 해석 없이 진행합니다.")

    cmd.append(url)

    try:
        logger.info(f"📥 yt-dlp 다운로드 시작: {url}")
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("yt-dlp 다운로드가 제한 시간(180초)을 초과했습니다.") from exc

    combined_output = "\n".join(part for part in (result.stdout, result.stderr) if part).strip()
    if result.returncode != 0:
        if _is_authentication_block_error(combined_output):
            raise DownloadAuthenticationRequiredError(
                "YouTube 다운로드가 인증 요구로 차단되었습니다. "
                "YOUTUBE_COOKIES_FILE에 브라우저 로그인 쿠키 파일을 설정한 뒤 다시 시도해주세요."
            )
        raise RuntimeError(
            f"yt-dlp 다운로드 실패 (returncode={result.returncode}): "
            f"{combined_output[-500:] if combined_output else '오류 메시지 없음'}"
        )


def _normalize_video_format(input_path: str) -> str:
    """
    AI 엔진부(cv2 등)는 구글의 최신 AV1 코덱 영상을 열지 못하고 파편화 이슈를 겪습니다.
    실무 정비책으로, 시스템에 설치된 강력한 ffmpeg를 사용해 호환성 100%의 H.264/AAC MP4 포맷으로
    고속 정규화(트랜스코딩)하는 레이어입니다.
    """
    if not os.path.exists(input_path):
        return input_path

    logger.info(f"🔄 AV1 등 파편화된 비디오를 H.264 표준 규격으로 고속 정규화(트랜스코딩) 중: {input_path}")
    output_path = input_path.replace(".mp4", "_normalized.mp4")

    # -y (덮어쓰기), -c:v libx264 (H.264 인코더), -preset veryfast (고속),
    # -crf 23 (시각적 무손실 압축율 기준), -c:a aac (오디오 코덱 호환성)
    cmd = [
        "ffmpeg", "-y", "-i", input_path,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",  # 웹 스트리밍 최적화
        output_path
    ]

    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        # 트랜스코딩 무사히 끝났으면 원본을 삭제하고 결과물 이름을 원본으로 되돌려 치환합니다.
        os.remove(input_path)
        os.rename(output_path, input_path)
        logger.info("✅ 정규화 성공 (H.264/AAC 코덱 적용 완료)")
        return input_path
    except subprocess.CalledProcessError as e:
        logger.error(f"❌ 정규화 실패 (원본 코덱을 그대로 AI 엔진에 강제 주입 시도). FFmpeg 에러: {e}")
        if os.path.exists(output_path):
            os.remove(output_path)
        return input_path


def download_video(url: str, output_path: str) -> str:
    """
    플랫폼을 자동 감지하여 최적 도구로 영상을 다운로드합니다.

    [플랫폼별 전략]
    - Instagram  → gallery-dl (원본 화질 보존, 쿠키 연동 지원)
    - TikTok     → gallery-dl (최고화질 다운로드, 워터마크 없음)
    - YouTube 등 → yt-dlp    (숏츠/일반 영상 최고화질)

    :param url: 다운로드할 대상 URL
    :param output_path: 저장될 로컬 파일 절대 경로
    :return: 다운로드 완료된 최종 파일 경로
    """
    try:
        platform = _platform_for_url(url)
        if platform == "Instagram":
            _handle_gallery_dl(url, output_path, platform="Instagram")
        elif platform == "TikTok":
            _handle_gallery_dl(url, output_path, platform="TikTok")
        else:
            _download_with_ytdlp(url, output_path)

        # 다운로드가 정상적으로 파일 시스템에 쓰였는지 검증
        if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
            raise FileNotFoundError(f"다운로드 프로세스가 완료되었으나, 파일 0바이트 혹은 미상입니다: {output_path}")

        # 100% AI 코덱 호환을 위한 시스템 레벨 정규화(트랜스코딩) 파이프라인 통과
        output_path = _normalize_video_format(output_path)

        logger.info(f"✅ 최종 파일 준비 완료: {output_path} (크기: {os.path.getsize(output_path)} bytes)")
        return output_path

    except Exception as e:
        logger.error(f"비디오 다운로드 실패 ({url}): {e}")
        # 실패 시 찌꺼기 파일 정리
        if os.path.exists(output_path):
            os.remove(output_path)
        raise e


def download_video_with_metadata(url: str, output_path: str) -> SourceDownloadResult:
    """
    영상을 다운로드하면서 프론트 표시용 소스 메타데이터를 함께 수집합니다.

    메타데이터 추출 실패는 분석 전체를 막지 않습니다. 다운로드 자체가 성공하면
    썸네일/조회수 등은 빈 값으로 두고 이후 파이프라인이 graceful fallback 합니다.
    """
    platform = _platform_for_url(url)
    metadata = _extract_metadata_with_ytdlp(url, platform=platform)
    final_path = download_video(url, output_path)
    result = _source_download_result_from_metadata(
        url=url,
        platform=platform,
        output_path=final_path,
        metadata=metadata,
    )
    work_dir = os.path.join(settings.temp_dir, "thumbnail_candidates", os.path.splitext(os.path.basename(output_path))[0])
    resolved_candidates = resolve_thumbnail_candidates(
        source_url=url,
        platform=platform,
        metadata=metadata,
        work_dir=work_dir,
    )
    result.thumbnail_candidates = resolved_candidates
    if resolved_candidates:
        result.thumbnail_url = str(resolved_candidates[0].get("url") or result.thumbnail_url or "").strip()
    return result
