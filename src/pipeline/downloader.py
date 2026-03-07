"""
downloader.py

비디오 다운로드 유틸리티입니다.
yt-dlp 및 Apify를 활용하여 주어진 URL에서 최고 품질(1080p 이하 제한)의 영상 포맷을 로컬에 다운로드합니다.
"""
import os
import certifi
import requests
from typing import Optional
from urllib.parse import urlparse
import subprocess

import yt_dlp
from apify_client import ApifyClient
from tenacity import retry, wait_exponential, stop_after_attempt

from src.utils.status_logger import logger
from src.utils.settings import settings


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def _download_stream_to_file(video_url: str, output_path: str):
    """
    주어진 원본 URL에서 Video 스트림 청크를 로컬 파일 포인터에 씁니다.
    네트워크 변수 회피를 위해 requests의 stream=True 및 tenacity를 활용합니다.
    """
    logger.debug(f"⬇️ Apify 추출 원본 URL 스트리밍 다운로드 시작: {video_url[:50]}...")
    
    # 일부 인증서 이슈를 막기 위한 certifi 기본 허용
    response = requests.get(video_url, stream=True, timeout=15, verify=certifi.where())
    response.raise_for_status()

    with open(output_path, 'wb') as f:
        for chunk in response.iter_content(chunk_size=8192):
            if chunk:
                f.write(chunk)
                

def _handle_apify_instagram(url: str, output_path: str):
    """
    Instagram 릴스/포스트 다운로드 함수.

    [Actor 교체 이력]
    1. apify/instagram-reel-scraper  → 페요: username 필수 (2025 스펙 변경)
    2. apify/instagram-post-scraper  → 페요: username 필수 (동일 문제)
    3. simpleapi/instagram-single-reels-scraper  → ✔️ 체택
       - Input:  { "urls": [{"url": "..."}] } 으로 릴스 URL 직접 지원
       - Output: items[0]["media_info"]["items"][0]["video_versions"][0]["url"]
    """
    if not settings.apify_api_token:
        raise ValueError("APIFY_API_TOKEN 환경변수가 누락되었습니다.")

    client = ApifyClient(settings.apify_api_token)
    # 릴스 URL을 urls 배열로 직접 주입 (프로필 기반 스크래퍼와 다르게, 단일 릴스/포스트를 직접 타기팅)
    run_input = {
        "urls": [{"url": url, "method": "GET"}]
    }

    logger.info(f"🕷️ Apify (Instagram Single Reel) Actor 호출: {url}")
    run = client.actor("simpleapi/instagram-single-reels-scraper").call(run_input=run_input)

    dataset_id = run["defaultDatasetId"]
    items = list(client.dataset(dataset_id).iterate_items())

    if not items:
        raise RuntimeError("Apify 리턴값 획득 실패 (Instagram: 리즘트 없음)")

    item = items[0]
    # 응답 에러 체크: Actor가 스크래핑에 실패한 경우
    if not item.get("success", True) is False and not item.get("media_info"):
        raise RuntimeError(f"Instagram 릴스 스크래핑 실패. 해당 URL이 비공개이거나 점근 불가능한 포스트일 수 있습니다: {url}")

    try:
        # video_versions 배열의 첫 번째 항목(=최고화질)  URL
        video_versions = item["media_info"]["items"][0]["video_versions"]
        if not video_versions:
            raise RuntimeError("릴스 데이터에 video_versions 배열이 비어 있습니다.")
        # type 101이 일반 MP4 (progressive), type 102는 구간 스트리밍 MP4
        # 첨부된 첫 번째 URL로 다운로드 (최고화질 순)
        direct_video_url = video_versions[0]["url"]
    except (KeyError, IndexError, TypeError) as e:
        raise RuntimeError(
            f"Apify 리턴값에서 video URL 추출 실패. "
            f"응답 구조가 예상과 다릅니다: {e}"
        ) from e

    logger.info(f"Instagram 릴스 CDN URL 확보 완료: {direct_video_url[:60]}...")
    _download_stream_to_file(direct_video_url, output_path)
    

