import unittest

from src.domain.category_profiles import (
    analysis_video_type_from_content_category,
    build_category_profile,
    category_variant_profile,
    category_from_video_type_label,
    normalize_category_variant,
    normalize_project_category,
    planning_priority_slots_for_category,
    planning_required_slots_for_category,
    video_type_label_from_category,
)
from src.platform.planning.category_context import resolve_planning_category_context


class CategoryProfilesTest(unittest.TestCase):
    def test_normalize_project_category_accepts_frontend_category_keys(self):
        self.assertEqual(normalize_project_category("product-promo"), "PRODUCT_PROMOTION")
        self.assertEqual(normalize_project_category("information"), "INFORMATION")
        self.assertEqual(normalize_project_category("tutorial"), "TUTORIAL")
        self.assertEqual(normalize_project_category("daily_vlog"), "VLOG")
        self.assertEqual(normalize_project_category("self-narrative"), "SELF_NARRATIVE")
        self.assertEqual(normalize_project_category("challenge-meme"), "CHALLENGE_MEME")

    def test_category_from_video_type_label_maps_supported_labels(self):
        self.assertEqual(category_from_video_type_label("후기리뷰"), "REVIEW")
        self.assertEqual(category_from_video_type_label("정보전달"), "INFORMATION")

    def test_analysis_video_type_defaults_to_unclassified_for_unknown_content_category(self):
        self.assertEqual(analysis_video_type_from_content_category("뷰티·패션"), "UNCLASSIFIED")

    def test_video_type_label_from_category_supports_canonical_and_frontend_values(self):
        self.assertEqual(video_type_label_from_category("INFORMATION"), "정보전달")
        self.assertEqual(video_type_label_from_category("tutorial"), "튜토리얼")

    def test_planning_required_slots_change_by_category(self):
        self.assertEqual(
            planning_required_slots_for_category("PRODUCT_PROMOTION", force_ready=False),
            ["core_subject", "hook_point", "story_direction", "core_message", "target_reaction", "cta_goal"],
        )
        self.assertEqual(
            planning_required_slots_for_category("REVIEW", force_ready=False),
            ["target_audience", "hook_point", "story_direction", "core_message", "target_reaction", "cta_goal", "target_duration_sec", "face_plan", "upload_platforms", "product_name"],
        )

    def test_build_category_profile_contains_required_slots_and_qa_focus(self):
        profile = build_category_profile("REVIEW")
        self.assertEqual(profile["label"], "후기리뷰")
        self.assertEqual(profile["variant"], "review")
        self.assertEqual(profile["variant_label"], "후기/리뷰형")
        self.assertIn("hook_point", profile["required_slots"])
        self.assertEqual(profile["priority_slots"][:3], ["core_message", "target_reaction", "cta_goal"])
        self.assertIn("credibility", profile["qa_focus"])

        product_profile = build_category_profile("PRODUCT_PROMOTION")
        self.assertIn("core_subject", product_profile["required_slots"])
        self.assertEqual(product_profile["frontend_category_key"], "product-promo")
        self.assertEqual(product_profile["priority_slots"][:3], ["core_subject", "hook_point", "story_direction"])

    def test_category_variant_profile_maps_frontend_category_keys(self):
        self.assertEqual(normalize_category_variant("product-promo"), "product_promotion")
        self.assertEqual(normalize_category_variant("self-narrative"), "self_narrative")
        self.assertEqual(normalize_category_variant("interview-talk"), "interview_talk")
        self.assertEqual(normalize_category_variant("tutorial"), "tutorial")

        profile = category_variant_profile("challenge-meme")
        self.assertEqual(profile["canonical_category"], "CHALLENGE_MEME")
        self.assertEqual(profile["prompt_category"], "challenge_meme")
        self.assertIn("트렌드 문법", profile["question_focus"])

    def test_build_category_profile_distinguishes_each_frontend_category(self):
        information = build_category_profile("INFORMATION", "information")
        tutorial = build_category_profile("TUTORIAL", "tutorial")
        self.assertEqual(information["category"], "INFORMATION")
        self.assertEqual(tutorial["category"], "TUTORIAL")
        self.assertEqual(information["variant"], "information")
        self.assertEqual(tutorial["variant"], "tutorial")
        self.assertNotEqual(information["question_focus"], tutorial["question_focus"])

        self_narrative = build_category_profile("SELF_NARRATIVE", "self-narrative")
        interview = build_category_profile("INTERVIEW_TALK", "interview-talk")
        self.assertEqual(self_narrative["category"], "SELF_NARRATIVE")
        self.assertEqual(interview["category"], "INTERVIEW_TALK")
        self.assertEqual(self_narrative["variant"], "self_narrative")
        self.assertEqual(interview["variant"], "interview_talk")
        self.assertNotEqual(self_narrative["question_focus"], interview["question_focus"])

    def test_planning_category_context_reads_nested_frontend_variant_keys(self):
        context = {
            "category": "TUTORIAL",
            "intakeContext": {
                "normalizedPayload": {
                    "frontendCategoryKey": "tutorial",
                }
            },
        }

        resolved = resolve_planning_category_context(context)
        self.assertEqual(resolved["category"], "TUTORIAL")
        self.assertEqual(resolved["variant"], "tutorial")
        self.assertEqual(resolved["profile"]["variant_label"], "튜토리얼형")

    def test_planning_priority_slots_change_by_category(self):
        self.assertEqual(
            planning_priority_slots_for_category("PRODUCT_PROMOTION", force_ready=False)[:3],
            ["core_subject", "hook_point", "story_direction"],
        )
        self.assertEqual(
            planning_priority_slots_for_category("SELF_NARRATIVE", force_ready=False)[:3],
            ["hook_point", "story_direction", "core_message"],
        )


if __name__ == "__main__":
    unittest.main()
