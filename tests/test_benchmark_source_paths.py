import unittest

from src.pipeline.benchmark_source_paths import build_local_source_video_path


class SourcingTaskTest(unittest.TestCase):
    def test_build_local_source_video_path_uses_agent_sources_dir(self):
        path = build_local_source_video_path("job-123")
        self.assertTrue(path.endswith("agent_sources/job-123.mp4"))


if __name__ == "__main__":
    unittest.main()
