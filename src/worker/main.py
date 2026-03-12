"""
main.py

RabbitMQ를 Polling 하며 들어오는 소싱 작업(sourcing job)을 순차적으로 처리합니다.
이 워커는 다운로드/업로드/analysis queue 발행까지만 담당합니다.
"""
import os
import sys
import json
import time

import pika

from src.utils.settings import settings
from src.utils.agent_command_payload import AgentSourceCommandPayload
from src.utils.status_logger import clear_runtime_status_context, logger, set_runtime_status_context, status_logger
from src.pipeline.sourcing_task import run_sourcing_job


def handle_source_message(
    body: bytes,
    *,
    status_logger_obj=status_logger,
    run_sourcing_job_fn=run_sourcing_job,
):
    msg = AgentSourceCommandPayload.model_validate_json(body.decode("utf-8"))
    state_snapshot = dict(msg.state_snapshot or {})
    job_id = msg.job_id
    video_url = msg.video_url
    product_info_text = msg.product_info_text or state_snapshot.get("productInfoText")
    product_info_url = msg.product_info_url or state_snapshot.get("productInfoUrl")
    state_version = msg.state_version
    command_version = msg.command_version
    workflow_version = msg.workflow_version
    analysis_mode = (state_snapshot.get("analysisMode") or "production").lower()

    logger.info(f"[메시지 수신] JobID: {job_id}, 타겟: {video_url}")

    set_runtime_status_context(
        state_version=state_version,
        command_version=command_version,
        workflow_version=workflow_version,
    )
    try:
        status_logger_obj.push_log(job_id, "INIT", "🔗 백그라운드 Agent Worker가 작업을 할당받았습니다.")
        run_sourcing_job_fn(
            job_id,
            video_url,
            product_info_text,
            product_info_url,
            state_version=state_version,
            command_version=command_version,
            workflow_version=workflow_version,
            state_snapshot=state_snapshot,
            analysis_mode=analysis_mode,
        )
    finally:
        clear_runtime_status_context()

def mq_message_callback(ch, method, properties, body):
    """
    들어온 소싱 메시지를 수신하여 실제 작업 완료 이후에만 ACK 합니다.
    """
    try:
        handle_source_message(body)
        ch.basic_ack(delivery_tag=method.delivery_tag)

    except json.JSONDecodeError:
        logger.error(f"잘못된 JSON 형식 수신: {body}")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
    except ValueError as e:
        logger.error(f"잘못된 source command payload 수신: {e}")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
    except Exception as e:
        logger.error(f"메시지 소비 중 에러: {e}")
        # 임시 에러인 경우는 requeue=True 검토
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)

def start_worker():
    # 1. RabbitMQ 연결 재시도 루프
    while True:
        try:
            logger.info(f"🐰 RabbitMQ ({settings.amqp_url}) 연결 시도 중...")
            parameters = pika.URLParameters(settings.amqp_url)
            connection = pika.BlockingConnection(parameters)
            channel = connection.channel()
            
            # Spring이 뜨기 전에 먼저 이쪽이 떠도 큐가 없다는 에러 방지용
            channel.queue_declare(
                queue=settings.rabbitmq_agent_source_queue, 
                durable=True,
                arguments={
                    "x-queue-mode": "lazy",
                    "x-dead-letter-exchange": "studio.dlx",
                    "x-dead-letter-routing-key": f"{settings.rabbitmq_agent_source_queue}.dlq"
                }
            )
            
            channel.basic_qos(prefetch_count=1)
            channel.basic_consume(
                queue=settings.rabbitmq_agent_source_queue,
                on_message_callback=mq_message_callback
            )

            logger.info("📡 에이전트 소싱 큐(agent.source.queue) 구독(Listening) 시작...")
            
            # 여기서 Block 되며 무한 대기
            channel.start_consuming()

        except pika.exceptions.AMQPConnectionError as e:
            logger.warning(f"RabbitMQ 연결 유실 혹은 거부됨. 5초 뒤 재시도... ({e})")
            time.sleep(5)
        except KeyboardInterrupt:
            logger.info("🛑 강제 종료 시그널(Ctrl+C) 수신: 워커를 중단합니다.")
            sys.exit(0)
        except Exception as e:
            logger.error(f"예기치 못한 크리티컬 에러 발생: {e}")
            time.sleep(10)

if __name__ == "__main__":
    start_worker()
