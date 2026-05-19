import json
import logging
import unittest
from unittest.mock import MagicMock, patch

from src.utils.logging_config import (
    BukaeConsoleFormatter,
    BukaeJsonFormatter,
    configure_runtime_logging,
)
from src.utils.settings import settings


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
