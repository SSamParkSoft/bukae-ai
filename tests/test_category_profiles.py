import unittest

from src.domain.category_profiles import (
    analysis_video_type_from_content_category,
    build_category_profile,
    category_from_video_type_label,
    normalize_project_category,
    planning_priority_slots_for_category,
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
            ["core_subject", "target_audience", "viewer_problem", "main_benefit", "target_reaction", "proof_source", "cta_goal", "benchmark_transfer_intent", "production_constraints"],
        )
        self.assertEqual(
            planning_required_slots_for_category("REVIEW", force_ready=False),
            ["target_audience", "hook_point", "story_direction", "core_message", "target_reaction", "cta_goal", "target_duration_sec", "face_plan", "upload_platforms", "product_name"],
        )

    def test_build_category_profile_contains_required_slots_and_qa_focus(self):
        profile = build_category_profile("REVIEW")
        self.assertEqual(profile["label"], "후기리뷰")
        self.assertIn("hook_point", profile["required_slots"])
        self.assertEqual(profile["priority_slots"][:3], ["core_message", "target_reaction", "cta_goal"])
        self.assertIn("credibility", profile["qa_focus"])

        product_profile = build_category_profile("PRODUCT_PROMOTION")
        self.assertIn("core_subject", product_profile["required_slots"])
        self.assertEqual(product_profile["priority_slots"][:3], ["core_subject", "target_audience", "viewer_problem"])

    def test_planning_priority_slots_change_by_category(self):
        self.assertEqual(
            planning_priority_slots_for_category("PRODUCT_PROMOTION", force_ready=False)[:3],
            ["core_subject", "target_audience", "viewer_problem"],
        )
        self.assertEqual(
            planning_priority_slots_for_category("PERSONAL_BRANDING", force_ready=False)[:3],
            ["hook_point", "story_direction", "core_message"],
        )


if __name__ == "__main__":
    unittest.main()