def _handle_apify_tiktok(url: str, output_path: str):
    """
    TikTok 비디오 다운로드 함수.
    
    [Actor 이름 수정 이력]
    - 구버전: clockwork/tiktok-scraper (오타, 404)
    - 신버전: clockworks/tiktok-scraper (정상, 136K+ 사용자)
    """
    if not settings.apify_api_token:
        raise ValueError("APIFY_API_TOKEN 환경변수가 누락되었습니다.")
        
    client = ApifyClient(settings.apify_api_token)
    run_input = {
        "postURLs": [url],
        "resultsPerPage": 1,
        "shouldDownloadVideos": False,
        "shouldDownloadCovers": False,
        "shouldDownloadSubtitles": False,
        "shouldDownloadSlideshowImages": False
    }

    logger.info(f"🕷️ Apify (TikTok) Actor 호출: {url}")
    # clockworks (복수, 정상) — 구버전 clockwork (단수) 오타 수정
    run = client.actor("clockworks/tiktok-scraper").call(run_input=run_input)
    
    dataset_id = run["defaultDatasetId"]
    items = list(client.dataset(dataset_id).iterate_items())
    
    if not items or "videoMeta" not in items[0] or "downloadAddr" not in items[0]["videoMeta"]:
        raise RuntimeError("Apify 리턴값 획득 실패 (TikTok Video URL 미검출)")
        
    direct_video_url = items[0]["videoMeta"]["downloadAddr"]
    _download_stream_to_file(direct_video_url, output_path)
    

@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def _download_with_ytdlp(url: str, output_path: str) -> None:
    """yt-dlp를 사용하여 비디오를 다운로드합니다 (유튜브 및 일반 지원)."""
    
    # 1080p 해상도 이하의 비디오와 오디오를 최적 병합하여 mp4로 추출
    ydl_opts = {
        'format': 'bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best',
        'outtmpl': output_path,
        'quiet': False,
        'no_warnings': True,
        'merge_output_format': 'mp4',
    }
    
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        logger.info(f"📥 yt-dlp 다운로드 시작: {url}")
        ydl.download([url])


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
        "-movflags", "+faststart", # 웹 스트리밍 최적화
        output_path
    ]
    
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        # 트랜스코딩 무사히 끝났으면 원본을 삭제하고 결과물 이름을 원본으로 되돌려 치환합니다.
        os.remove(input_path)
        os.rename(output_path, input_path)
        logger.info(f"✅ 정규화 성공 (H.264/AAC 코덱 적용 완료)")
        return input_path
    except subprocess.CalledProcessError as e:
        logger.error(f"❌ 정규화 실패 (원본 코덱을 그대로 AI 엔진에 강제 주입 시도). FFmpeg 에러: {e}")
        if os.path.exists(output_path):
            os.remove(output_path)
        return input_path


def download_video(url: str, output_path: str) -> str:
    """
    플랫폼을 분기하여 영상을 다운로드합니다.
    - Instagram / TikTok -> Apify API 연동 (차단 우회)
    - YouTube -> yt-dlp 로컬 포맷팅
    
    :param url: 다운로드할 대상 URL
    :param output_path: 저장될 로컬 파일 절대 경로
    :return: 다운로드 완료된 파일 경로
    """
    try:
        domain = urlparse(url).netloc.lower()
        
        if "instagram.com" in domain:
            _handle_apify_instagram(url, output_path)
            
        elif "tiktok.com" in domain:
            _handle_apify_tiktok(url, output_path)
            
        else:
            # 유튜브 등 일반 플랫폼
            _download_with_ytdlp(url, output_path)
            
        # 다운로드가 정상적으로 파일 시스템에 쓰였는지 검증
        if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
            raise FileNotFoundError(f"다운로드 프로세스가 완료되었으나, 파일 0바이트 혹은 미상입니다: {output_path}")
            
        # 100% AI 코덱 호환을 위한 시스템 레벨 정규화(트랜스코딩) 파이프라인 무조건 통과!
        output_path = _normalize_video_format(output_path)
            
        logger.info(f"✅ 최종 파일 준비 완료: {output_path} (크기: {os.path.getsize(output_path)} bytes)")
        return output_path
        
    except Exception as e:
        logger.error(f"비디오 다운로드 실패 ({url}): {e}")
        # 실패 시 찌꺼기 방지
        if os.path.exists(output_path):
            os.remove(output_path)
        raise e
