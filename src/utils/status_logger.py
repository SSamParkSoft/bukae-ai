"""
Logger 유틸리티 컴포넌트

터미널 로깅과 더불어, RabbitMQ의 status 큐를 통해 
Spring Boot (결과적으로 프론트엔드의 SSE 스트림)로 실시간 로그를 쏴줍니다.
"""
import json
import logging
import uuid
from typing import Optional
import pytz
from datetime import datetime

import pika

from src.utils.settings import settings

# 글로벌 타임존을 KST(한국 시간)로 강제 설정
logging.Formatter.converter = lambda *args: datetime.now(tz=pytz.timezone('Asia/Seoul')).timetuple()

# 1. 기본 Python Logger 설정
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("BukaeWorker")

class AgentStatusLogger:
    def __init__(self):
        self._connection: Optional[pika.BlockingConnection] = None
        self._channel = None

    def __getstate__(self):
        """Ray 직렬화(pickle) 시 소켓 커넥션을 제외합니다."""
        state = self.__dict__.copy()
        state['_connection'] = None
        state['_channel'] = None
        return state

    def __setstate__(self, state):
        """Ray 워커에서 역직렬화될 때 호출됩니다."""
        self.__dict__.update(state)
        
    def _get_channel(self):
        """싱글톤 형태의 내부 채널 반환 (없으면 연결 시도)"""
        if self._connection and self._connection.is_open and self._channel and self._channel.is_open:
            return self._channel
            
        try:
            parameters = pika.URLParameters(settings.amqp_url)
            self._connection = pika.BlockingConnection(parameters)
            self._channel = self._connection.channel()
            
            # 큐 선언 (만약 Spring Boot가 먼저 뜨지 않아도 에러 안나도록)
            self._channel.queue_declare(
                queue=settings.rabbitmq_agent_status_queue, 
                durable=True,
                arguments={
                    "x-queue-mode": "lazy",
                    "x-dead-letter-exchange": "studio.dlx",
                    "x-dead-letter-routing-key": f"{settings.rabbitmq_agent_status_queue}.dlq"
                }
            )
            return self._channel
        except Exception as e:
            logger.error(f"RabbitMQ Status 연결 실패: {e}")
            return None

    def push_log(self, job_id: str, stage: str, message: str, extra_data: dict = None):
        """
        주어진 Job에 대해 프론트엔드용 실시간 로그를 전송합니다.
        
        :param job_id: Spring Boot에서 발급한 UUID 문자열
        :param stage: 현재 단계 (ex. SOURCING, ANALYZING, COMPLETED, FAILED)
        :param message: 프론트에 표시될 친절한 메시지
        :param extra_data: 추가 갱신 정보 (ex. 완료 시 가이드 URL 등)
        """
        # 1. 일차적으로 백엔드 콘솔에도 출력
        logger.info(f"[{stage}] Job({job_id}): {message}")
        
        channel = self._get_channel()
        if not channel:
            logger.warning("RabbitMQ 채널이 없어 SSE 로그를 발송하지 못했습니다.")
            return
            
        payload = {
            "job_id": job_id,
            "stage": stage,
            "message": message
        }
        
        if extra_data:
            payload.update(extra_data)
        
        try:
            channel.basic_publish(
                exchange=settings.rabbitmq_exchange_name,
                routing_key=settings.rabbitmq_agent_status_routing_key,
                body=json.dumps(payload),
                properties=pika.BasicProperties(
                    delivery_mode=pika.DeliveryMode.Persistent, # 메시지 영속성
                    content_type='application/json'
                )
            )
        except Exception as e:
            logger.error(f"SSE Status 로그 발송 실패: {e}")
            # 재연결 유도를 위해 커넥션 초기화
            self._connection = None
            self._channel = None

# 싱글톤 인스턴스로 관리하여 매번 커넥션을 맺지 않도록 방지
status_logger = AgentStatusLogger()
