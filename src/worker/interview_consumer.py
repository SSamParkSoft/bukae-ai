"""
Epic 4 Consumer: Interview Consumer (유저 응답 데몬)
===================================================
유저가 프론트엔드를 통해 Spring Boot 서버로 응답(문자열)을 전송하면,
Spring Boot는 이 응답을 `agent.interview.queue` RabbitMQ 채널로 발행합니다.
이 스크립트는 해당 큐를 리스닝하다가, 멈춰선 LangGraph 프로세스를 재개(Resume)시킵니다.
"""
import json
import time
import traceback

import pika

from src.agent.runtime_registry import get_job_terminal_status
from src.utils.agent_command_payload import AgentInterviewCommandPayload
from src.utils.settings import settings
from src.utils.status_logger import (
    clear_runtime_status_context,
    status_logger,
    logger,
    set_runtime_status_context,
)

_RECOVERY_SUPPRESSION_WINDOW_SECONDS = 30.0
_LATEST_MESSAGE_CURSOR: dict[str, dict[str, object]] = {}


def _read_snapshot_value(snapshot: dict | None, *keys: str):
    payload = dict(snapshot or {})
    for key in keys:
        value = payload.get(key)
        if value is not None:
            return value
    return None


def _snapshot_is_terminal(state_snapshot: dict | None) -> bool:
    snapshot = dict(state_snapshot or {})
    run_metadata = dict(snapshot.get("runMetadata") or snapshot.get("run_metadata") or {})
    terminal_status = str(run_metadata.get("terminal_status", "")).strip().upper()
    if terminal_status in {"COMPLETED", "FAILED"}:
        return True
    job_status = str(_read_snapshot_value(snapshot, "jobStatus", "job_status") or "").strip().upper()
    if job_status in {"COMPLETED", "FAILED"}:
        return True
    current_stage = str(_read_snapshot_value(snapshot, "currentStage", "current_stage") or "").strip().upper()
    if current_stage in {"COMPLETED", "FAILED"}:
        return True
    if snapshot.get("hasError") or snapshot.get("has_error"):
        return True
    if _read_snapshot_value(snapshot, "guideUrl", "guide_url") and _read_snapshot_value(snapshot, "scriptUrl", "script_url"):
        return True
    return bool(
        (snapshot.get("finalFilmingGuide") or snapshot.get("final_filming_guide"))
        and (snapshot.get("finalScript") or snapshot.get("final_script"))
    )


def _remember_message_cursor(
    job_id: str,
    trigger_type: str,
    state_version: int | None,
    command_version: int | None,
) -> None:
    _LATEST_MESSAGE_CURSOR[job_id] = {
        "trigger_type": trigger_type,
        "state_version": int(state_version or 0),
        "command_version": int(command_version or 0),
        "seen_at": time.time(),
    }


def _clear_message_cursor_cache() -> None:
    _LATEST_MESSAGE_CURSOR.clear()


def _should_skip_message(
    job_id: str,
    trigger_type: str,
    state_snapshot: dict | None,
    state_version: int | None,
    command_version: int | None,
) -> bool:
    terminal_status = get_job_terminal_status(job_id)
    if terminal_status:
        logger.info(f"[{job_id}] 📴 [InterviewConsumer] 이미 {terminal_status}로 종료된 job이라 중복 메시지를 무시합니다.")
        return True
    if _snapshot_is_terminal(state_snapshot):
        logger.info(f"[{job_id}] 📴 [InterviewConsumer] 이미 종료된 스냅샷이라 중복 메시지를 무시합니다.")
        return True

    latest = _LATEST_MESSAGE_CURSOR.get(job_id)
    if not latest:
        return False

    incoming_command_version = int(command_version or 0)
    incoming_state_version = int(state_version or 0)
    latest_command_version = int(latest.get("command_version") or 0)
    latest_state_version = int(latest.get("state_version") or 0)
    latest_trigger_type = str(latest.get("trigger_type") or "")
    seen_at = float(latest.get("seen_at") or 0.0)

    if incoming_command_version < latest_command_version:
        logger.info(
            f"[{job_id}] 📴 [InterviewConsumer] 더 최신 command_version={latest_command_version}를 이미 처리해 "
            f"stale 메시지(command_version={incoming_command_version})를 무시합니다."
        )
        return True
    if incoming_command_version == latest_command_version and incoming_state_version < latest_state_version:
        logger.info(
            f"[{job_id}] 📴 [InterviewConsumer] 더 최신 state_version={latest_state_version}를 이미 처리해 "
            f"stale 메시지(state_version={incoming_state_version})를 무시합니다."
        )
        return True
    if (
        trigger_type == "recovery"
        and latest_trigger_type == "user_answer"
        and (time.time() - seen_at) < _RECOVERY_SUPPRESSION_WINDOW_SECONDS
    ):
        logger.info(f"[{job_id}] 📴 [InterviewConsumer] 직전 유저 답변 처리 직후 도착한 recovery 메시지를 무시합니다.")
        return True
    return False


