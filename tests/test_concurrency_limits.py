import asyncio
import time
import unittest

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
