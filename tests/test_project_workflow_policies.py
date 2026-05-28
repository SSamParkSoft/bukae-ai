import unittest

from src.platform.contracts import (
    SIGNAL_APPROVE_BRIEF,
    SIGNAL_REQUEST_GENERATION,
    SIGNAL_REQUEST_REFERENCE_TEMPLATE_PREPARATION,
    SIGNAL_SUBMIT_BENCHMARK,
    SIGNAL_SUBMIT_INTAKE,
)
from src.platform.workflows.policies import build_signal_rejection_reason, is_signal_allowed


class ProjectWorkflowPoliciesTest(unittest.TestCase):
    def test_submit_benchmark_is_allowed_from_project_created(self):
        self.assertTrue(is_signal_allowed("PROJECT_CREATED", SIGNAL_SUBMIT_BENCHMARK))

    def test_submit_intake_is_allowed_only_in_intake_form(self):
        self.assertFalse(is_signal_allowed("CATEGORY_SELECTION", SIGNAL_SUBMIT_INTAKE))
        self.assertTrue(is_signal_allowed("INTAKE_FORM", SIGNAL_SUBMIT_INTAKE))
        self.assertFalse(is_signal_allowed("PLANNING", SIGNAL_SUBMIT_INTAKE))

    def test_submit_intake_retry_is_allowed_in_planning_only_with_retry_marker(self):
        payload = {
            "normalizedPayload": {
                "__retryReason": "planning_retry",
                "__retryAttemptId": "attempt-1",
            }
        }

        self.assertTrue(is_signal_allowed("PLANNING", SIGNAL_SUBMIT_INTAKE, payload))

    def test_submit_intake_retry_accepts_attempt_id_alias(self):
        payload = {
            "normalizedPayload": {
                "__retryReason": "planning_retry",
                "attemptId": "attempt-1",
            }
        }

        self.assertTrue(is_signal_allowed("PLANNING", SIGNAL_SUBMIT_INTAKE, payload))

    def test_submit_intake_retry_rejection_reason_mentions_retry_marker(self):
        reason = build_signal_rejection_reason("PLANNING", SIGNAL_SUBMIT_INTAKE, {"normalizedPayload": {}})

        self.assertIn("__retryReason", reason)
        self.assertIn("attemptId", reason)

    def test_approve_brief_is_allowed_only_in_brief_review(self):
        self.assertTrue(is_signal_allowed("BRIEF_REVIEW", SIGNAL_APPROVE_BRIEF))
        self.assertFalse(is_signal_allowed("PLANNING", SIGNAL_APPROVE_BRIEF))

    def test_request_generation_is_allowed_from_brief_review_generation_and_result(self):
        self.assertTrue(is_signal_allowed("BRIEF_REVIEW", SIGNAL_REQUEST_GENERATION))
        self.assertTrue(is_signal_allowed("GENERATION", SIGNAL_REQUEST_GENERATION))
        self.assertTrue(is_signal_allowed("RESULT", SIGNAL_REQUEST_GENERATION))

    def test_request_reference_template_preparation_is_allowed_during_intake_and_planning(self):
        self.assertTrue(is_signal_allowed("INTAKE_FORM", SIGNAL_REQUEST_REFERENCE_TEMPLATE_PREPARATION))
        self.assertTrue(is_signal_allowed("PLANNING", SIGNAL_REQUEST_REFERENCE_TEMPLATE_PREPARATION))
        self.assertTrue(is_signal_allowed("BRIEF_REVIEW", SIGNAL_REQUEST_REFERENCE_TEMPLATE_PREPARATION))
        self.assertFalse(is_signal_allowed("BENCHMARK_ANALYSIS", SIGNAL_REQUEST_REFERENCE_TEMPLATE_PREPARATION))

    def test_rejection_reason_includes_current_step_and_allowed_steps(self):
        reason = build_signal_rejection_reason("BENCHMARK_ANALYSIS", SIGNAL_SUBMIT_INTAKE)

        self.assertIn("BENCHMARK_ANALYSIS", reason)
        self.assertIn("INTAKE_FORM", reason)


if __name__ == "__main__":
    unittest.main()
