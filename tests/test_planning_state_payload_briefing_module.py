import unittest
from types import SimpleNamespace

from src.platform.planning.planning_state_payload_briefing import (
    _build_updated_adaptation_rules,
    _build_updated_brief_draft,
    _build_updated_risk_report,
)


def _risk_item_factory(**kwargs):
    return SimpleNamespace(**kwargs)


class PlanningStatePayloadBriefingModuleTest(unittest.TestCase):
    def test_build_updated_brief_draft_prefers_review_values(self):
        payload = _build_updated_brief_draft(
            {
                "video_type": "상품홍보",
                "creative_brief": {
                    "target_audience": "기존 타겟",
                    "core_message": "기존 메시지",
                    "cta_intent": "상세페이지 클릭 유도",
                    "style_preference": "생활 밀착형",
                },
                "creative_brief_review": {
                    "audience_frame": "20~30대 1인가구",
                    "core_promise": "가볍게 꺼내 바로 쓰는 청소 경험",
                    "final_angle": "문제 제기 후 빠른 제품 노출형",
                    "tone_direction": "생활 밀착형, 빠른 템포",
                },
                "benchmark_dna": {"edit_rhythm": "fast", "subtitle_style": "keyword_punch"},
            },
            risk_memo=["과장 효능 표현 금지"],
        )

        self.assertEqual(payload["target_audience"], "20~30대 1인가구")
        self.assertEqual(payload["core_message"], "가볍게 꺼내 바로 쓰는 청소 경험")
        self.assertIn("레퍼런스 자막 문구 직접 재사용 금지", payload["must_avoid"])
        self.assertEqual(payload["risk_memo"], ["과장 효능 표현 금지"])

    def test_build_updated_adaptation_rules_and_risk_report(self):
        adaptation = _build_updated_adaptation_rules(
            {
                "benchmark_dna": {"edit_rhythm": "fast", "hook_model": "problem_first", "subtitle_style": "keyword_punch"},
                "creative_brief_review": {"tone_direction": "생활 밀착형, 빠른 템포"},
            }
        )
        risk_report = _build_updated_risk_report(
            {
                "benchmark_dna": {"reference_risk_level": "high", "public_figure_context": True},
                "claim_safety_report": {"risk_level": "high", "risky_claims": ["평생 깨끗"]},
                "person_identity_hint": {"status": "medium"},
            },
            risk_item_factory=_risk_item_factory,
        )

        self.assertEqual(adaptation["change_rules"][0], "생활 밀착형, 빠른 템포")
        self.assertEqual(risk_report["copy_risk_level"], "high")
        self.assertEqual([item.type for item in risk_report["risk_items"]], ["claim_risk", "reference_risk", "identity_risk"])


if __name__ == "__main__":
    unittest.main()
