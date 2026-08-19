import unittest

from pydantic import ValidationError

from src.domain.category_profiles import PRODUCT_PROMOTION
from src.platform.contracts import ProjectWorkflowStartInput, SubmitIntakeSignalInput
from src.platform.planning.category_context import resolve_planning_category_context


class ProjectWorkflowInputContractsTest(unittest.TestCase):
    def test_start_input_title_accepts_omitted_null_and_string_values(self):
        base = {"projectId": "project-1", "userId": "user-1"}

        omitted = ProjectWorkflowStartInput.model_validate(base)
        explicit_null = ProjectWorkflowStartInput.model_validate({**base, "title": None})
        explicit_string = ProjectWorkflowStartInput.model_validate({**base, "title": "Campaign"})

        self.assertIsNone(omitted.title)
        self.assertIsNone(explicit_null.title)
        self.assertEqual(explicit_string.title, "Campaign")

    def test_start_input_keeps_category_out_of_the_workflow_start_payload(self):
        payload = ProjectWorkflowStartInput.model_validate(
            {
                "projectId": "project-1",
                "userId": "user-1",
                "category": "REVIEW",
            }
        )

        self.assertNotIn("category", ProjectWorkflowStartInput.model_fields)
        self.assertNotIn("category", payload.model_dump(by_alias=True))

    def test_start_input_rejects_non_string_title(self):
        with self.assertRaises(ValidationError):
            ProjectWorkflowStartInput.model_validate(
                {"projectId": "project-1", "userId": "user-1", "title": 123}
            )

    def test_intake_category_accepts_omitted_null_and_string_values(self):
        base = {
            "projectId": "project-1",
            "intakeSubmissionId": "intake-1",
        }

        omitted = SubmitIntakeSignalInput.model_validate(base)
        explicit_null = SubmitIntakeSignalInput.model_validate({**base, "category": None})
        explicit_string = SubmitIntakeSignalInput.model_validate({**base, "category": "REVIEW"})

        self.assertIsNone(omitted.category)
        self.assertIsNone(explicit_null.category)
        self.assertEqual(explicit_string.category, "REVIEW")

    def test_intake_category_rejects_non_string_values(self):
        with self.assertRaises(ValidationError):
            SubmitIntakeSignalInput.model_validate(
                {
                    "projectId": "project-1",
                    "intakeSubmissionId": "intake-1",
                    "category": 123,
                }
            )

    def test_nullable_category_uses_existing_product_promotion_fallback(self):
        self.assertEqual(resolve_planning_category_context({})["category"], PRODUCT_PROMOTION)
        self.assertEqual(
            resolve_planning_category_context({"category": None})["category"],
            PRODUCT_PROMOTION,
        )


if __name__ == "__main__":
    unittest.main()
