import unittest

from src.utils.metrics import track_activity, track_temporal_activity
from src.utils.settings import settings


class MetricsNoopTest(unittest.IsolatedAsyncioTestCase):
    async def test_track_activity_is_safe_when_metrics_disabled(self):
        previous = settings.metrics_enabled
        settings.metrics_enabled = False
        try:
            async with track_activity("unit"):
                pass
        finally:
            settings.metrics_enabled = previous

    async def test_track_temporal_activity_preserves_wrapped_function_name(self):
        @track_temporal_activity("unit")
        async def sample_activity() -> str:
            return "ok"

        self.assertEqual(sample_activity.__name__, "sample_activity")
        self.assertEqual(await sample_activity(), "ok")
