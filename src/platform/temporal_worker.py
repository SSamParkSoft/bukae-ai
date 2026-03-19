"""
Project workflow용 Temporal worker 진입점.
"""
import asyncio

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
from src.platform.workflows.project_workflow import ProjectWorkflow
from src.utils.settings import settings


async def run_temporal_worker() -> None:
    if not settings.temporal_enabled:
        raise RuntimeError("TEMPORAL_ENABLED=false 상태에서는 Temporal worker를 실행할 수 없습니다.")

    client = await Client.connect(
        settings.temporal_target_host,
        namespace=settings.temporal_namespace,
    )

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

    await worker.run()


def main() -> None:
    asyncio.run(run_temporal_worker())


if __name__ == "__main__":
    main()
