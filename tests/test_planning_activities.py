import asyncio
import unittest
from unittest.mock import AsyncMock, patch

try:
    from src.platform.activities.planning_activities import handle_intake_submission, handle_planning_message
except ModuleNotFoundError:
    handle_intake_submission = None
    handle_planning_message = None


@unittest.skipIf(
    handle_planning_message is None or handle_intake_submission is None,
    "temporalio dependency is not installed in the local test environment",
)
class PlanningActivitiesTest(unittest.TestCase):
    def test_non_template_intake_is_rejected_before_planner(self):
        context = {
            "projectId": "project-1",
            "planningSessionId": "planning-1",
            "selectedCreationMode": "ordinary",
            "messages": [],
        }

        with patch("src.platform.activities.planning_activities.build_planning_result_async", new=AsyncMock()) as planner:
            with self.assertRaisesRegex(ValueError, "non-template planning intake is retired"):
                asyncio.run(handle_intake_submission(context))

        planner.assert_not_awaited()

    def test_non_template_message_is_rejected_before_planner(self):
        context = {
            "projectId": "project-1",
            "planningSessionId": "planning-1",
            "selectedCreationMode": "ordinary",
            "workflowSignalPayload": {"messageType": "free_text", "message": "일반 질문"},
            "messages": [],
        }

        with patch("src.platform.activities.planning_activities.build_planning_result_async", new=AsyncMock()) as planner:
            with self.assertRaisesRegex(ValueError, "non-template planning messages are retired"):
                asyncio.run(handle_planning_message(context))

        planner.assert_not_awaited()

    def test_reference_template_intake_does_not_generate_product_promotion_questions(self):
        context = {
            "projectId": "project-1",
            "planningSessionId": "planning-1",
            "selectedCreationMode": "reference_template",
            "messages": [],
        }

        result = asyncio.run(handle_intake_submission(context))

        self.assertEqual(result["planningMode"], "reference_template_intake")
        self.assertEqual(result["planningStatus"], "WAITING_FOR_USER")
        self.assertFalse(result["readyForApproval"])
        self.assertEqual(result["clarifyingQuestions"], [])
        self.assertEqual(result["candidateAngles"], [])

    def test_reference_template_slot_values_finalize_without_clarifying_questions(self):
        context = {
            "projectId": "project-1",
            "planningSessionId": "planning-1",
            "selectedCreationMode": "reference_template",
            "workflowSignalPayload": {
                "messageType": "reference_template_slot_values",
                "message": "레퍼런스 템플릿 가변영역 입력을 planning 입력으로 제출합니다.",
                "payload": {
                    "event_type": "reference_template_slot_values",
                    "slot_values": {"slot-a": "권고사직"},
                },
            },
            "messages": [],
        }
        final_result = {
            "planningMode": "finalize",
            "planningStatus": "WAITING_FOR_USER",
            "readyForApproval": True,
            "clarifyingQuestions": [{"questionId": "stale-question"}],
            "planningArtifacts": {},
            "planningSurface": {},
        }

        with patch(
            "src.platform.activities.planning_activities.build_planning_result_async",
            new=AsyncMock(return_value=final_result),
        ) as finalize_mock:
            result = asyncio.run(handle_planning_message(context))

        finalize_mock.assert_awaited_once_with(
            context,
            planning_mode="finalize",
            force_ready=True,
        )
        self.assertEqual(result["planningMode"], "finalize")
        self.assertEqual(result["planningStatus"], "READY_FOR_APPROVAL")
        self.assertTrue(result["readyForApproval"])
        self.assertEqual(result["clarifyingQuestions"], [])
        self.assertTrue(result["planningArtifacts"]["ready_to_finalize"])
        self.assertTrue(result["planningSurface"]["ready_to_finalize"])


if __name__ == "__main__":
    unittest.main()
