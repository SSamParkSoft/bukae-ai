"""
sourcing_task.py

Ray를 통해 비동기적으로 분산 실행되는 소싱(Sourcing) 파이프라인 태스크입니다.
"""
import json
import os
import traceback
import uuid
import ray
import pika

from src.utils.settings import settings
from src.utils.status_logger import logger, status_logger
from src.pipeline.downloader import download_video
from src.pipeline.storage import upload_to_supabase
from src.utils.storage_paths import build_source_video_storage_key


def build_local_source_video_path(job_id: str) -> str:
    source_dir = os.path.join(settings.temp_dir, "agent_sources")
    os.makedirs(source_dir, exist_ok=True)
    return os.path.join(source_dir, f"{job_id}.mp4")


def enqueue_analysis_job(
    job_id: str,
    local_video_path: str,
    source_video_url: str,
    product_info_text: str | None,
    product_info_url: str | None,
    *,
    analysis_mode: str = "production",
    state_snapshot: dict | None = None,
    state_version: int = 0,
    command_version: int = 0,
    workflow_version: str = "v1",
):
    payload = {
        "message_id": str(uuid.uuid4()),
        "job_id": job_id,
        "state_version": state_version,
        "command_version": command_version,
        "workflow_version": workflow_version,
        "local_video_path": local_video_path,
        "source_video_url": source_video_url,
        "analysis_mode": analysis_mode,
        "product_info_text": product_info_text,
        "product_info_url": product_info_url,
        "state_snapshot": state_snapshot or {},
    }

    parameters = pika.URLParameters(settings.amqp_url)
    connection = pika.BlockingConnection(parameters)
    try:
        channel = connection.channel()
        if analysis_mode == "experiment":
            queue_name = settings.rabbitmq_agent_analysis_experiment_queue
            routing_key = settings.rabbitmq_agent_analysis_experiment_routing_key
        else:
            queue_name = settings.rabbitmq_agent_analysis_queue
            routing_key = settings.rabbitmq_agent_analysis_routing_key
        analysis_dlq_name = f"{queue_name}.dlq"
        channel.exchange_declare(
            exchange=settings.rabbitmq_exchange_name,
            exchange_type="topic",
            durable=True,
        )
        channel.exchange_declare(
            exchange=settings.rabbitmq_dlx_exchange_name,
            exchange_type="topic",
            durable=True,
        )
        channel.queue_declare(
            queue=analysis_dlq_name,
            durable=True,
        )
        channel.queue_declare(
            queue=queue_name,
            durable=True,
            arguments={
                "x-queue-mode": "lazy",
                "x-dead-letter-exchange": settings.rabbitmq_dlx_exchange_name,
                "x-dead-letter-routing-key": analysis_dlq_name,
            },
        )
        channel.queue_bind(
            queue=queue_name,
            exchange=settings.rabbitmq_exchange_name,
            routing_key=routing_key,
        )
        channel.queue_bind(
            queue=analysis_dlq_name,
            exchange=settings.rabbitmq_dlx_exchange_name,
            routing_key=analysis_dlq_name,
        )
        channel.basic_publish(
            exchange=settings.rabbitmq_exchange_name,
            routing_key=routing_key,
            body=json.dumps(payload),
            properties=pika.BasicProperties(
                delivery_mode=pika.DeliveryMode.Persistent,
                content_type="application/json",
            ),
        )
    finally:
        if connection and connection.is_open:
            connection.close()


def run_sourcing_job(
    job_id: str,
    video_url: str,
    product_info_text: str = None,
    product_info_url: str = None,
    *,
    download_video_fn=download_video,
    upload_to_supabase_fn=upload_to_supabase,
    status_logger_obj=status_logger,
    enqueue_analysis_job_fn=enqueue_analysis_job,
    state_version: int = 0,
    command_version: int = 0,
    workflow_version: str = "v1",
    state_snapshot: dict | None = None,
    analysis_mode: str = "production",
):
    """
    동기 소싱 실행 본체.

    테스트에서는 이 함수를 직접 호출하고, Ray 워커에서는 remote wrapper가 이 함수를 호출합니다.
    """
    temp_file_path = build_local_source_video_path(job_id)

    status_logger_obj.push_log(job_id, "SOURCING", "🌐 영상 소스 탐색 및 고해상도 다운로드를 시작합니다...")
    download_video_fn(video_url, temp_file_path)

    status_logger_obj.push_log(job_id, "SOURCING", "⬆️ 다운로드 완료! 클라우드 스토리지에 적재 중입니다...")
    source_video_url = upload_to_supabase_fn(
        temp_file_path,
        build_source_video_storage_key(job_id),
    )

    status_logger_obj.push_log(job_id, "SOURCING", "✅ 업로드 완료! AI 분석 엔진 대기열로 이동 처리합니다.")
    next_snapshot = dict(state_snapshot or {})
    next_snapshot.update(
        {
            "videoUrl": video_url,
            "productInfoText": product_info_text,
            "productInfoUrl": product_info_url,
            "sourceVideoUrl": source_video_url,
            "localVideoPath": temp_file_path,
            "analysisMode": analysis_mode,
        }
    )
    status_logger_obj.push_log(
        job_id,
        "SOURCING_DONE",
        "✨ 소싱 단계 전체 프로세스 완료! AI 분석 준비...",
        extra_data={
            "state_snapshot": next_snapshot,
            "state_version": state_version,
            "command_version": command_version,
            "workflow_version": workflow_version,
        },
    )

    enqueue_analysis_job_fn(
        job_id,
        temp_file_path,
        source_video_url,
        product_info_text,
        product_info_url,
        analysis_mode=analysis_mode,
        state_snapshot=next_snapshot,
        state_version=state_version,
        command_version=command_version,
        workflow_version=workflow_version,
    )

@ray.remote(max_retries=1)
def process_sourcing_job(job_id: str, video_url: str, product_info_text: str = None, product_info_url: str = None):
    """
    분산 워커 노드에서 실행되는 영상 입수 워크플로우.
    
    1. 다운로드 (yt-dlp)
    2. 업로드 (Supabase Storage)
    3. 로컬 파일 정리 (Clean-up)
    4. AI 분석 파이프라인 트리거
    """
    try:
        run_sourcing_job(job_id, video_url, product_info_text, product_info_url)
    except Exception as e:
        error_msg = f"소싱 로직 런타임 에러: {str(e)}"
        logger.error(f"[{job_id}] {error_msg}")
        logger.error(traceback.format_exc())
        
        # 프론트단에서 터진 걸 알아차리도록 SSE 푸시
        status_logger.push_log(job_id, "FAILED", error_msg)
