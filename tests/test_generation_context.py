import unittest

from src.platform.generation_context import (
    build_filled_slots_from_context,
    derive_generation_validation_context,
    to_claim_safety_report,
    to_generation_product_facts,
    to_legacy_creative_brief,
    video_type_label_from_context,
)


class GenerationContextTest(unittest.TestCase):
    def test_to_legacy_creative_brief_and_product_facts_normalize_fields(self):
        project_brief = {
            "target_audience": "1인가구",
            "core_message": "가볍게 꺼내 바로 쓰는 경험",
            "hook_direction": "문제 제기형",
            "tone_direction": "담백한 데모형",
            "cta_direction": "상세페이지 클릭 유도",
        }
        fact_sheet = {
            "product_name": "테스트 상품",
            "product_url": "https://example.com/product",
            "target_customer": "대체 타겟",
            "one_line_intro": "소개 문장",
            "core_problem": "무거워서 자주 못 씀",
            "proof_points": ["초경량 설계"],
            "core_benefits": ["가볍다", "보관이 쉽다"],
            "price_or_offer": "런칭 특가",
            "cta_goal": "지금 확인하기",
        }

        legacy = to_legacy_creative_brief(project_brief, fact_sheet)
        product_facts = to_generation_product_facts(fact_sheet)

        self.assertEqual(legacy["product_name"], "테스트 상품")
        self.assertEqual(legacy["product_proof"], "초경량 설계")
        self.assertEqual(legacy["target_audience"], "1인가구")
        self.assertEqual(product_facts["primary_benefits"], ["가볍다", "보관이 쉽다"])
        self.assertEqual(product_facts["price_points"], ["런칭 특가"])

    def test_build_filled_slots_and_claim_safety_report(self):
        context = {
            "productFactSheet": {
                "product_name": "테스트 상품",
                "target_customer": "1인가구",
                "one_line_intro": "핵심 메시지",
                "cta_goal": "지금 확인하기",
            },
            "projectBrief": {
                "target_audience": "20대 자취생",
                "core_message": "가볍게 꺼내 바로 쓰는 경험",
                "cta_direction": "상세페이지 클릭 유도",
                "tone_direction": "문제 해결형",
            },
        }
        risk_report = {
            "claim_risk_level": "medium",
            "risk_items": [
                {"type": "claim_risk", "description": "평생 사용 가능"},
                {"type": "other", "description": "무시"},
            ],
            "safe_borrowing_rules": ["과장 표현 금지"],
        }

        slots = build_filled_slots_from_context(context)
        safety = to_claim_safety_report(risk_report)

        self.assertEqual(slots["product_name"], "테스트 상품")
        self.assertEqual(slots["target_audience"], "20대 자취생")
        self.assertEqual(safety["risk_level"], "medium")
        self.assertEqual(safety["risky_claims"], ["평생 사용 가능"])
        self.assertEqual(safety["safe_usage_instruction"], "과장 표현 금지")

    def test_video_type_label_and_validation_context(self):
        context = {
            "category": "PRODUCT_PROMOTION",
            "benchmarkProfile": {
                "edit_pace": "fast",
                "narration_mode": "voiceover",
                "content_category": "정보튜토리얼",
            },
            "benchmarkDna": {"face_presence_model": "face-led"},
        }

        self.assertEqual(video_type_label_from_context(context, {}), "상품홍보")

        validation = derive_generation_validation_context(context)
        self.assertEqual(validation["total_cuts"], 6)
        self.assertEqual(validation["video_type"], "상품홍보")
        self.assertTrue(validation["face_appears_in_video"])


if __name__ == "__main__":
    unittest.main()
