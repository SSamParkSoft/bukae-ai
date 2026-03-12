import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.worker.main import handle_source_message, mq_message_callback


class WorkerMainTest(unittest.TestCase):
    def test_handle_source_message_runs_sourcing_job(self):
        status_logger_mock = Mock()
        run_sourcing_job_mock = Mock()
        job_id = "550e8400-e29b-41d4-a716-446655440000"

        handle_source_message(
            json.dumps(
                {
                    "message_id": "msg-1",
                    "job_id": job_id,
                    "user_id": "550e8400-e29b-41d4-a716-446655440001",
                    "video_url": "https://example.com/video",
                    "product_info_text": "product text",
                    "product_info_url": "https://example.com/product",
                    "state_version": 3,
                    "command_version": 9,
                    "workflow_version": "v2",
                    "state_snapshot": {},
                }
            ).encode("utf-8"),
            status_logger_obj=status_logger_mock,
            run_sourcing_job_fn=run_sourcing_job_mock,
        )

        status_logger_mock.push_log.assert_called_once_with(
            job_id,
            "INIT",
            "🔗 백그라운드 Agent Worker가 작업을 할당받았습니다.",
        )
        run_sourcing_job_mock.assert_called_once_with(
            job_id,
            "https://example.com/video",
            "product text",
            "https://example.com/product",
            state_version=3,
            command_version=9,
            workflow_version="v2",
            state_snapshot={},
            analysis_mode="production",
        )

    def test_handle_source_message_rejects_missing_video_url(self):
        with self.assertRaises(ValueError):
            handle_source_message(
                json.dumps({
                    "message_id": "msg-1",
                    "job_id": "550e8400-e29b-41d4-a716-446655440000",
                    "user_id": "550e8400-e29b-41d4-a716-446655440001",
                    "state_version": 0,
                    "workflow_version": "v1",
                    "state_snapshot": {},
                }).encode("utf-8"),
                status_logger_obj=Mock(),
                run_sourcing_job_fn=Mock(),
            )

    @patch("src.worker.main.handle_source_message")
    def test_callback_acks_after_success(self, handle_source_message_mock):
        channel = Mock()
        method = SimpleNamespace(delivery_tag="delivery-1")

        mq_message_callback(
            channel,
            method,
            None,
            json.dumps({
                "message_id": "msg-1",
                "job_id": "550e8400-e29b-41d4-a716-446655440000",
                "user_id": "550e8400-e29b-41d4-a716-446655440001",
                "video_url": "https://example.com/video",
                "state_version": 0,
                "workflow_version": "v1",
                "state_snapshot": {},
            }).encode("utf-8"),
        )

        channel.basic_ack.assert_called_once_with(delivery_tag="delivery-1")
        channel.basic_nack.assert_not_called()

    def test_callback_nacks_invalid_json(self):
        channel = Mock()
        method = SimpleNamespace(delivery_tag="delivery-2")

        mq_message_callback(channel, method, None, b"{invalid-json")

        channel.basic_nack.assert_called_once_with(delivery_tag="delivery-2", requeue=False)
        channel.basic_ack.assert_not_called()

    def test_handle_source_message_uses_snapshot_product_info_fallback(self):
        run_sourcing_job_mock = Mock()

        handle_source_message(
            json.dumps(
                {
                    "message_id": "msg-1",
                    "job_id": "550e8400-e29b-41d4-a716-446655440000",
                    "user_id": "550e8400-e29b-41d4-a716-446655440001",
                    "video_url": "https://example.com/video",
                    "state_version": 1,
                    "command_version": 4,
                    "workflow_version": "v1",
                    "state_snapshot": {
                        "productInfoText": "snapshot text",
                        "productInfoUrl": "https://example.com/from-snapshot",
                    },
                }
            ).encode("utf-8"),
            status_logger_obj=Mock(),
            run_sourcing_job_fn=run_sourcing_job_mock,
        )

        run_sourcing_job_mock.assert_called_once_with(
            "550e8400-e29b-41d4-a716-446655440000",
            "https://example.com/video",
            "snapshot text",
            "https://example.com/from-snapshot",
            state_version=1,
            command_version=4,
            workflow_version="v1",
            state_snapshot={
                "productInfoText": "snapshot text",
                "productInfoUrl": "https://example.com/from-snapshot",
            },
            analysis_mode="production",
        )


if __name__ == "__main__":
    unittest.main()
