import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.platform.benchmark.engine_resolver import (
    configured_benchmark_analysis_engine_name,
    resolve_benchmark_analysis_engine,
)
from src.utils.settings import Settings


class BenchmarkEngineResolverTest(unittest.TestCase):
    def test_analysis_model_defaults_to_gemini_3_8_flash(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = Settings(_env_file=None)

        self.assertEqual(settings.benchmark_analysis_model_name, "gemini-3.8-flash")
        self.assertEqual(settings.benchmark_analysis_thinking_level, "low")

    def test_explicit_analysis_model_overrides_default(self):
        # Preserve deployment overrides; changing the default must not pin runtime choice.
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text("BENCHMARK_ANALYSIS_MODEL_NAME=dotenv-model\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(
                    Settings(_env_file=env_file).benchmark_analysis_model_name, "dotenv-model"
                )
                with patch.dict(os.environ, {"BENCHMARK_ANALYSIS_MODEL_NAME": "runtime-model"}):
                    self.assertEqual(
                        Settings(_env_file=env_file).benchmark_analysis_model_name, "runtime-model"
                    )

    def test_empty_setting_defaults_to_gemini_direct(self):
        with patch("src.platform.benchmark.engine_resolver.settings.benchmark_analysis_engine", ""):
            self.assertEqual(configured_benchmark_analysis_engine_name(), "gemini_direct")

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
