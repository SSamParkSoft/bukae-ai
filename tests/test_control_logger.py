import unittest
from unittest.mock import patch

from src.utils.control_logger import AgentControlLogger


class AgentControlLoggerTest(unittest.TestCase):
    def test_get_channel_applies_retry_cooldown_after_connection_failure(self):
        logger = AgentControlLogger()

        with patch("src.utils.control_logger.pika.BlockingConnection", side_effect=RuntimeError("amqp down")) as connection_mock:
            first = logger._get_channel()
            second = logger._get_channel()

        self.assertIsNone(first)
        self.assertIsNone(second)
        self.assertEqual(connection_mock.call_count, 1)


if __name__ == "__main__":
    unittest.main()
