"""
일반 레퍼런스 분석과 reference ideation용 Temporal worker 진입점.
"""
import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor

from temporalio.client import Client
from temporalio.worker import Worker

from src.platform.activities.reference_intelligence_activities import (
    REFERENCE_INTELLIGENCE_TASK_QUEUE,
    analyze_individual_reference,
    fetch_reference_metadata,
    cleanup_reference_prepared_source,
)
from src.platform.reference_ideation.activities import analyze_reference_ideation
from src.platform.benchmark.gemini_client import initialize_gemini_client, shutdown_gemini_client
from src.platform.benchmark.video_transfer_storage import (
    reap_video_transfer_slots,
    validate_video_transfer_storage,
)
from src.platform.benchmark.source_auth_health import (
    emit_source_auth_health_logs,
    source_auth_health_loop,
)
from src.platform.reference_intelligence.reference_source_reaper import (
    REFERENCE_WORKDIR_MAX_AGE_SECONDS,
    reap_expired_reference_workdirs,
)
from src.platform.contracts import REFERENCE_INTELLIGENCE_WORKER_NAME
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


async def video_transfer_reaper_loop() -> None:
    """Recover crashed transfers every minute without touching active leases."""
    while True:
        await asyncio.sleep(60)
        try:
            counts = reap_video_transfer_slots()
            logger.info("Video transfer reaper completed: deleted=%s skipped=%s errors=%s", counts["deleted"], counts["skipped"], counts["errors"])
        except Exception as exc:
            logger.error("Video transfer reaper failed: error_type=%s", type(exc).__name__)


def build_reference_intelligence_worker(client: Client) -> Worker:
    """Build the dedicated ReferenceIntelligenceAiWorker registration."""
    return Worker(
        client,
        task_queue=REFERENCE_INTELLIGENCE_TASK_QUEUE,
        workflows=[],
        activities=[
            fetch_reference_metadata,
            cleanup_reference_prepared_source,
            analyze_individual_reference,
            analyze_reference_ideation,
        ],
        max_concurrent_activities=positive_limit_or_none(settings.temporal_max_concurrent_activities),
        max_concurrent_activity_task_polls=positive_limit_or_none(settings.temporal_max_concurrent_activity_task_polls),
    )


async def _run_registered_workers(client: Client) -> None:
    """Run the current reference activity worker under the reconnect supervisor."""

    reference_worker = build_reference_intelligence_worker(client)
    logger.info(
        "ReferenceIntelligenceAiWorker 등록 완료: task_queue=%s activities=%s",
        REFERENCE_INTELLIGENCE_TASK_QUEUE,
        [
            "fetchReferenceMetadata",
            "analyzeIndividualReference",
            "analyzeReferenceIdeation",
        ],
    )

    await reference_worker.run()
    raise RuntimeError("Temporal worker task exited unexpectedly")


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

    # Mount/access validation must precede client initialization and readiness.
    validate_video_transfer_storage()

    logger.info(
        "Temporal worker 연결 시도: namespace=%s task_queue=%s max_concurrent_activities=%s activity_task_polls=%s thread_pool_max_workers=%s",
        settings.temporal_namespace,
        REFERENCE_INTELLIGENCE_TASK_QUEUE,
        settings.temporal_max_concurrent_activities,
        settings.temporal_max_concurrent_activity_task_polls,
        settings.bukae_worker_thread_pool_max_workers,
    )
    default_executor = ThreadPoolExecutor(
        max_workers=max(1, int(settings.bukae_worker_thread_pool_max_workers or 16)),
        thread_name_prefix="bukae-worker",
    )
    heartbeat_task: asyncio.Task[None] | None = None
    source_auth_health_task: asyncio.Task[None] | None = None
    reference_source_reaper_task: asyncio.Task[None] | None = None
    video_transfer_reaper_task: asyncio.Task[None] | None = None
    asyncio.get_running_loop().set_default_executor(default_executor)
    try:
        initialize_gemini_client()
        metrics_enabled = start_metrics_server_once()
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
        video_transfer_reaper_task = asyncio.create_task(video_transfer_reaper_loop())

        await _run_temporal_worker_supervisor()
    finally:
        set_temporal_client_up(False)
        set_worker_up(False)
        background_tasks = [
            task
            for task in (heartbeat_task, source_auth_health_task, reference_source_reaper_task, video_transfer_reaper_task)
            if task is not None
        ]
        await shutdown_gemini_client(background_tasks)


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
