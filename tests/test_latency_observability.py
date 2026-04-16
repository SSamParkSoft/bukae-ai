import unittest

from src.platform.latency_observability import (
    attach_benchmark_latency_trace,
    attach_generation_latency_trace,
    attach_planning_latency_trace,
)


class LatencyObservabilityTest(unittest.TestCase):
    def test_attach_benchmark_latency_trace_mirrors_into_raw_payload_and_trace(self):
        result = {
            "analysisRawPayload": {},
            "evaluationTrace": {"stage": "benchmark"},
        }

        attach_benchmark_latency_trace(
            result,
            total_latency_ms=1234.56,
            source="activity+runtime",
            segments=[
                {
                    "name": "download_and_publish",
                    "latency_ms": 120.0,
                    "status": "completed",
                    "phase": "ingest",
                    "capability": "source_io",
                    "comparison_axis": "ingest",
                    "comparison_lane": "shared",
                    "taxonomy_version": "2026-04-16.benchmark-stage.v1",
                },
                {
                    "name": "deep_dive",
                    "latency_ms": 400.0,
                    "status": "completed",
                    "phase": "deep_dive",
                    "capability": "grounded_llm",
                    "comparison_axis": "deep_dive",
                    "comparison_lane": "llm",
                    "taxonomy_version": "2026-04-16.benchmark-stage.v1",
                },
            ],
        )

        self.assertEqual(result["latencyTrace"]["stage"], "benchmark")
        self.assertEqual(result["latencyTrace"]["source"], "activity+runtime")
        self.assertEqual(result["analysisRawPayload"]["latency_trace"]["total_latency_ms"], 1234.56)
        self.assertEqual(result["evaluationTrace"]["latencyTrace"]["segment_count"], 2)
        self.assertEqual(result["evaluationTrace"]["latencyTrace"]["segments"][0]["name"], "download_and_publish")
        self.assertEqual(result["evaluationTrace"]["latencyTrace"]["segments"][0]["comparison_axis"], "ingest")
        self.assertEqual(result["evaluationTrace"]["latencyTrace"]["segments"][1]["comparison_lane"], "llm")

    def test_attach_planning_latency_trace_persists_surface_and_artifacts(self):
        result = {
            "planningSurface": {"summary": "ok"},
            "planningArtifacts": {"winning_angle": {"title": "A"}},
            "evaluationTrace": {"stage": "planning"},
        }

        attach_planning_latency_trace(result, total_latency_ms=321.0)

        self.assertEqual(result["latencyTrace"]["stage"], "planning")
        self.assertIn("latency_trace", result["planningSurface"])
        self.assertIn("planning_surface", result["planningArtifacts"])
        self.assertIn("evaluation_trace", result["planningArtifacts"])
        self.assertEqual(result["planningArtifacts"]["latency_trace"]["total_latency_ms"], 321.0)

    def test_attach_generation_latency_trace_persists_guide_content_and_qa_surface(self):
        result = {
            "guideContent": {},
            "qaSurface": {"quality_gate": {"approved": True}},
            "evaluationTrace": {"stage": "generation"},
        }

        attach_generation_latency_trace(result, total_latency_ms=789.5)

        self.assertEqual(result["latencyTrace"]["stage"], "generation")
        self.assertEqual(result["qaSurface"]["latency_trace"]["total_latency_ms"], 789.5)
        self.assertIn("qa_surface", result["guideContent"])
        self.assertIn("evaluation_trace", result["guideContent"])
        self.assertEqual(result["guideContent"]["latency_trace"]["segment_count"], 1)


if __name__ == "__main__":
    unittest.main()
