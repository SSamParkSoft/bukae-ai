from __future__ import annotations

import unittest
from pathlib import Path


PROMPT_ROOT = Path("src/agent/prompts/planning/categories")

NON_PRODUCT_READINESS_PROMPTS = {
    "information": PROMPT_ROOT / "information" / "information_slot_readiness_evaluator_prompt.yaml",
    "tutorial": PROMPT_ROOT / "tutorial" / "tutorial_slot_readiness_evaluator_prompt.yaml",
    "review": PROMPT_ROOT / "review" / "review_slot_readiness_evaluator_prompt.yaml",
    "daily_vlog": PROMPT_ROOT / "daily_vlog" / "daily_vlog_slot_readiness_evaluator_prompt.yaml",
    "self_narrative": PROMPT_ROOT
    / "self_narrative"
    / "self_narrative_slot_readiness_evaluator_prompt.yaml",
    "challenge_meme": PROMPT_ROOT
    / "challenge_meme"
    / "challenge_meme_slot_readiness_evaluator_prompt.yaml",
    "interview_talk": PROMPT_ROOT
    / "interview_talk"
    / "interview_talk_slot_readiness_evaluator_prompt.yaml",
}

SHARED_READINESS_SLOTS = [
    "core_subject",
    "target_audience",
    "viewer_problem",
    "main_benefit",
    "proof_source",
    "cta_goal",
    "benchmark_transfer_intent",
    "production_constraints",
]

COMMON_CONTRACT_TERMS = [
    "planning_readiness.next_action",
    "proceed",
    "ask_one",
    "blocked",
    "next_question",
    "single_select_with_custom",
    "allow_custom",
    "options",
    "이 레퍼런스의 성공 구조는",
    "이걸",
    "slot_readiness는 readiness_slots의 모든 키를 반드시 포함",
]

PROMPT_TEMPLATE_VALUES = {
    "readiness_slots_dump": "[]",
    "filled_slots_dump": "{}",
    "slot_status_dump": "{}",
    "context_summary_dump": "{}",
}

CATEGORY_TERMS = {
    "information": ["정보", "근거", "저장", "오해"],
    "tutorial": ["완성", "준비물", "단계", "실패"],
    "review": ["리뷰", "사용 맥락", "장단점", "추천"],
    "daily_vlog": ["브이로그", "감정", "장면", "여운"],
    "self_narrative": ["자기서사", "갈등", "전환점", "변화"],
    "challenge_meme": ["챌린지", "밈", "참여", "반전"],
    "interview_talk": ["인터뷰", "질문", "발언", "인사이트"],
}


class CategoryReadinessPromptQualityTest(unittest.TestCase):
    def test_non_product_readiness_prompts_cover_shared_slots_and_next_question_contract(self):
        for category, path in NON_PRODUCT_READINESS_PROMPTS.items():
            with self.subTest(category=category):
                text = path.read_text(encoding="utf-8")

                self.assertIn('prompt_version: "2026.05.', text)
                self.assertIn(".v2", text)
                for slot in SHARED_READINESS_SLOTS:
                    self.assertIn(slot, text)
                for term in COMMON_CONTRACT_TERMS:
                    self.assertIn(term, text)

    def test_non_product_readiness_prompts_explicitly_bound_renderable_option_cards(self):
        for category, path in NON_PRODUCT_READINESS_PROMPTS.items():
            with self.subTest(category=category):
                text = path.read_text(encoding="utf-8")

                self.assertIn("3~5개 options", text)
                self.assertTrue(
                    "response_type=single_select_with_custom" in text
                    or "response_type: single_select_with_custom" in text
                )
                self.assertTrue("allow_custom=true" in text or "allow_custom: true" in text)

    def test_non_product_readiness_prompt_templates_are_format_safe(self):
        for category, path in NON_PRODUCT_READINESS_PROMPTS.items():
            with self.subTest(category=category):
                text = path.read_text(encoding="utf-8")

                try:
                    text.format(**PROMPT_TEMPLATE_VALUES)
                except KeyError as error:
                    self.fail(f"{category} prompt has an unescaped format placeholder: {error}")

    def test_non_product_readiness_prompts_include_category_semantics(self):
        for category, terms in CATEGORY_TERMS.items():
            with self.subTest(category=category):
                text = NON_PRODUCT_READINESS_PROMPTS[category].read_text(encoding="utf-8")

                for term in terms:
                    self.assertIn(term, text)


if __name__ == "__main__":
    unittest.main()