def _safe_basic_nack(ch, delivery_tag) -> None:
    if getattr(ch, "is_open", False):
        ch.basic_nack(delivery_tag=delivery_tag, requeue=False)
        return
    logger.warning("[InterviewConsumer] 채널이 이미 닫혀 있어 nack를 생략합니다.")

def process_user_answer(
    job_id: str,
    user_answer: str | None,
    state_snapshot: dict | None = None,
    state_version: int | None = None,
    command_version: int | None = None,
    workflow_version: str | None = None,
    trigger_type: str = "user_answer",
    *,
    status_logger_obj=status_logger,
    resume_agent_workflow_fn=None,
):
    """
    RabbitMQ 채널에서 꺼낸 유저 응답을 바탕으로 LangGraph Checkpoint를 찾아
    Resume(재개) 트리거를 쏘아주는 로직입니다.
    
    [주의] 
    이 모듈은 LangGraph의 `workflow.py`가 완성된 이후 구현됩니다.
    여기서는 해당 진입 함수(`resume_graph`)를 import 하여 호출하는 껍데기만 마련해둡니다.
    """
    if trigger_type == "user_answer":
        logger.info(f"[{job_id}] 📨 [InterviewConsumer] 유저 답변 수신: {user_answer}")
    else:
        logger.info(f"[{job_id}] 📨 [InterviewConsumer] {trigger_type} 트리거 수신")
    if _should_skip_message(job_id, trigger_type, state_snapshot, state_version, command_version):
        return
    set_runtime_status_context(
        state_version=state_version,
        command_version=command_version,
        workflow_version=workflow_version,
    )
    try:
        if trigger_type == "user_answer":
            status_logger_obj.push_log(job_id, "ANALYZING", "✅ 유저 답변이 성공적으로 AI 엔진에 전달되었습니다. 워크플로를 재개합니다...")
        else:
            status_logger_obj.push_log(job_id, "ANALYZING", "♻️ 마지막 체크포인트부터 워크플로를 복구합니다...")
        if resume_agent_workflow_fn is None:
            from src.agent.workflow import resume_agent_workflow as resume_agent_workflow_fn

        resume_agent_workflow_fn(
            job_id,
            user_answer,
            state_snapshot,
            state_version,
            command_version,
            workflow_version,
            trigger_type=trigger_type,
        )
        _remember_message_cursor(job_id, trigger_type, state_version, command_version)
    except Exception as e:
        logger.error(f"[{job_id}] ❌ 랭그래프 Resume 중 치명적 오류: {e}")
        logger.error(traceback.format_exc())
        status_logger_obj.push_log(job_id, "FAILED", f"❌ 유저 답변을 처리하는 도중 엔진 에러가 발생했습니다: {e}")
        raise
    finally:
        clear_runtime_status_context()


def handle_interview_message(body: bytes, *, process_user_answer_fn=process_user_answer):
    payload = AgentInterviewCommandPayload.model_validate_json(body.decode("utf-8"))

    process_user_answer_fn(
        payload.job_id,
        payload.answer,
        dict(payload.state_snapshot),
        payload.state_version,
        payload.command_version,
        payload.workflow_version,
        payload.trigger_type,
    )

def start_interview_consumer():
    """RabbitMQ `agent.interview.queue` 데몬 루프"""
    while True:
        connection = None
        try:
            parameters = pika.URLParameters(settings.amqp_url)
            connection = pika.BlockingConnection(parameters)
            channel = connection.channel()

            queue_name = settings.rabbitmq_agent_interview_queue
            channel.queue_declare(
                queue=queue_name,
                durable=True,
                arguments={
                    "x-queue-mode": "lazy",
                    "x-dead-letter-exchange": "studio.dlx",
                    "x-dead-letter-routing-key": f"{queue_name}.dlq"
                }
            )

            def callback(ch, method, properties, body):
                try:
                    handle_interview_message(body)
                    ch.basic_ack(delivery_tag=method.delivery_tag)
                except Exception as e:
                    logger.error(f"[InterviewConsumer] 메시지 처리 실패: {str(e)}")
                    _safe_basic_nack(ch, method.delivery_tag)

            channel.basic_qos(prefetch_count=1)
            channel.basic_consume(queue=queue_name, on_message_callback=callback)

            logger.info(f"[*] Interview Consumer 데몬 대기열 진입 완료 -> {queue_name} 큐 리스닝 중...")
            channel.start_consuming()

        except KeyboardInterrupt:
            logger.info("[InterviewConsumer] 강제 종료 시그널 수신. 컨슈머를 중단합니다.")
            return
        except pika.exceptions.AMQPConnectionError as e:
            logger.warning(f"[InterviewConsumer] RabbitMQ 연결 유실 혹은 거부됨. 5초 뒤 재시도... ({e})")
            time.sleep(5)
        except Exception as e:
            logger.error(f"[InterviewConsumer] RabbitMQ 연결 오류: {e}")
            time.sleep(5)
        finally:
            if connection and not connection.is_closed:
                connection.close()

# 직접 실행용 엔트리 포인트
if __name__ == "__main__":
    start_interview_consumer()
