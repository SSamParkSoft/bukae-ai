"""
Project workflow용 Temporal worker 진입점.
"""
import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from temporalio.client import Client
from temporalio.worker import Worker

from src.platform.activities.benchmark_activities import (
    handle_benchmark_submission,
    handle_reference_selection,
)
from src.platform.activities.generation_activities import (
    handle_brief_approval,
    handle_generation_request,
)
from src.platform.activities.planning_activities import (
    handle_brief_revision_request,
    handle_category_selection,
    handle_intake_submission,
    handle_planning_message,
)
from src.platform.benchmark.benchmark_runtime import prewarm_analysis_runtime
from src.platform.workflows.project_workflow import ProjectWorkflow
from src.platform.workflows.failure_classification import classify_project_failure
from src.utils.settings import settings

LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
logging.Formatter.converter = lambda *args: datetime.now(tz=ZoneInfo("Asia/Seoul")).timetuple()
logger = logging.getLogger("BukaeTemporalWorker")


def configure_temporal_worker_logging() -> None:
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    root_logger = logging.getLogger()

    if not root_logger.handlers:
        logging.basicConfig(level=level, format=LOG_FORMAT)
    else:
        root_logger.setLevel(level)
        for handler in root_logger.handlers:
            handler.setLevel(level)
            if handler.formatter is None:
                handler.setFormatter(logging.Formatter(LOG_FORMAT))

    logger.setLevel(level)
    logging.getLogger("temporalio").setLevel(level)


async def run_temporal_worker() -> None:
    if not settings.temporal_enabled:
        raise RuntimeError("TEMPORAL_ENABLED=false 상태에서는 Temporal worker를 실행할 수 없습니다.")

    logger.info(
        "Temporal worker 연결 시도: target=%s namespace=%s task_queue=%s persistence_task_queue=%s activity_timeout_seconds=%s persistence_timeout_seconds=%s activity_retry_max_attempts=%s persistence_retry_max_attempts=%s",
        settings.temporal_target_host,
        settings.temporal_namespace,
        settings.temporal_project_task_queue,
        settings.temporal_project_persistence_task_queue,
        settings.temporal_activity_start_to_close_seconds,
        settings.temporal_persistence_activity_start_to_close_seconds,
        settings.temporal_activity_retry_max_attempts,
        settings.temporal_persistence_retry_max_attempts,
    )
    client = await Client.connect(
        settings.temporal_target_host,
        namespace=settings.temporal_namespace,
    )
    logger.info(
        "Temporal client 연결 완료: target=%s namespace=%s",
        settings.temporal_target_host,
        settings.temporal_namespace,
    )

    try:
        prewarm_result = prewarm_analysis_runtime()
        logger.info(
            "Temporal worker startup analysis prewarm 상태: prewarmed=%s reason=%s ray_initialized=%s",
            prewarm_result.get("prewarmed"),
            prewarm_result.get("reason", "ready"),
            prewarm_result.get("ray_initialized"),
        )
    except Exception as exc:
        logger.warning("Temporal worker startup analysis prewarm 실패; lazy warmup으로 계속 진행: %s", exc)

    worker = Worker(
        client,
        task_queue=settings.temporal_project_task_queue,
        workflows=[ProjectWorkflow],
        activities=[
            handle_benchmark_submission,
            handle_reference_selection,
            handle_category_selection,
            handle_intake_submission,
            handle_planning_message,
            handle_brief_approval,
            handle_brief_revision_request,
            handle_generation_request,
        ],
    )
    logger.info(
        "Temporal worker 등록 완료: task_queue=%s workflows=%s activities=%s persistence_task_queue=%s",
        settings.temporal_project_task_queue,
        ["ProjectWorkflow"],
        [
            "handle_benchmark_submission",
            "handle_reference_selection",
            "handle_category_selection",
            "handle_intake_submission",
            "handle_planning_message",
            "handle_brief_approval",
            "handle_brief_revision_request",
            "handle_generation_request",
        ],
        settings.temporal_project_persistence_task_queue,
    )

    await worker.run()


def main() -> None:
    configure_temporal_worker_logging()
    logger.info(
        "Temporal worker bootstrap 시작: enabled=%s log_level=%s",
        settings.temporal_enabled,
        settings.log_level,
    )
    try:
        asyncio.run(run_temporal_worker())
    except Exception as exc:
        failure = classify_project_failure(exc)
        logger.error(
            "Temporal worker failure classified: category=%s retryable=%s summary=%s",
            failure["failureCategory"],
            failure["retryable"],
            failure["summary"],
        )
        logger.exception("Temporal worker 비정상 종료")
        raise


if __name__ == "__main__":
    main()
