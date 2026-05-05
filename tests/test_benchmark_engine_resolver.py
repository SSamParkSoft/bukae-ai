import unittest
from unittest.mock import patch

from src.platform.benchmark.engine_resolver import (
    configured_benchmark_analysis_engine_name,
    resolve_benchmark_analysis_engine,
)


class BenchmarkEngineResolverTest(unittest.TestCase):
    def test_legacy_quant_returns_none_for_existing_runtime_path(self):
        with patch("src.platform.benchmark.engine_resolver.settings.benchmark_analysis_engine", "legacy_quant"):
            self.assertEqual(configured_benchmark_analysis_engine_name(), "legacy_quant")
            self.assertIsNone(resolve_benchmark_analysis_engine())

    def test_gemini_direct_resolves_engine(self):
        with patch("src.platform.benchmark.engine_resolver.settings.benchmark_analysis_engine", "gemini_direct"):
            engine = resolve_benchmark_analysis_engine()

        self.assertEqual(engine.__class__.__name__, "GeminiDirectBenchmarkAnalysisEngine")

    def test_unknown_engine_is_rejected(self):
        with patch("src.platform.benchmark.engine_resolver.settings.benchmark_analysis_engine", "fallback_magic"):
            with self.assertRaisesRegex(ValueError, "Unsupported BENCHMARK_ANALYSIS_ENGINE"):
                configured_benchmark_analysis_engine_name()


if __name__ == "__main__":
    unittest.main()
