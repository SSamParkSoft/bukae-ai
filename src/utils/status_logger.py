"""
Logger 유틸리티 컴포넌트

터미널 로깅과 더불어, RabbitMQ의 status 큐를 통해 
Spring Boot (결과적으로 프론트엔드의 SSE 스트림)로 실시간 로그를 쏴줍니다.
"""
import json
import logging
from contextvars import ContextVar
from typing import Optional
from datetime import datetime
from zoneinfo import ZoneInfo

import pika

from src.utils.settings import settings
from src.utils.agent_status_payload import build_status_payload

# 글로벌 타임존을 KST(한국 시간)로 강제 설정
logging.Formatter.converter = lambda *args: datetime.now(tz=ZoneInfo("Asia/Seoul")).timetuple()

# 1. 기본 Python Logger 설정
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("BukaeWorker")
TERMINAL_STAGES = {"COMPLETED", "FAILED"}
_runtime_status_context: ContextVar[dict] = ContextVar("agent_runtime_status_context", default={})


def set_runtime_status_context(**context_fields):
    context = dict(_runtime_status_context.get())
    for key, value in context_fields.items():
        if value is not None:
            context[key] = value
    _runtime_status_context.set(context)


def clear_runtime_status_context():
    _runtime_status_context.set({})


def get_runtime_status_context() -> dict:
    return dict(_runtime_status_context.get())


def _enrich_state_snapshot(extra_data: dict) -> dict:
    enriched = dict(extra_data)
    state_snapshot = enriched.get("state_snapshot")
    question = enriched.get("question")
    if state_snapshot is None and question:
        state_snapshot = {"currentQuestion": question}
    if isinstance(state_snapshot, dict):
        snapshot = dict(state_snapshot)
        if question:
            snapshot.setdefault("currentQuestion", question)
        if "state_version" in enriched:
            snapshot.setdefault("stateVersion", enriched["state_version"])
        if "workflow_version" in enriched:
            snapshot.setdefault("workflowVersion", enriched["workflow_version"])
        enriched["state_snapshot"] = snapshot
    return enriched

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
        if not settings.status_logger_enabled:
            logger.debug("status logger disabled; RabbitMQ 채널 연결을 건너뜁니다.")
            return None
        if self._connection and self._connection.is_open and self._channel and self._channel.is_open:
            return self._channel
            
        try:
            parameters = pika.URLParameters(settings.amqp_url)
            self._connection = pika.BlockingConnection(parameters)
            self._channel = self._connection.channel()
            status_dlq_name = f"{settings.rabbitmq_agent_status_queue}.dlq"

            self._channel.exchange_declare(
                exchange=settings.rabbitmq_exchange_name,
                exchange_type="topic",
                durable=True,
            )
            self._channel.exchange_declare(
                exchange=settings.rabbitmq_dlx_exchange_name,
                exchange_type="topic",
                durable=True,
            )
            self._channel.queue_declare(
                queue=status_dlq_name,
                durable=True,
            )
            
            # 큐 선언 (만약 Spring Boot가 먼저 뜨지 않아도 에러 안나도록)
            self._channel.queue_declare(
                queue=settings.rabbitmq_agent_status_queue, 
                durable=True,
                arguments={
                    "x-queue-mode": "lazy",
                    "x-dead-letter-exchange": settings.rabbitmq_dlx_exchange_name,
                    "x-dead-letter-routing-key": status_dlq_name,
                }
            )
            self._channel.queue_bind(
                queue=settings.rabbitmq_agent_status_queue,
                exchange=settings.rabbitmq_exchange_name,
                routing_key=settings.rabbitmq_agent_status_routing_key,
            )
            self._channel.queue_bind(
                queue=status_dlq_name,
                exchange=settings.rabbitmq_dlx_exchange_name,
                routing_key=status_dlq_name,
            )
            return self._channel
        except Exception as e:
            logger.debug(f"RabbitMQ Status 연결 실패: {e}")
            return None

    def _publish_payload(self, channel, payload: dict):
        channel.basic_publish(
            exchange=settings.rabbitmq_exchange_name,
            routing_key=settings.rabbitmq_agent_status_routing_key,
            body=json.dumps(payload),
            properties=pika.BasicProperties(
                delivery_mode=pika.DeliveryMode.Persistent,
                content_type='application/json'
            )
        )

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

        merged_extra_data = get_runtime_status_context()
        if extra_data:
            merged_extra_data.update(extra_data)
        merged_extra_data = _enrich_state_snapshot(merged_extra_data)

        try:
            payload = build_status_payload(job_id, stage, message, merged_extra_data)
        except Exception as e:
            logger.error(f"잘못된 agent status payload 생성 시도: stage={stage}, job_id={job_id}, extra_data={extra_data}")
            raise e
        
        is_terminal_stage = stage in TERMINAL_STAGES
        channel = self._get_channel()
        if not channel:
            logger.debug("RabbitMQ 채널이 없어 SSE 로그를 발송하지 못했습니다.")
            if is_terminal_stage:
                raise RuntimeError(f"RabbitMQ channel unavailable while publishing terminal stage: {stage}")
            return
        
        try:
            self._publish_payload(channel, payload)
        except Exception as e:
            logger.error(f"SSE Status 로그 발송 실패: {e}")
            # 재연결 유도를 위해 커넥션 초기화
            self._connection = None
            self._channel = None
            retry_channel = self._get_channel()

            if retry_channel:
                try:
                    self._publish_payload(retry_channel, payload)
                    return
                except Exception as retry_error:
                    logger.error(f"SSE Status 로그 재시도 실패: {retry_error}")
                    self._connection = None
                    self._channel = None

            if is_terminal_stage:
                raise RuntimeError(f"Failed to publish terminal stage {stage}") from e

# 싱글톤 인스턴스로 관리하여 매번 커넥션을 맺지 않도록 방지
status_logger = AgentStatusLogger()
