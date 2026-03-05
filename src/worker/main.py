"""
main.py

Ray 클러스터를 단일 노드로 초기화하고, RabbitMQ를 Polling 하며
들어오는 소싱 작업(sourcing job)을 백그라운드 태스크로 분배합니다.
"""
import sys
import json
import time

import ray
import pika

from src.utils.settings import settings
from src.utils.status_logger import logger, status_logger
from src.pipeline.sourcing_task import process_sourcing_job

def mq_message_callback(ch, method, properties, body):
    """
    들어온 소싱 메시지를 수신하여 비동기 Ray Task를 띄웁니다.
    """
    try:
        msg: dict = json.loads(body.decode('utf-8'))
        job_id = msg.get('job_id', 'UNKNOWN_JOB')
        video_url = msg.get('video_url')
        product_info_text = msg.get('product_info_text')
        product_info_url = msg.get('product_info_url')
        
        logger.info(f"[메시지 수신] JobID: {job_id}, 타겟: {video_url}")
        
        # 1. 수신 즉시 SSE 로깅
        status_logger.push_log(job_id, "INIT", "🔗 백그라운드 Agent Worker가 작업을 할당받았습니다.")
        
        # 2. 실제 Sourcing 파이프라인(Ray) 호출 로직. (결과를 기다리지 않고 비동기 Fire & Forget)
        process_sourcing_job.remote(job_id, video_url, product_info_text, product_info_url)
        
        # 메시지 즉시 정상 확인 처리(Acknowledge) -> 향후 안정성을 위해 작업 완료 시 ACK 처리로 변경 가능
        ch.basic_ack(delivery_tag=method.delivery_tag)

    except json.JSONDecodeError:
        logger.error(f"잘못된 JSON 형식 수신: {body}")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
    except Exception as e:
        logger.error(f"메시지 소비 중 에러: {e}")
        # 임시 에러인 경우는 requeue=True 검토
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)

def start_worker():
    # 1. Ray 초기화 (기존 클러스터가 있으면 재접속 시도 가능)
    ray.init(ignore_reinit_error=True)
    logger.info("✅ Ray Environment Initialized!")
    
    # 2. RabbitMQ 연결 재시도 루프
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
            
            channel.basic_qos(prefetch_count=8) # 동시에 처리할 최대 메시지 (가용 워커 수)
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
            ray.shutdown()
            sys.exit(0)
        except Exception as e:
            logger.error(f"예기치 못한 크리티컬 에러 발생: {e}")
            time.sleep(10)

if __name__ == "__main__":
    start_worker()
