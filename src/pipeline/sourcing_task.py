"""
sourcing_task.py

Ray를 통해 비동기적으로 분산 실행되는 소싱(Sourcing) 파이프라인 태스크입니다.
"""
import os
import requests
import traceback
import ray

from src.utils.status_logger import logger, status_logger
from src.utils.settings import settings
from src.pipeline.downloader import download_video
from src.pipeline.storage import upload_to_supabase

# 백엔드 API 서버 URL (로컬 머신 기준)
API_SERVER_BASE_URL = os.getenv("API_SERVER_BASE_URL", "http://localhost:8080")

@ray.remote(max_retries=1)
def process_sourcing_job(job_id: str, video_url: str):
    """
    분산 워커 노드에서 실행되는 영상 입수 워크플로우.
    
    1. 다운로드 (yt-dlp)
    2. 업로드 (Supabase Storage)
    3. 로컬 파일 정리 (Clean-up)
    4. Spring Boot 상태 업데이트 API 호출 (Callback)
    """
    # 환경변수의 임시 디렉토리 주소 사용
    temp_file_path = os.path.join(settings.temp_dir, f"{job_id}.mp4")
    
    try:
        # 임시 폴더 없으면 생성
        os.makedirs(settings.temp_dir, exist_ok=True)
        
        # 1. 다운로드 (I/O Bound)
        status_logger.push_log(job_id, "SOURCING", "🌐 영상 소스 탐색 및 고해상도 다운로드를 시작합니다...")
        download_video(video_url, temp_file_path)
        
        # 2. 클라우드 스토리지 업로드 (I/O Bound)
        status_logger.push_log(job_id, "SOURCING", "⬆️ 다운로드 완료! 클라우드 스토리지에 적재 중입니다...")
        video_storage_url = upload_to_supabase(temp_file_path, job_id)
        
        # 3. 워크플로우 종료 임박
        status_logger.push_log(job_id, "SOURCING", "✅ 업로드 완료! AI 분석 엔진 대기열로 이동 처리합니다.")
        
        # 4. Spring Boot 상태 변경 Callback
        # SOURCING_DONE 상태로 업데이트 (분석 대기중)
        callback_url = f"{API_SERVER_BASE_URL}/api/v1/agent/jobs/{job_id}/status"
        payload = {
            "status": "SOURCING_DONE",
            "videoStorageUrl": video_storage_url
        }
        
        try:
            resp = requests.patch(callback_url, json=payload, timeout=5)
            resp.raise_for_status()
            logger.info(f"[{job_id}] Spring Boot Job Status 업데이트 성공 (SOURCING_DONE)")
        except requests.exceptions.RequestException as re:
            logger.error(f"[{job_id}] Spring Boot 상태 갱신 API 호출 실패: {re}")
            
        status_logger.push_log(job_id, "SOURCING_DONE", "✨ 소싱 단계 전체 프로세스 완료! AI 분석 준비...")
        
        # ---------------------------------------------------------
        # Epic 3: 13대 지표 파이프라인(AI 분석기) 즉시 호출 트리거
        # 소싱 완료 즉시 병렬(Vision + Audio/NLP) AI 엔진을 가동합니다.
        # ---------------------------------------------------------
        from src.pipeline.analysis_orchestrator import orchestrate_analysis
        
        # 다운받은 temp_file_path를 분석 오케스트레이터로 바로 전달 (동기 블로킹)
        orchestrate_analysis(job_id, temp_file_path)
        
    except Exception as e:
        error_msg = f"소싱 로직 런타임 에러: {str(e)}"
        logger.error(f"[{job_id}] {error_msg}")
        logger.error(traceback.format_exc())
        
        # 프론트단에서 터진 걸 알아차리도록 SSE 푸시
        status_logger.push_log(job_id, "FAILED", error_msg)
        
        # Spring 서버에도 Failed Callback 전송
        callback_url = f"{API_SERVER_BASE_URL}/api/v1/agent/jobs/{job_id}/status"
        payload = {"status": "FAILED"}
        try:
            requests.patch(callback_url, json=payload, timeout=5)
        except:
            pass
            
    finally:
        # 5. 필수 Clean-up 구역
        # 비디오 용량이 크므로 VRAM과 스토리지를 아끼기 위해 명시적 OS 레벨 File I/O 삭제
        if os.path.exists(temp_file_path):
            try:
                os.remove(temp_file_path)
                logger.debug(f"[{job_id}] 사용 완료된 임시 파일(Garbage) 삭제 수행: {temp_file_path}")
            except Exception as e:
                logger.warning(f"[{job_id}] 임시 파일 삭제 실패: {e}")
