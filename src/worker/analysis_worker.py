import json
import os
import sys
import time

import pika
import ray

from src.utils.agent_command_payload import AgentAnalysisCommandPayload
from src.utils.settings import settings
from src.utils.status_logger import (
    clear_runtime_status_context,
    logger,
    set_runtime_status_context,
)


def handle_analysis_message(
    body: bytes,
    *,
    orchestrate_analysis_fn=None,
):
    payload = AgentAnalysisCommandPayload.model_validate_json(body.decode("utf-8"))
    state_snapshot = dict(payload.state_snapshot or {})
    product_info_text = payload.product_info_text or state_snapshot.get("productInfoText")
    product_info_url = payload.product_info_url or state_snapshot.get("productInfoUrl")

    if orchestrate_analysis_fn is None:
        from src.pipeline.analysis_orchestrator import orchestrate_analysis as orchestrate_analysis_fn

    set_runtime_status_context(
        state_version=payload.state_version,
        command_version=payload.command_version,
        workflow_version=payload.workflow_version,
    )
    try:
        orchestrate_analysis_fn(
            job_id=payload.job_id,
            video_path=payload.local_video_path,
            product_info_text=product_info_text,
            product_info_url=product_info_url,
            state_snapshot=state_snapshot,
            state_version=payload.state_version,
            command_version=payload.command_version,
            workflow_version=payload.workflow_version,
        )
    finally:
        clear_runtime_status_context()


def mq_message_callback(ch, method, properties, body):
    payload = None
    try:
        payload = AgentAnalysisCommandPayload.model_validate_json(body.decode("utf-8"))
        handle_analysis_message(body)
        ch.basic_ack(delivery_tag=method.delivery_tag)
    except json.JSONDecodeError:
        logger.error(f"잘못된 JSON 형식 수신: {body}")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
    except ValueError as e:
        logger.error(f"잘못된 analysis command payload 수신: {e}")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
    except Exception as e:
        logger.error(f"analysis 메시지 소비 중 에러: {e}")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
    finally:
        if payload and payload.local_video_path and os.path.exists(payload.local_video_path):
            try:
                os.remove(payload.local_video_path)
            except OSError:
                pass


def start_analysis_worker():
    if settings.ray_visible_gpu_csv:
        os.environ["CUDA_VISIBLE_DEVICES"] = settings.ray_visible_gpu_csv
    ray.init(ignore_reinit_error=True, num_gpus=settings.ray_num_gpus or None)
    logger.info(
        "✅ Analysis Ray Environment Initialized! "
        f"(profile={settings.ai_gpu_topology_profile}, mode={settings.analysis_worker_mode}, "
        f"visible_gpus={settings.worker_visible_gpu_ids})"
    )
    if settings.analysis_actor_pool_enabled and settings.analysis_actor_warmup_enabled:
        from src.pipeline.analysis_lane_pool import get_analysis_lane_pool
        get_analysis_lane_pool()

    while True:
        try:
            logger.info(f"🐰 RabbitMQ ({settings.amqp_url}) analysis 연결 시도 중...")
            parameters = pika.URLParameters(settings.amqp_url)
            connection = pika.BlockingConnection(parameters)
            channel = connection.channel()

            if settings.analysis_worker_mode == "experiment":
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

            channel.basic_qos(prefetch_count=1)
            channel.basic_consume(
                queue=queue_name,
                on_message_callback=mq_message_callback,
            )

            logger.info(f"📡 analysis 큐({queue_name}) 구독 시작...")
            channel.start_consuming()

        except pika.exceptions.AMQPConnectionError as e:
            logger.warning(f"Analysis RabbitMQ 연결 유실 혹은 거부됨. 5초 뒤 재시도... ({e})")
            time.sleep(5)
        except KeyboardInterrupt:
            logger.info("🛑 Analysis worker 종료 시그널 수신.")
            ray.shutdown()
            sys.exit(0)
        except Exception as e:
            logger.error(f"Analysis worker 크리티컬 에러 발생: {e}")
            time.sleep(10)


if __name__ == "__main__":
    start_analysis_worker()
