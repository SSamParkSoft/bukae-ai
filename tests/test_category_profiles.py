import unittest

from src.platform.category_profiles import (
    analysis_video_type_from_content_category,
    build_category_profile,
    category_from_video_type_label,
    normalize_project_category,
    planning_required_slots_for_category,
    video_type_label_from_category,
)


class CategoryProfilesTest(unittest.TestCase):
    def test_normalize_project_category_accepts_legacy_aliases(self):
        self.assertEqual(normalize_project_category("tutorial"), "INFORMATION_TUTORIAL")
        self.assertEqual(normalize_project_category("venue_promotion"), "EVENT_PROMOTION")

    def test_category_from_video_type_label_maps_supported_labels(self):
        self.assertEqual(category_from_video_type_label("후기리뷰"), "REVIEW")
        self.assertEqual(category_from_video_type_label("정보튜토리얼"), "INFORMATION_TUTORIAL")

    def test_analysis_video_type_defaults_to_unclassified_for_unknown_content_category(self):
        self.assertEqual(analysis_video_type_from_content_category("뷰티·패션"), "UNCLASSIFIED")

    def test_video_type_label_from_category_supports_canonical_and_alias_values(self):
        self.assertEqual(video_type_label_from_category("INFORMATION_TUTORIAL"), "정보튜토리얼")
        self.assertEqual(video_type_label_from_category("tutorial"), "정보튜토리얼")

    def test_planning_required_slots_change_by_category(self):
        self.assertEqual(
            planning_required_slots_for_category("PRODUCT_PROMOTION", force_ready=False),
            ["product_name", "target_audience", "core_message", "cta_intent", "product_problem", "product_proof"],
        )
        self.assertEqual(
            planning_required_slots_for_category("REVIEW", force_ready=False),
            ["product_name", "target_audience", "core_message", "cta_intent", "product_proof", "style_preference"],
        )

    def test_build_category_profile_contains_required_slots_and_qa_focus(self):
        profile = build_category_profile("REVIEW")
        self.assertEqual(profile["label"], "후기리뷰")
        self.assertIn("product_proof", profile["required_slots"])
        self.assertIn("credibility", profile["qa_focus"])


if __name__ == "__main__":
    unittest.main()
