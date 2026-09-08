import unittest

from src.platform.contracts import (
    SIGNAL_REQUEST_GENERATION,
    SIGNAL_REQUEST_REFERENCE_TEMPLATE_PREPARATION,
    SIGNAL_SUBMIT_INTAKE,
)
from src.platform.workflows.policies import build_signal_rejection_reason, is_signal_allowed


class ProjectWorkflowPoliciesTest(unittest.TestCase):
    def test_submit_intake_is_allowed_only_in_intake_form(self):
        self.assertFalse(is_signal_allowed("CATEGORY_SELECTION", SIGNAL_SUBMIT_INTAKE))
        self.assertFalse(is_signal_allowed("PROJECT_CREATED", SIGNAL_SUBMIT_INTAKE))
        self.assertTrue(is_signal_allowed("INTAKE_FORM", SIGNAL_SUBMIT_INTAKE))
        self.assertFalse(is_signal_allowed("PLANNING", SIGNAL_SUBMIT_INTAKE))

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

    def test_unknown_signal_is_fail_closed(self):
        self.assertFalse(is_signal_allowed("PROJECT_CREATED", "unregisteredSignal"))
        self.assertIn("not registered", build_signal_rejection_reason("PROJECT_CREATED", "unregisteredSignal"))


if __name__ == "__main__":
    unittest.main()
