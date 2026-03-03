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
    """Instagram 릴스 용 Apify Actor (apify/instagram-reel-scraper) 호출"""
    if not settings.apify_api_token:
        raise ValueError("APIFY_API_TOKEN 환경변수가 누락되었습니다.")
        
    client = ApifyClient(settings.apify_api_token)
    run_input = {
        "directUrls": [url],
        "resultsType": "details"
    }
    
    logger.info(f"🕷️ Apify (Instagram) Actor 호출: {url}")
    # Run the actor and wait for it to finish
    run = client.actor("apify/instagram-reel-scraper").call(run_input=run_input)
    
    # Fetch results from the dataset
    dataset_id = run["defaultDatasetId"]
    items = list(client.dataset(dataset_id).iterate_items())
    
    if not items or "videoUrl" not in items[0]:
        raise RuntimeError("Apify 리턴값 획득 실패 (Instagram Video URL 미검출)")
        
    direct_video_url = items[0]["videoUrl"]
    _download_stream_to_file(direct_video_url, output_path)
    

def _handle_apify_tiktok(url: str, output_path: str):
    """TikTok 비디오 용 Apify Actor (clockwork/tiktok-scraper) 호출"""
    if not settings.apify_api_token:
        raise ValueError("APIFY_API_TOKEN 환경변수가 누락되었습니다.")
        
    client = ApifyClient(settings.apify_api_token)
    run_input = {
        "postURLs": [url],
        "resultsPerPage": 1,
        "shouldDownloadVideos": False, # 우리가 직접 requests로 받을 것이므로 False
        "shouldDownloadCovers": False,
        "shouldDownloadSubtitles": False,
        "shouldDownloadSlideshowImages": False
    }

    logger.info(f"🕷️ Apify (TikTok) Actor 호출: {url}")
    # Run the actor and wait for it to finish
    run = client.actor("clockwork/tiktok-scraper").call(run_input=run_input)
    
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
            
        logger.info(f"✅ 다운로드 완료: {output_path} (크기: {os.path.getsize(output_path)} bytes)")
        return output_path
        
    except Exception as e:
        logger.error(f"비디오 다운로드 실패 ({url}): {e}")
        # 실패 시 찌꺼기 방지
        if os.path.exists(output_path):
            os.remove(output_path)
        raise e
