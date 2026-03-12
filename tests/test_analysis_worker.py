import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.worker.analysis_worker import handle_analysis_message, mq_message_callback


class AnalysisWorkerTest(unittest.TestCase):
    def test_handle_analysis_message_runs_orchestrator(self):
        orchestrate_analysis_mock = Mock()

        handle_analysis_message(
            json.dumps(
                {
                    "message_id": "msg-1",
                    "job_id": "550e8400-e29b-41d4-a716-446655440000",
                    "state_version": 2,
                    "command_version": 5,
                    "workflow_version": "v1",
                    "local_video_path": "/tmp/video.mp4",
                    "source_video_url": "https://cdn.example.com/video.mp4",
                    "analysis_mode": "experiment",
                    "product_info_text": "product text",
                    "product_info_url": "https://example.com/product",
                    "state_snapshot": {},
                }
            ).encode("utf-8"),
            orchestrate_analysis_fn=orchestrate_analysis_mock,
        )

        orchestrate_analysis_mock.assert_called_once_with(
            job_id="550e8400-e29b-41d4-a716-446655440000",
            video_path="/tmp/video.mp4",
            product_info_text="product text",
            product_info_url="https://example.com/product",
            state_snapshot={},
            state_version=2,
            command_version=5,
            workflow_version="v1",
        )

    def test_handle_analysis_message_uses_snapshot_product_info_fallback(self):
        orchestrate_analysis_mock = Mock()

        handle_analysis_message(
            json.dumps(
                {
                    "message_id": "msg-1",
                    "job_id": "550e8400-e29b-41d4-a716-446655440000",
                    "state_version": 2,
                    "command_version": 5,
                    "workflow_version": "v1",
                    "local_video_path": "/tmp/video.mp4",
                    "source_video_url": "https://cdn.example.com/video.mp4",
                    "analysis_mode": "production",
                    "state_snapshot": {
                        "productInfoText": "snapshot text",
                        "productInfoUrl": "https://example.com/from-snapshot",
                    },
                }
            ).encode("utf-8"),
            orchestrate_analysis_fn=orchestrate_analysis_mock,
        )

        orchestrate_analysis_mock.assert_called_once_with(
            job_id="550e8400-e29b-41d4-a716-446655440000",
            video_path="/tmp/video.mp4",
            product_info_text="snapshot text",
            product_info_url="https://example.com/from-snapshot",
            state_snapshot={
                "productInfoText": "snapshot text",
                "productInfoUrl": "https://example.com/from-snapshot",
            },
            state_version=2,
            command_version=5,
            workflow_version="v1",
        )

    @patch("src.worker.analysis_worker.handle_analysis_message")
    def test_callback_acks_and_removes_local_file(self, handle_analysis_message_mock):
        channel = Mock()
        method = SimpleNamespace(delivery_tag="delivery-1")

        with tempfile.TemporaryDirectory() as temp_dir:
            local_video_path = os.path.join(temp_dir, "job.mp4")
            with open(local_video_path, "wb") as output_file:
                output_file.write(b"video")

            mq_message_callback(
                channel,
                method,
                None,
                json.dumps(
                    {
                        "message_id": "msg-1",
                        "job_id": "550e8400-e29b-41d4-a716-446655440000",
                        "state_version": 2,
                        "workflow_version": "v1",
                        "local_video_path": local_video_path,
                        "source_video_url": "https://cdn.example.com/video.mp4",
                        "analysis_mode": "production",
                        "state_snapshot": {},
                    }
                ).encode("utf-8"),
            )

            channel.basic_ack.assert_called_once_with(delivery_tag="delivery-1")
            channel.basic_nack.assert_not_called()
            self.assertFalse(os.path.exists(local_video_path))


if __name__ == "__main__":
    unittest.main()
