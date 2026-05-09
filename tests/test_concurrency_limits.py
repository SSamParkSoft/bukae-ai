import asyncio
import time
import unittest
from unittest.mock import AsyncMock, patch

from src.agent.llm_client import GeminiClient
from src.utils.concurrency import async_concurrency_limit, thread_concurrency_limit


class ConcurrencyLimitTest(unittest.TestCase):
    def test_async_concurrency_limit_serializes_when_limit_is_one(self):
        active = 0
        max_active = 0

        async def run_task():
            nonlocal active, max_active
            async with async_concurrency_limit("test.async.limit", 1):
                active += 1
                max_active = max(max_active, active)
                await asyncio.sleep(0.01)
                active -= 1

        async def run_all():
            await asyncio.gather(*(run_task() for _ in range(3)))

        asyncio.run(run_all())

        self.assertEqual(max_active, 1)

    def test_thread_concurrency_limit_serializes_when_limit_is_one(self):
        active = 0
        max_active = 0

        def run_task():
            nonlocal active, max_active
            with thread_concurrency_limit("test.thread.limit", 1):
                active += 1
                max_active = max(max_active, active)
                time.sleep(0.01)
                active -= 1

        async def run_all():
            await asyncio.gather(*(asyncio.to_thread(run_task) for _ in range(3)))

        asyncio.run(run_all())

        self.assertEqual(max_active, 1)

    def test_llm_client_passes_route_to_async_generation(self):
        client = GeminiClient(model_name="gemini-test")

        async def run_call():
            with patch.object(client, "_generate_content_async", new_callable=AsyncMock) as generate_mock:
                generate_mock.return_value.text = '{"answer": "ok"}'
                await client.generate_json_structured_async(
                    "system",
                    "prompt",
                    {"type": "object", "properties": {"answer": {"type": "string"}}},
                    route="fast",
                    prompt_name="test_prompt",
                )
                return generate_mock.call_args.kwargs

        kwargs = asyncio.run(run_call())

        self.assertEqual(kwargs["route"], "fast")
