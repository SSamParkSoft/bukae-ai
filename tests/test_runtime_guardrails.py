import tempfile
import unittest
from pathlib import Path

from src.utils.runtime_guardrails import inspect_runtime_guardrails


class RuntimeGuardrailsTest(unittest.TestCase):
    def test_inspect_runtime_guardrails_returns_ok_when_thresholds_are_safe(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            report = inspect_runtime_guardrails(
                temp_dir=temp_dir,
                local_vlm_enabled=False,
                local_vlm_model_name="",
                min_free_gb=0.001,
                max_cache_gb=5.0,
            )

        self.assertEqual(report["status"], "ok")
        self.assertFalse(report["warnings"])

    def test_inspect_runtime_guardrails_warns_when_vlm_enabled_without_model(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir) / "framebank"
            cache_dir.mkdir(parents=True, exist_ok=True)
            (cache_dir / "sample.bin").write_bytes(b"x" * 1024)

            report = inspect_runtime_guardrails(
                temp_dir=temp_dir,
                local_vlm_enabled=True,
                local_vlm_model_name="",
                min_free_gb=0.001,
                max_cache_gb=0.0,
            )

        self.assertEqual(report["status"], "warn")
        self.assertTrue(report["warnings"])
        self.assertTrue(any("LOCAL_VLM_ENABLED=true" in item for item in report["warnings"]))
        self.assertTrue(any("LOCAL_VLM_ENABLED=false" in item for item in report["recommendations"]))


if __name__ == "__main__":
    unittest.main()
