import unittest

from src.platform.workflows.runtime_support import (
    build_failure_logging_extra,
    build_retry_policy_spec,
)


class ProjectWorkflowRuntimeSupportTest(unittest.TestCase):
    def test_build_retry_policy_spec_returns_expected_retry_contract(self):
        spec = build_retry_policy_spec(
            initial_interval_seconds=3,
            maximum_interval_seconds=30,
            maximum_attempts=5,
        )

        self.assertEqual(spec["initial_interval_seconds"], 3)
        self.assertEqual(spec["maximum_interval_seconds"], 30)
        self.assertEqual(spec["maximum_attempts"], 5)
        self.assertEqual(spec["backoff_coefficient"], 2.0)

    def test_build_failure_logging_extra_exposes_retryability_and_summary(self):
        extra = build_failure_logging_extra(
            project_id="project-1",
            workflow_id="wf-1",
            run_id="run-1",
            activity_name="handle_generation_request",
            failure={
                "failureCategory": "timeout",
                "retryable": True,
                "summary": "timeout:RuntimeError:activity timed out",
                "exceptionType": "RuntimeError",
            },
        )

        self.assertEqual(extra["project_id"], "project-1")
        self.assertEqual(extra["activity_name"], "handle_generation_request")
        self.assertTrue(extra["retryable"])
        self.assertEqual(extra["failure_category"], "timeout")
        self.assertEqual(extra["exception_type"], "RuntimeError")


if __name__ == "__main__":
    unittest.main()
