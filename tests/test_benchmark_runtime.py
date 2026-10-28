import asyncio
import unittest
from decimal import Decimal
from unittest.mock import patch

from src.platform.benchmark.benchmark_runtime import build_benchmark_analysis_async
from src.platform.benchmark.engines.base import BenchmarkAnalysisEngineResult


class BenchmarkRuntimeTest(unittest.TestCase):
    def test_reference_engine_result_preserves_reference_payload_only(self):
        reference_result = BenchmarkAnalysisEngineResult(
            reference_duration_sec=Decimal("84.123"),
            reference_analysis_result={"videoSummary": {"content": "ok"}},
        )

        reference_payload = reference_result.to_runtime_payload()
        self.assertIsNone(reference_payload["thumbnailStorageKey"])

        self.assertEqual(set(reference_payload), {"durationSec", "thumbnailStorageKey", "applicationAttempt", "referenceAnalysis"})
        self.assertEqual(reference_payload["durationSec"], 84.123)
        self.assertEqual(reference_payload["applicationAttempt"], 1)
        self.assertEqual(reference_payload["referenceAnalysis"], {"videoSummary": {"content": "ok"}})

    def test_obsolete_project_context_fails_closed_before_engine_resolution(self):
        with patch("src.platform.benchmark.benchmark_runtime.resolve_benchmark_analysis_engine") as resolve:
            with self.assertRaisesRegex(ValueError, "only supports REFERENCE_V1"):
                asyncio.run(
                    build_benchmark_analysis_async(
                        {
                            "projectId": "project-1",
                            "benchmarkSubmissionId": "submission-1",
                            "sourceUrl": "https://example.test/video",
                        }
                    )
                )

        resolve.assert_not_called()

    def test_reference_context_keeps_source_url_fallback_and_uuid_normalization(self):
        class FakeResult:
            def to_runtime_payload(self):
                return {"referenceAnalysis": {"videoSummary": {"content": "ok"}}}

        class FakeEngine:
            def __init__(self):
                self.context = None

            async def analyze(self, context):
                self.context = context
                return FakeResult()

        engine = FakeEngine()
        with patch(
            "src.platform.benchmark.benchmark_runtime.resolve_benchmark_analysis_engine",
            return_value=engine,
        ):
            result = asyncio.run(
                build_benchmark_analysis_async(
                    {
                        "referenceMode": "REFERENCE_V1",
                        "referenceAnalysisId": " AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA ",
                        "sourceUrl": " https://example.test/video ",
                        "normalizedSourceUrl": "   ",
                        "source": {"sourceText": "  원문\n#태그  \n\nBEGIN_YOUTUBE_DESCRIPTION\n댓글로 자료 요청\nEND_YOUTUBE_DESCRIPTION"},
                        "title": "User title must not replace provider text",
                    }
                )
            )

        self.assertEqual(engine.context.source_url, "https://example.test/video")
        self.assertEqual(engine.context.source_text, "  원문\n#태그  \n\nBEGIN_YOUTUBE_DESCRIPTION\n댓글로 자료 요청\nEND_YOUTUBE_DESCRIPTION")
        self.assertEqual(
            engine.context.reference_analysis_id,
            "AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA",
        )
        self.assertEqual(result["referenceAnalysis"]["videoSummary"]["content"], "ok")

if __name__ == "__main__":
    unittest.main()
