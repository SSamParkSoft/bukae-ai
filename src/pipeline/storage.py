"""
storage.py

 Supabase Storage 버킷에 로컬 파일을 업로드하고, 
 Public Access 가능한 URL을 반환하는 유틸리티입니다.
"""
import os
from supabase import create_client, Client

from src.utils.settings import settings
from src.utils.status_logger import logger

def get_supabase_client() -> Client:
    """Supabase 클라이언트 객체를 초기화하여 반환합니다."""
    url: str = settings.supabase_url
    key: str = settings.supabase_key
    if not url or not key:
        raise ValueError("Supabase URL 혹은 Key 환경변수가 설정되지 않았습니다.")
    
    return create_client(url, key)

def upload_to_supabase(local_file_path: str, job_id: str) -> str:
    """
    로컬에 다운로드된 파일을 Supabase에 업로드합니다.
    경로 포맷: `sources/{job_id}/source_video.mp4`
    
    :param local_file_path: 로컬에 임시 저장된 파일 절대 경로
    :param job_id: 고유 작업 ID
    :return: 업로드된 파일을 가리키는 Public URL
    """
    if not os.path.exists(local_file_path):
        raise FileNotFoundError(f"업로드 대상 파일을 찾을 수 없습니다: {local_file_path}")
        
    supabase: Client = get_supabase_client()
    bucket_name = settings.supabase_bucket_name
    
    # Supabase 버킷에 올라갈 키 (Path)
    # 확장자는 mp4로 강제 (yt-dlp 쪽에서 mp4 포맷을 제한했으므로)
    storage_path = f"sources/{job_id}/source_video.mp4"
    
    # MIME 타입 명시 - 비디오 스트리밍을 원활하게 하기 위함
    content_opts = {"content-type": "video/mp4"}
    
    try:
        logger.info(f"☁️ Supabase Storage 업로드 준비 ({local_file_path} -> {bucket_name}/{storage_path})")
        
        with open(local_file_path, "rb") as f:
            file_bytes = f.read()
            # Storage Bucket 1MB 이상 업로드 API 콜
            res = supabase.storage.from_(bucket_name).upload(
                file=file_bytes,
                path=storage_path,
                file_options=content_opts
            )
            
        if not res:
            logger.warning("Supabase API 호출 결과가 반환되지 않았습니다. (Exception은 나지 않았음)")
            
        # 퍼블릭 URL 조회 (Bucket이 Public인 경우 바로 스트리밍 가능)
        public_url = supabase.storage.from_(bucket_name).get_public_url(storage_path)
        logger.info(f"✅ Supabase Storage 업로드 성공: {public_url}")
        
        return public_url

    except Exception as e:
        logger.error(f"Supabase Storage 업로드 실패: {e}")
        raise e
