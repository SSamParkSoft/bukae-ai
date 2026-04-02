"""
RabbitMQ control queue publisher.

UI 진행 로그는 status queue로, 운영 제어/체크포인트 이벤트는 control queue로 보냅니다.
"""
import json
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from typing import Callable, Optional
from zoneinfo import ZoneInfo

import pika

from src.utils.agent_control_payload import build_control_payload
from src.utils.settings import settings
from src.utils.status_logger import logger, get_runtime_status_context

logging_converter = lambda *args: datetime.now(tz=ZoneInfo("Asia/Seoul")).timetuple()


class AgentControlLogger:
    def __init__(self):
        self._connection: Optional[pika.BlockingConnection] = None
        self._channel = None
        self._retry_cooldown_seconds = 5.0
        self._next_retry_at = 0.0
        self._last_connection_error: str | None = None
        self._last_channel_unavailable_warning_at = 0.0

    def __getstate__(self):
        state = self.__dict__.copy()
        state["_connection"] = None
        state["_channel"] = None
        state["_next_retry_at"] = 0.0
        state["_last_connection_error"] = None
        state["_last_channel_unavailable_warning_at"] = 0.0
        return state

    def __setstate__(self, state):
        self.__dict__.update(state)

    def _get_channel(self):
        if not settings.status_logger_enabled:
            logger.debug("control logger disabled; RabbitMQ control 채널 연결을 건너뜁니다.")
            return None
        if self._connection and self._connection.is_open and self._channel and self._channel.is_open:
            return self._channel

        now = time.monotonic()
        if now < self._next_retry_at:
            return None

        try:
            parameters = pika.URLParameters(settings.amqp_url)
            self._connection = pika.BlockingConnection(parameters)
            self._channel = self._connection.channel()
            control_dlq_name = f"{settings.rabbitmq_agent_control_queue}.dlq"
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
                queue=control_dlq_name,
                durable=True,
            )
            self._channel.queue_declare(
                queue=settings.rabbitmq_agent_control_queue,
                durable=True,
                arguments={
                    "x-queue-mode": "lazy",
                    "x-dead-letter-exchange": settings.rabbitmq_dlx_exchange_name,
                    "x-dead-letter-routing-key": control_dlq_name,
                },
            )
            self._channel.queue_bind(
                queue=settings.rabbitmq_agent_control_queue,
                exchange=settings.rabbitmq_exchange_name,
                routing_key=settings.rabbitmq_agent_control_routing_key,
            )
            self._channel.queue_bind(
                queue=control_dlq_name,
                exchange=settings.rabbitmq_dlx_exchange_name,
                routing_key=control_dlq_name,
            )
            self._next_retry_at = 0.0
            self._last_connection_error = None
            return self._channel
        except Exception as exc:
            error_message = str(exc)
            if error_message != self._last_connection_error:
                logger.debug(f"RabbitMQ Control 연결 실패: {exc}")
            self._last_connection_error = error_message
            self._next_retry_at = now + self._retry_cooldown_seconds
            return None

    def push_event(
        self,
        *,
        event_type: str,
        job_id: str,
        run_id: str,
        command_version: int,
        extra_data: dict | None = None,
    ) -> None:
        merged_extra = get_runtime_status_context()
        if extra_data:
            merged_extra.update(extra_data)

        payload = build_control_payload(
            event_type=event_type,
            job_id=job_id,
            run_id=run_id,
            command_version=command_version,
            extra_data=merged_extra,
        )

        channel = self._get_channel()
        if not channel:
            now = time.monotonic()
            if now >= self._next_retry_at or (now - self._last_channel_unavailable_warning_at) >= self._retry_cooldown_seconds:
                logger.debug("RabbitMQ control 채널이 없어 control event를 발송하지 못했습니다.")
                self._last_channel_unavailable_warning_at = now
            else:
                logger.debug("RabbitMQ control 채널이 아직 unavailable 상태입니다.")
            return

        try:
            channel.basic_publish(
                exchange=settings.rabbitmq_exchange_name,
                routing_key=settings.rabbitmq_agent_control_routing_key,
                body=json.dumps(payload),
                properties=pika.BasicProperties(
                    delivery_mode=pika.DeliveryMode.Persistent,
                    content_type="application/json",
                ),
            )
        except Exception as exc:
            logger.error(f"Control event 발송 실패: {exc}")
            self._connection = None
            self._channel = None
            retry_channel = self._get_channel()
            if retry_channel:
                retry_channel.basic_publish(
                    exchange=settings.rabbitmq_exchange_name,
                    routing_key=settings.rabbitmq_agent_control_routing_key,
                    body=json.dumps(payload),
                    properties=pika.BasicProperties(
                        delivery_mode=pika.DeliveryMode.Persistent,
                        content_type="application/json",
                    ),
                )


class ControlHeartbeatLoop:
    def __init__(
        self,
        *,
        job_id: str,
        run_id: str,
        command_version: int,
        payload_supplier: Callable[[], dict],
        interval_seconds: int,
        logger_obj: AgentControlLogger,
    ):
        self.job_id = job_id
        self.run_id = run_id
        self.command_version = command_version
        self.payload_supplier = payload_supplier
        self.interval_seconds = max(1, interval_seconds)
        self.logger = logger_obj
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._thread.join(timeout=2)

    def _run(self) -> None:
        while not self._stop_event.wait(self.interval_seconds):
            try:
                self.logger.push_event(
                    event_type="HEARTBEAT",
                    job_id=self.job_id,
                    run_id=self.run_id,
                    command_version=self.command_version,
                    extra_data=self.payload_supplier(),
                )
            except Exception as exc:  # pragma: no cover - defensive logging
                logger.warning(f"[{self.job_id}] heartbeat event 발송 실패: {exc}")


@contextmanager
def control_heartbeat_guard(
    *,
    job_id: str,
    run_id: str,
    command_version: int,
    payload_supplier: Callable[[], dict],
    interval_seconds: int | None = None,
    logger_obj: AgentControlLogger | None = None,
):
    heartbeat = ControlHeartbeatLoop(
        job_id=job_id,
        run_id=run_id,
        command_version=command_version,
        payload_supplier=payload_supplier,
        interval_seconds=interval_seconds or settings.control_heartbeat_interval_seconds,
        logger_obj=logger_obj or control_logger,
    )
    heartbeat.start()
    try:
        yield heartbeat
    finally:
        heartbeat.stop()


control_logger = AgentControlLogger()


__all__ = ["control_logger", "control_heartbeat_guard", "AgentControlLogger"]
