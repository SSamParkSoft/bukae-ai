import unittest

from src.utils.shared_gpu_topology import build_shared_gpu_report
from src.utils.shared_gpu_topology import parse_gpu_ids


class SharedGpuTopologyTests(unittest.TestCase):
    def test_parse_gpu_ids_supports_json_like_list(self):
        self.assertEqual(parse_gpu_ids("[4, 5, 6, 7]"), [4, 5, 6, 7])

    def test_build_shared_gpu_report_warns_on_schedulable_overlap(self):
        report = build_shared_gpu_report(
            analysis_env={
                "AI_GPU_IDS": "0,1,2,3",
                "ANALYSIS_WORKER_MODE": "production",
                "ANALYSIS_GPU_RESERVE_COUNT": "1",
                "LOCAL_VLM_ENABLED": "true",
            },
            backend_env={
                "USE_GPU_ACCELERATION": "true",
                "GPU_ALLOWED_IDS": "2,3",
                "WORKER_CONCURRENCY": "3",
                "SCENE_CONCURRENCY": "2",
            },
        )

        self.assertEqual(report["status"], "warn")
        self.assertEqual(report["analysis"]["analysis_reserved_gpu_ids"], [3])
        self.assertEqual(report["overlap"]["analysis_schedulable_vs_backend"], [2])
        self.assertTrue(any("schedulable GPU" in item for item in report["warnings"]))

    def test_build_shared_gpu_report_ok_when_backend_uses_reserved_gpu(self):
        report = build_shared_gpu_report(
            analysis_env={
                "AI_GPU_IDS": "0,1,2,3",
                "ANALYSIS_WORKER_MODE": "production",
                "ANALYSIS_GPU_RESERVE_COUNT": "1",
                "LOCAL_VLM_ENABLED": "false",
            },
            backend_env={
                "USE_GPU_ACCELERATION": "true",
                "GPU_ALLOWED_IDS": "3",
                "WORKER_CONCURRENCY": "1",
                "SCENE_CONCURRENCY": "1",
            },
        )

        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["overlap"]["analysis_schedulable_vs_backend"], [])
        self.assertEqual(report["overlap"]["analysis_reserved_vs_backend"], [3])


if __name__ == "__main__":
    unittest.main()
