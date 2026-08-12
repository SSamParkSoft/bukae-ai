import importlib.util
import json
import logging
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.platform.benchmark.workflow_logging import log_benchmark_workflow
from src.utils.logging_config import (
    BukaeConsoleFormatter,
    BukaeJsonFormatter,
    configure_runtime_logging,
)
from src.utils.settings import settings

_PRETTY_STREAM_PATH = Path(__file__).resolve().parents[1] / "scripts" / "pretty_json_log_stream.py"
_PRETTY_STREAM_SPEC = importlib.util.spec_from_file_location("pretty_json_log_stream", _PRETTY_STREAM_PATH)
pretty_json_log_stream = importlib.util.module_from_spec(_PRETTY_STREAM_SPEC)
assert _PRETTY_STREAM_SPEC.loader is not None
_PRETTY_STREAM_SPEC.loader.exec_module(pretty_json_log_stream)


class LoggingConfigTest(unittest.TestCase):
    def test_formatter_appends_stable_extra_fields(self):
        record = logging.LogRecord(
            "BukaeWorker",
            logging.INFO,
            "worker.py",
            10,
            "benchmark analysis completed",
            (),
            None,
        )
        record.project_id = "project-1"
        record.duration_ms = 123.45
        record.retryable = False
        record.payload = {"stage": "completed"}

        line = BukaeConsoleFormatter(colorize=False).format(record)

        self.assertIn("benchmark analysis completed", line)
        self.assertIn("duration_ms=123.45", line)
        self.assertIn('payload={"stage":"completed"}', line)
        self.assertIn("project_id=project-1", line)
        self.assertIn("retryable=false", line)

    def test_formatter_can_colorize_console_output(self):
        record = logging.LogRecord(
            "BukaeTemporalWorker",
            logging.ERROR,
            "worker.py",
            10,
            "worker failed",
            (),
            None,
        )

        line = BukaeConsoleFormatter(colorize=True).format(record)

        self.assertIn("\033[", line)
        self.assertIn("BukaeTemporalWorker", line)
        self.assertIn("ERROR", line)

    def test_json_formatter_emits_stable_fields_and_extras(self):
        record = logging.LogRecord(
            "BukaeWorker",
            logging.INFO,
            "worker.py",
            10,
            "benchmark analysis completed",
            (),
            None,
        )
        record.project_id = "project-1"
        record.duration_ms = 123.45
        record.retryable = False
        record.payload = {"stage": "completed"}

        line = BukaeJsonFormatter().format(record)
        payload = json.loads(line)

        self.assertEqual(payload["logger"], "BukaeWorker")
        self.assertEqual(payload["level"], "INFO")
        self.assertEqual(payload["message"], "benchmark analysis completed")
        self.assertTrue(payload["timestamp"].endswith("+09:00"))
        self.assertEqual(payload["project_id"], "project-1")
        self.assertEqual(payload["duration_ms"], 123.45)
        self.assertFalse(payload["retryable"])
        self.assertEqual(payload["payload"], {"stage": "completed"})

    def test_benchmark_workflow_log_extra_is_json_serializable(self):
        logger = logging.getLogger("benchmark-workflow-test")
        record = None

        class CaptureHandler(logging.Handler):
            def emit(self, captured_record: logging.LogRecord) -> None:
                nonlocal record
                record = captured_record

        handler = CaptureHandler()
        logger.handlers = [handler]
        logger.propagate = False
        logger.setLevel(logging.INFO)

        log_benchmark_workflow(
            logger,
            message="나레이션 영상으로 판단",
            step="pipeline_route_decision",
            project_id="project-1",
            benchmark_submission_id="submission-1",
            pipeline_route="mixed_narration_subtitle",
        )

        self.assertIsNotNone(record)
        line = BukaeJsonFormatter().format(record)
        payload = json.loads(line)
        self.assertTrue(payload["benchmark_workflow"])
        self.assertEqual(payload["benchmark_step"], "pipeline_route_decision")
        self.assertEqual(payload["pipeline_route"], "mixed_narration_subtitle")
        self.assertIn("나레이션 영상으로 판단", payload["message"])

    def test_reference_validation_event_serializes_only_safe_metadata(self):
        record = logging.LogRecord(
            "BukaeWorker", logging.INFO, "worker.py", 10,
            "[BenchmarkWorkflow] Reference V1 result validation failed", (), None,
        )
        record.benchmark_workflow = True
        record.benchmark_step = "reference_result_validation_failed"
        record.reference_analysis_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        record.reference_application_attempt = 2
        record.validation_path = "summary_three_lines"
        record.validation_rule = "exact_count_3"
        record.expected_category = "EXACT_COUNT_3"
        record.actual_type = "ARRAY"
        record.actual_count = 1

        payload = json.loads(BukaeJsonFormatter().format(record))

        self.assertEqual(payload["benchmark_step"], "reference_result_validation_failed")
        self.assertEqual(payload["validation_path"], "summary_three_lines")
        self.assertEqual(payload["actual_count"], 1)
        self.assertNotIn("payload", payload)
        self.assertNotIn("exception", payload)

    def test_pretty_stream_renders_benchmark_workflow_green(self):
        line = json.dumps(
            {
                "timestamp": "2026-06-15T16:00:00+09:00",
                "level": "INFO",
                "logger": "BukaeWorker",
                "message": "[BenchmarkWorkflow] 나레이션 영상으로 판단",
                "benchmark_workflow": True,
                "benchmark_step": "pipeline_route_decision",
            },
            ensure_ascii=False,
        )

        rendered = pretty_json_log_stream._render_json_line(line, True)

        self.assertIn("\033[1;32m", rendered)
        self.assertIn("나레이션 영상으로 판단", rendered)

    def test_configure_runtime_logging_uses_json_formatter_when_enabled(self):
        root_logger = MagicMock()
        handler = MagicMock()
        root_logger.handlers = [handler]
        named_loggers = {
            "BukaeWorker": MagicMock(),
            "BukaeTemporalWorker": MagicMock(),
            "temporalio": MagicMock(),
        }

        def get_logger(name: str | None = None):
            if name is None:
                return root_logger
            return named_loggers[name]

        with (
            patch.object(settings, "log_level", "DEBUG"),
            patch.object(settings, "log_format", "json"),
            patch("src.utils.logging_config.logging.getLogger", side_effect=get_logger),
        ):
            configure_runtime_logging()

        formatter = handler.setFormatter.call_args.args[0]
        self.assertIsInstance(formatter, BukaeJsonFormatter)
        handler.setLevel.assert_called_once_with(logging.DEBUG)
        root_logger.setLevel.assert_called_once_with(logging.DEBUG)
        named_loggers["BukaeWorker"].setLevel.assert_called_once_with(logging.DEBUG)
        named_loggers["BukaeTemporalWorker"].setLevel.assert_called_once_with(logging.DEBUG)
        named_loggers["temporalio"].setLevel.assert_called_once_with(logging.DEBUG)


if __name__ == "__main__":
    unittest.main()
