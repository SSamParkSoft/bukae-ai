import unittest
from unittest.mock import MagicMock, patch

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

    def test_get_channel_declares_control_topology(self):
        logger = AgentControlLogger()
        fake_channel = MagicMock()
        fake_channel.is_open = True
        fake_connection = MagicMock()
        fake_connection.is_open = True
        fake_connection.channel.return_value = fake_channel

        with patch("src.utils.control_logger.pika.BlockingConnection", return_value=fake_connection):
            channel = logger._get_channel()

        self.assertIs(channel, fake_channel)
        fake_channel.exchange_declare.assert_any_call(
            exchange="studio.exchange",
            exchange_type="topic",
            durable=True,
        )
        fake_channel.exchange_declare.assert_any_call(
            exchange="studio.dlx",
            exchange_type="topic",
            durable=True,
        )
        fake_channel.queue_declare.assert_any_call(
            queue="agent.control.queue.dlq",
            durable=True,
        )
        fake_channel.queue_declare.assert_any_call(
            queue="agent.control.queue",
            durable=True,
            arguments={
                "x-queue-mode": "lazy",
                "x-dead-letter-exchange": "studio.dlx",
                "x-dead-letter-routing-key": "agent.control.queue.dlq",
            },
        )
        fake_channel.queue_bind.assert_any_call(
            queue="agent.control.queue",
            exchange="studio.exchange",
            routing_key="agent.control.update",
        )
        fake_channel.queue_bind.assert_any_call(
            queue="agent.control.queue.dlq",
            exchange="studio.dlx",
            routing_key="agent.control.queue.dlq",
        )


if __name__ == "__main__":
    unittest.main()
