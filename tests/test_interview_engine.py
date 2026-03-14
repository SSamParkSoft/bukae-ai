import unittest

from src.agent.interview_engine import (
    derive_human_approval_type,
    is_control_mode,
    is_known_interview_mode,
    is_slot_collection_mode,
)


class InterviewEngineContractTests(unittest.TestCase):
    def test_slot_collection_modes_are_detected(self):
        self.assertTrue(is_slot_collection_mode("phase0_purpose"))
        self.assertTrue(is_slot_collection_mode("phase1_product"))
        self.assertFalse(is_slot_collection_mode("brief_review"))

    def test_control_modes_are_detected(self):
        self.assertTrue(is_control_mode("brief_review"))
        self.assertTrue(is_control_mode("answer_confirm"))
        self.assertFalse(is_control_mode("phase1_batch"))

    def test_known_modes_cover_slot_and_control_modes(self):
        self.assertTrue(is_known_interview_mode("phase2_content"))
        self.assertTrue(is_known_interview_mode("claim_safety"))
        self.assertFalse(is_known_interview_mode("unknown_mode"))

    def test_derive_human_approval_type_maps_slot_collection_modes(self):
        self.assertEqual(
            derive_human_approval_type("phase1_product", ["product_name"]),
            "slot_collection.product_name",
        )

    def test_derive_human_approval_type_maps_control_modes(self):
        self.assertEqual(
            derive_human_approval_type("brief_review", []),
            "brief_review_confirmation",
        )
        self.assertEqual(
            derive_human_approval_type("phase3_confirm", []),
            "final_confirmation",
        )
        self.assertEqual(
            derive_human_approval_type("answer_confirm", ["narration_type"]),
            "answer_confirmation.narration_type",
        )


if __name__ == "__main__":
    unittest.main()
