"""
Project workflow용 Temporal worker 진입점.
"""
import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor

from temporalio.client import Client
from temporalio.worker import Worker

from src.platform.activities.benchmark_activities import (
    handle_benchmark_submission,
)
from src.platform.activities.generation_activities import (
    handle_brief_approval,
    handle_generation_request,
    handle_reference_template_preparation,
)
from src.platform.activities.planning_activities import (
    handle_brief_revision_request,
    handle_intake_submission,
    handle_planning_message,
)
from src.platform.activities.reference_intelligence_activities import (
    REFERENCE_INTELLIGENCE_TASK_QUEUE,
    analyze_common_reference,
    analyze_individual_reference,
    fetch_reference_metadata,
    generate_reference_prompt,
    delete_ai_owned_reference_work_file,
)
from src.platform.benchmark.benchmark_runtime import prewarm_analysis_runtime
from src.platform.benchmark.source_auth_health import (
    emit_source_auth_health_logs,
    source_auth_health_loop,
)
from src.platform.reference_intelligence.reference_source_reaper import (
    REFERENCE_WORKDIR_MAX_AGE_SECONDS,
    reap_expired_reference_workdirs,
)
from src.platform.contracts import REFERENCE_INTELLIGENCE_WORKER_NAME
from src.platform.workflows.project_workflow import ProjectWorkflow
from src.platform.workflows.failure_classification import classify_project_failure
from src.utils.concurrency import positive_limit_or_none
from src.utils.logging_config import configure_runtime_logging
from src.utils.metrics import (
    mark_worker_heartbeat,
    set_temporal_client_up,
    set_worker_up,
    start_metrics_server_once,
    worker_heartbeat_loop,
)
from src.utils.settings import settings

logger = logging.getLogger("BukaeTemporalWorker")

_TEMPORAL_RETRY_BACKOFF_SECONDS = (5, 10, 20, 40, 60)
_TEMPORAL_STABLE_RUNTIME_SECONDS = 30.0


