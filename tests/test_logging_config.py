import logging
import unittest

from src.utils.logging_config import BukaeConsoleFormatter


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


if __name__ == "__main__":
    unittest.main()
