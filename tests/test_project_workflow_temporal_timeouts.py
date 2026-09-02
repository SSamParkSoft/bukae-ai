"""Pinned Temporal test-server contract for guide-generation timeout semantics.

This suite deliberately never discovers a local or production Temporal endpoint.
Set BUKAE_TEMPORAL_TEST_SERVER_PATH to a pinned executable to run it.
"""

import asyncio
import os
import unittest
from datetime import timedelta

from temporalio import activity, workflow
from temporalio.common import RetryPolicy
from temporalio.client import WorkflowFailureError
from temporalio.exceptions import TimeoutError, TimeoutType
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker


TEST_SERVER_PATH = os.environ.get("BUKAE_TEMPORAL_TEST_SERVER_PATH", "")


@activity.defn
async def timeout_contract_activity(mode: str) -> str:
    if mode == "transient_once":
        attempt = activity.info().attempt
        if attempt == 1:
            raise RuntimeError("transient")
        return "ok"
    await asyncio.sleep(60 * 60)
    return "late"


@workflow.defn
class GenerationTimeoutContractWorkflow:
    @workflow.run
    async def run(self, request: dict[str, int | str]) -> str:
        return await workflow.execute_activity(
            timeout_contract_activity,
            str(request["mode"]),
            schedule_to_start_timeout=timedelta(seconds=int(request["scheduleToStartSeconds"])),
            start_to_close_timeout=timedelta(seconds=int(request["startToCloseSeconds"])),
            schedule_to_close_timeout=timedelta(seconds=int(request["scheduleToCloseSeconds"])),
            retry_policy=RetryPolicy(maximum_attempts=3),
        )


@unittest.skipUnless(TEST_SERVER_PATH, "pinned Temporal test server is required")
class ProjectWorkflowTemporalTimeoutTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.environment = await WorkflowEnvironment.start_time_skipping(
            test_server_existing_path=TEST_SERVER_PATH,
        )
        self.queue = f"generation-timeout-contract-{id(self)}"

    async def asyncTearDown(self):
        await self.environment.shutdown()

    async def test_no_activity_poller_surfaces_schedule_to_start_once(self):
        async with Worker(self.environment.client, task_queue=self.queue, workflows=[GenerationTimeoutContractWorkflow]):
            handle = await self.environment.client.start_workflow(
                GenerationTimeoutContractWorkflow.run,
                {
                    "mode": "never-start",
                    "scheduleToStartSeconds": 1,
                    "startToCloseSeconds": 1,
                    "scheduleToCloseSeconds": 3,
                },
                id=f"queue-timeout-{id(self)}",
                task_queue=self.queue,
            )
            with self.assertRaises(WorkflowFailureError) as raised:
                await handle.result()

        timeout = _find_timeout(raised.exception)
        self.assertIsNotNone(timeout)
        self.assertEqual(timeout.type, TimeoutType.SCHEDULE_TO_START)

    async def test_started_timeout_and_transient_retry_are_bounded(self):
        async with Worker(
            self.environment.client,
            task_queue=self.queue,
            workflows=[GenerationTimeoutContractWorkflow],
            activities=[timeout_contract_activity],
        ):
            transient = await self.environment.client.start_workflow(
                GenerationTimeoutContractWorkflow.run,
                {
                    "mode": "transient_once",
                    "scheduleToStartSeconds": 1,
                    "startToCloseSeconds": 1,
                    "scheduleToCloseSeconds": 3,
                },
                id=f"transient-{id(self)}",
                task_queue=self.queue,
            )
            self.assertEqual(await transient.result(), "ok")

            timed_out = await self.environment.client.start_workflow(
                GenerationTimeoutContractWorkflow.run,
                {
                    "mode": "started-timeout",
                    "scheduleToStartSeconds": 1,
                    "startToCloseSeconds": 1,
                    "scheduleToCloseSeconds": 3,
                },
                id=f"processing-timeout-{id(self)}",
                task_queue=self.queue,
            )
            with self.assertRaises(WorkflowFailureError) as raised:
                await timed_out.result()

        timeout = _find_timeout(raised.exception)
        self.assertIsNotNone(timeout)
        self.assertIn(timeout.type, {TimeoutType.START_TO_CLOSE, TimeoutType.SCHEDULE_TO_CLOSE})


def _find_timeout(exc: BaseException) -> TimeoutError | None:
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        if isinstance(current, TimeoutError):
            return current
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return None


if __name__ == "__main__":
    unittest.main()