async def reference_source_reaper_loop(
    *,
    logger: logging.Logger | logging.LoggerAdapter = logger,
) -> None:
    """Sweep expired Reference V1 temporary namespaces once per hour."""

    while True:
        try:
            counts = reap_expired_reference_workdirs(
                now=None,
                max_age_seconds=REFERENCE_WORKDIR_MAX_AGE_SECONDS,
            )
            logger.info(
                "Reference source reaper completed: scanned=%s eligible=%s deleted=%s skipped=%s errors=%s",
                counts.get("scanned", 0),
                counts.get("eligible", 0),
                counts.get("deleted", 0),
                counts.get("skipped", 0),
                counts.get("errors", 0),
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - defensive worker observability guard.
            logger.error(
                "Reference source reaper sweep failed; continuing: error_type=%s",
                type(exc).__name__,
            )
        await asyncio.sleep(3600)


def build_reference_intelligence_worker(client: Client) -> Worker:
    """Build the dedicated ReferenceIntelligenceAiWorker registration."""
    return Worker(
        client,
        task_queue=REFERENCE_INTELLIGENCE_TASK_QUEUE,
        workflows=[],
        activities=[
            fetch_reference_metadata,
            analyze_individual_reference,
            analyze_common_reference,
            generate_reference_prompt,
        ],
        max_concurrent_activities=positive_limit_or_none(settings.temporal_max_concurrent_activities),
        max_concurrent_activity_task_polls=positive_limit_or_none(settings.temporal_max_concurrent_activity_task_polls),
    )


async def _run_registered_workers(client: Client) -> None:
    """Run both workers as a supervised pair and cancel the sibling on loss."""

    worker = Worker(
        client,
        task_queue=settings.temporal_project_task_queue,
        workflows=[ProjectWorkflow],
        activities=[
            handle_benchmark_submission,
            handle_intake_submission,
            handle_planning_message,
            handle_brief_approval,
            handle_brief_revision_request,
            handle_generation_request,
            handle_reference_template_preparation,
            delete_ai_owned_reference_work_file,
        ],
        max_concurrent_activities=positive_limit_or_none(settings.temporal_max_concurrent_activities),
        max_concurrent_workflow_tasks=positive_limit_or_none(settings.temporal_max_concurrent_workflow_tasks),
        max_concurrent_activity_task_polls=positive_limit_or_none(settings.temporal_max_concurrent_activity_task_polls),
        max_concurrent_workflow_task_polls=positive_limit_or_none(settings.temporal_max_concurrent_workflow_task_polls),
    )
    logger.info(
        "Temporal worker 등록 완료: task_queue=%s workflows=%s activities=%s persistence_task_queue=%s",
        settings.temporal_project_task_queue,
        ["ProjectWorkflow"],
        [
            "handle_benchmark_submission",
            "handle_intake_submission",
            "handle_planning_message",
            "handle_brief_approval",
            "handle_brief_revision_request",
            "handle_generation_request",
        ],
        settings.temporal_project_persistence_task_queue,
    )
    reference_worker = build_reference_intelligence_worker(client)
    logger.info(
        "ReferenceIntelligenceAiWorker 등록 완료: task_queue=%s activities=%s",
        REFERENCE_INTELLIGENCE_TASK_QUEUE,
        [
            "fetchReferenceMetadata",
            "analyzeIndividualReference",
            "analyzeCommonReference",
            "generateReferencePrompt",
        ],
    )

    worker_tasks = [
        asyncio.create_task(worker.run(), name="project-temporal-worker"),
        asyncio.create_task(reference_worker.run(), name="reference-intelligence-worker"),
    ]
    try:
        done, _ = await asyncio.wait(worker_tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            if task.cancelled():
                raise asyncio.CancelledError()
            exception = task.exception()
            if exception is not None:
                raise exception
        raise RuntimeError("Temporal worker task exited unexpectedly")
    finally:
        for task in worker_tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*worker_tasks, return_exceptions=True)


async def _run_temporal_worker_supervisor(client_connect=None) -> None:
    """Reconnect the worker with bounded backoff while preserving cancellation."""

    client_connect = client_connect or Client.connect
    retry_index = 0
    while True:
        stable_started_at: float | None = None
        try:
            client = await client_connect(
                settings.temporal_target_host,
                namespace=settings.temporal_namespace,
            )
            set_temporal_client_up(True)
            logger.info(
                "Temporal client 연결 완료: namespace=%s",
                settings.temporal_namespace,
            )

            try:
                prewarm_result = prewarm_analysis_runtime()
                logger.info(
                    "Temporal worker startup analysis prewarm 상태: prewarmed=%s reason=%s",
                    prewarm_result.get("prewarmed"),
                    prewarm_result.get("reason", "ready"),
                )
            except Exception as exc:
                logger.warning(
                    "Temporal worker startup analysis prewarm 실패; lazy warmup으로 계속 진행: exception_type=%s",
                    type(exc).__name__,
                )

            stable_started_at = asyncio.get_running_loop().time()
            await _run_registered_workers(client)
        except asyncio.CancelledError:
            logger.info("Temporal worker supervisor cancelled")
            raise
        except Exception as exc:
            set_temporal_client_up(False)
            stable_runtime = (
                stable_started_at is not None
                and asyncio.get_running_loop().time() - stable_started_at >= _TEMPORAL_STABLE_RUNTIME_SECONDS
            )
            if stable_runtime:
                retry_index = 0
            delay = _TEMPORAL_RETRY_BACKOFF_SECONDS[min(retry_index, len(_TEMPORAL_RETRY_BACKOFF_SECONDS) - 1)]
            logger.warning(
                "Temporal worker supervisor retry: exception_type=%s stable_runtime=%s retry_in_seconds=%s",
                type(exc).__name__,
                stable_runtime,
                delay,
            )
            retry_index = min(retry_index + 1, len(_TEMPORAL_RETRY_BACKOFF_SECONDS) - 1)
            await asyncio.sleep(delay)
        finally:
            set_temporal_client_up(False)


def configure_temporal_worker_logging() -> None:
    configure_runtime_logging()


async def run_temporal_worker() -> None:
    if not settings.temporal_enabled:
        raise RuntimeError("TEMPORAL_ENABLED=false 상태에서는 Temporal worker를 실행할 수 없습니다.")

    logger.info(
        "Temporal worker 연결 시도: namespace=%s task_queue=%s persistence_task_queue=%s activity_timeout_seconds=%s persistence_timeout_seconds=%s activity_retry_max_attempts=%s persistence_retry_max_attempts=%s max_concurrent_activities=%s max_concurrent_workflow_tasks=%s activity_task_polls=%s workflow_task_polls=%s thread_pool_max_workers=%s",
        settings.temporal_namespace,
        settings.temporal_project_task_queue,
        settings.temporal_project_persistence_task_queue,
        settings.temporal_activity_start_to_close_seconds,
        settings.temporal_persistence_activity_start_to_close_seconds,
        settings.temporal_activity_retry_max_attempts,
        settings.temporal_persistence_retry_max_attempts,
        settings.temporal_max_concurrent_activities,
        settings.temporal_max_concurrent_workflow_tasks,
        settings.temporal_max_concurrent_activity_task_polls,
        settings.temporal_max_concurrent_workflow_task_polls,
        settings.bukae_worker_thread_pool_max_workers,
    )
    default_executor = ThreadPoolExecutor(
        max_workers=max(1, int(settings.bukae_worker_thread_pool_max_workers or 16)),
        thread_name_prefix="bukae-worker",
    )
    asyncio.get_running_loop().set_default_executor(default_executor)
    metrics_enabled = start_metrics_server_once()
    heartbeat_task: asyncio.Task[None] | None = None
    source_auth_health_task: asyncio.Task[None] | None = None
    reference_source_reaper_task: asyncio.Task[None] | None = None
    if metrics_enabled:
        set_worker_up(True)
        set_temporal_client_up(False)
        mark_worker_heartbeat()
        heartbeat_task = asyncio.create_task(worker_heartbeat_loop())
    try:
        emit_source_auth_health_logs(logger=logger)
    except Exception as exc:
        logger.warning(
            "Temporal worker startup source auth health check failed; continuing startup: exception_type=%s",
            type(exc).__name__,
        )
    if float(settings.source_auth_health_interval_seconds or 0.0) > 0:
        source_auth_health_task = asyncio.create_task(source_auth_health_loop(logger=logger))
    reference_source_reaper_task = asyncio.create_task(reference_source_reaper_loop(logger=logger))

    try:
        await _run_temporal_worker_supervisor()
    finally:
        set_temporal_client_up(False)
        set_worker_up(False)
        if heartbeat_task is not None:
            heartbeat_task.cancel()
        if source_auth_health_task is not None:
            source_auth_health_task.cancel()
        if reference_source_reaper_task is not None:
            reference_source_reaper_task.cancel()
        background_tasks = [
            task
            for task in (heartbeat_task, source_auth_health_task, reference_source_reaper_task)
            if task is not None
        ]
        if background_tasks:
            await asyncio.gather(*background_tasks, return_exceptions=True)
        default_executor.shutdown(wait=False, cancel_futures=True)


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
            "Temporal worker failure classified: category=%s retryable=%s exception_type=%s",
            failure["failureCategory"],
            failure["retryable"],
            type(exc).__name__,
        )
        raise


if __name__ == "__main__":
    main()
