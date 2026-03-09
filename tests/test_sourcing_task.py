import os
import unittest
from unittest.mock import Mock

from src.pipeline.sourcing_task import build_local_source_video_path, run_sourcing_job


class SourcingTaskTest(unittest.TestCase):
    def test_run_sourcing_job_publishes_status_and_enqueues_analysis(self):
        enqueue_analysis_mock = Mock()
        status_logger_mock = Mock()
        upload_to_supabase_mock = Mock(return_value="https://cdn.example.com/source_video.mp4")

        def fake_download(_video_url: str, output_path: str):
            with open(output_path, "wb") as output_file:
                output_file.write(b"video-bytes")

        run_sourcing_job(
            "job-123",
            "https://example.com/video",
            "product text",
            "https://example.com/product",
            download_video_fn=fake_download,
            upload_to_supabase_fn=upload_to_supabase_mock,
            status_logger_obj=status_logger_mock,
            enqueue_analysis_job_fn=enqueue_analysis_mock,
        )

        upload_to_supabase_mock.assert_called_once()
        enqueue_analysis_mock.assert_called_once()

        called_job_id, called_video_path, called_source_url, called_text, called_url = enqueue_analysis_mock.call_args.args
        self.assertEqual(called_job_id, "job-123")
        self.assertEqual(called_text, "product text")
        self.assertEqual(called_url, "https://example.com/product")
        self.assertEqual(called_source_url, "https://cdn.example.com/source_video.mp4")
        self.assertEqual(called_video_path, build_local_source_video_path("job-123"))
        self.assertEqual(enqueue_analysis_mock.call_args.kwargs["analysis_mode"], "production")

        pushed_stages = [call.args[1] for call in status_logger_mock.push_log.call_args_list]
        self.assertEqual(
            pushed_stages,
            ["SOURCING", "SOURCING", "SOURCING", "SOURCING_DONE"],
        )
        sourcing_done_call = status_logger_mock.push_log.call_args_list[-1]
        self.assertEqual(
            sourcing_done_call.kwargs["extra_data"]["state_snapshot"]["sourceVideoUrl"],
            "https://cdn.example.com/source_video.mp4",
        )
        self.assertEqual(
            sourcing_done_call.kwargs["extra_data"]["state_snapshot"]["localVideoPath"],
            build_local_source_video_path("job-123"),
        )


if __name__ == "__main__":
    unittest.main()
