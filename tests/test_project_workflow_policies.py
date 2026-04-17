import unittest

from src.platform.contracts import (
    SIGNAL_APPROVE_BRIEF,
    SIGNAL_REQUEST_GENERATION,
    SIGNAL_SELECT_CATEGORY,
    SIGNAL_SUBMIT_BENCHMARK,
    SIGNAL_SUBMIT_INTAKE,
)
from src.platform.workflows.policies import build_signal_rejection_reason, is_signal_allowed


class ProjectWorkflowPoliciesTest(unittest.TestCase):
    def test_submit_benchmark_is_allowed_from_project_created(self):
        self.assertTrue(is_signal_allowed("PROJECT_CREATED", SIGNAL_SUBMIT_BENCHMARK))

    def test_select_category_is_rejected_before_reference_selection(self):
        self.assertFalse(is_signal_allowed("BENCHMARK_ANALYSIS", SIGNAL_SELECT_CATEGORY))
        self.assertTrue(is_signal_allowed("REFERENCE_SELECTION", SIGNAL_SELECT_CATEGORY))

    def test_submit_intake_can_skip_legacy_reference_selection_steps(self):
        self.assertTrue(is_signal_allowed("REFERENCE_SELECTION", SIGNAL_SUBMIT_INTAKE))
        self.assertTrue(is_signal_allowed("CATEGORY_SELECTION", SIGNAL_SUBMIT_INTAKE))
        self.assertTrue(is_signal_allowed("INTAKE_FORM", SIGNAL_SUBMIT_INTAKE))

    def test_approve_brief_is_allowed_only_in_brief_review(self):
        self.assertTrue(is_signal_allowed("BRIEF_REVIEW", SIGNAL_APPROVE_BRIEF))
        self.assertFalse(is_signal_allowed("PLANNING", SIGNAL_APPROVE_BRIEF))

    def test_request_generation_is_allowed_from_generation_and_result(self):
        self.assertTrue(is_signal_allowed("GENERATION", SIGNAL_REQUEST_GENERATION))
        self.assertTrue(is_signal_allowed("RESULT", SIGNAL_REQUEST_GENERATION))

    def test_rejection_reason_includes_current_step_and_allowed_steps(self):
        reason = build_signal_rejection_reason("BENCHMARK_ANALYSIS", SIGNAL_SELECT_CATEGORY)

        self.assertIn("BENCHMARK_ANALYSIS", reason)
        self.assertIn("CATEGORY_SELECTION", reason)


if __name__ == "__main__":
    unittest.main()
