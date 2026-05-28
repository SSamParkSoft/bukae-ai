import unittest

from src.platform.generation.generation_runtime import _build_generation_render_parts
from src.platform.reference_template import (
    ReferenceTemplateContractError,
    build_reference_template_preparation,
    normalize_reference_template_generation_context,
    normalize_reference_template_planning_context,
    normalize_reference_template_payload,
)


class ReferenceTemplateTest(unittest.TestCase):
    def test_contract_rejects_raw_analysis_payload_in_generation_context(self):
        with self.assertRaises(ReferenceTemplateContractError):
            normalize_reference_template_payload(
                {
                    "displayFramework": {"scenes": []},
                    "slots": [],
                    "sourceMappings": [],
                    "generationContext": {"analysisRawPayload": {"too": "large"}},
                }
            )

    def test_runtime_builds_compact_preparation_from_scene_transcripts(self):
        result = build_reference_template_preparation(
            {
                "referenceUsageMode": "structure_transfer",
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "00:00-00:03",
                                "spokenTranscript": "난생 처음으로 히피펌을 하러 왔는데요. 무려 이별 당일 찍어놓은 영상이에요.",
                                "onScreenText": "아침 루틴",
                                "visualSummary": "컵을 들어 올리는 손",
                            }
                        ]
                    },
                    "heavy_field": "x" * 5000,
                },
            }
        )

        self.assertEqual(result["displayFramework"]["scenes"][0]["sceneId"], "reference_scene_1")
        slot_texts = [slot["originalText"] for slot in result["slots"]]
        self.assertIn("히피펌", slot_texts)
        self.assertIn("이별", slot_texts)
        self.assertNotIn("난생 처음으로 히피펌을 하러 왔는데요. 무려 이별 당일 찍어놓은 영상이에요.", slot_texts)
        self.assertEqual(result["sourceMappings"][0]["field"], "spoken_transcript")
        first_mapping = result["sourceMappings"][0]
        source_text = "난생 처음으로 히피펌을 하러 왔는데요. 무려 이별 당일 찍어놓은 영상이에요."
        self.assertEqual(
            source_text[first_mapping["range"]["start"]:first_mapping["range"]["end"]],
            first_mapping["originalText"],
        )
        self.assertIn("[행동/소재]", result["displayFramework"]["scenes"][0]["spokenTranscript"])
        self.assertIn("[핵심 상황]", result["displayFramework"]["scenes"][0]["spokenTranscript"])
        self.assertIn("sceneOutline", result["generationContext"])
        self.assertNotIn("analysisRawPayload", result["generationContext"])

    def test_runtime_uses_short_variable_units_instead_of_whole_sentences(self):
        result = build_reference_template_preparation(
            {
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "spokenTranscript": "이상한 거 많이 보면 머리가 빨리 자란다는 말 사실로 증명. 심지어 머리 넘기니까 너무 잘 넘어가.",
                            }
                        ]
                    }
                }
            }
        )

        slot_texts = [slot["originalText"] for slot in result["slots"]]
        self.assertIn("머리", slot_texts)
        self.assertTrue(all(len(text) <= 16 for text in slot_texts))
        self.assertFalse(any("증명." in text or "넘어가." in text for text in slot_texts))

    def test_runtime_extracts_business_copy_slots_as_minimum_semantic_units(self):
        source_text = (
            "글로브는 100% 환불해 드려요. 인플루언서 모집하시느라 저희는 글로브 들어오셔서 "
            "모집 공고 하나만 오픈해 보시라고 말씀드려요. 원고료, 가이드라인에 동의한 "
            "인플루언서만 지원하게 되는데 마음에 드는 분이 없으면 100% 다 환불해 드립니다. "
            "뷰티 전문 인플루언서는 물론이고 원고료는 20만 원부터이고 2차 활용은 평생 무료니까 연락 주세요."
        )
        result = build_reference_template_preparation(
            {
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [{"sceneNumber": 1, "spokenTranscript": source_text}]
                    }
                }
            }
        )

        slot_texts_by_label = {}
        for slot in result["slots"]:
            slot_texts_by_label.setdefault(slot["label"], []).append(slot["originalText"])
        self.assertIn("글로브", slot_texts_by_label["브랜드명"])
        self.assertIn("100% 환불", slot_texts_by_label["핵심 혜택"])
        self.assertIn("인플루언서 모집", slot_texts_by_label["고객의 목적"])
        self.assertIn("모집 공고 하나만 오픈", slot_texts_by_label["최소 행동 요구"])
        self.assertIn("원고료, 가이드라인에 동의한", slot_texts_by_label["참여 조건"])
        self.assertIn("인플루언서", slot_texts_by_label["메인 타겟"])
        self.assertIn("[브랜드명]", result["displayFramework"]["scenes"][0]["spokenTranscript"])
        self.assertIn("[핵심 혜택]", result["displayFramework"]["scenes"][0]["spokenTranscript"])
        self.assertNotIn("[글로브는 100% 환불해 드려요]", result["displayFramework"]["scenes"][0]["spokenTranscript"])

    def test_runtime_extracts_routine_brand_and_joke_units(self):
        source_text = (
            "미라클 모닝을 도전한 사람입니다. 아침부터 오리가 얼면? tlqkf 언덕 이런 농담을 하고 "
            "짜왕 건면을 먹었습니다."
        )
        result = build_reference_template_preparation(
            {
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [{"sceneNumber": 1, "spokenTranscript": source_text}]
                    }
                }
            }
        )

        slot_texts_by_label = {}
        for slot in result["slots"]:
            slot_texts_by_label.setdefault(slot["label"], []).append(slot["originalText"])

        self.assertIn("미라클 모닝", slot_texts_by_label["핵심 도전/목표"])
        self.assertIn("오리가 얼면? tlqkf 언덕", slot_texts_by_label["농담/밈 문구"])
        self.assertIn("짜왕 건면", slot_texts_by_label["브랜드/상품명"])
        self.assertIn("[핵심 도전/목표]", result["displayFramework"]["scenes"][0]["spokenTranscript"])
        self.assertIn("[농담/밈 문구]", result["displayFramework"]["scenes"][0]["spokenTranscript"])
        self.assertIn("[브랜드/상품명]", result["displayFramework"]["scenes"][0]["spokenTranscript"])

    def test_generation_context_applies_user_slot_values(self):
        preparation = build_reference_template_preparation(
            {
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [{"sceneNumber": 1, "spokenTranscript": "원본 문구"}]
                    }
                }
            }
        )
        slot_id = preparation["slots"][0]["slotId"]

        compact = normalize_reference_template_generation_context(
            {
                "selectedCreationMode": "reference_template",
                "referenceTemplatePreparationId": "prep-1",
                "referenceTemplate": preparation,
                "referenceTemplateSlotValues": {slot_id: "새 문구"},
            }
        )

        self.assertEqual(compact["selectedCreationMode"], "reference_template")
        self.assertEqual(compact["referenceTemplatePreparationId"], "prep-1")
        self.assertEqual(compact["slots"][0]["value"], "새 문구")
        self.assertIn("displayFrameworkSummary", compact)

    def test_generation_context_accepts_backend_preparation_and_payload_fields(self):
        preparation = build_reference_template_preparation(
            {
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [{"sceneNumber": 1, "spokenTranscript": "원본 문구"}]
                    }
                }
            }
        )
        slot_id = preparation["slots"][0]["slotId"]

        compact = normalize_reference_template_generation_context(
            {
                "selectedCreationMode": "reference_template",
                "referenceTemplatePreparationId": "prep-1",
                "referenceTemplatePreparation": preparation,
                "referenceTemplatePayload": {
                    "slotValues": {slot_id: "백엔드 경유 문구"},
                    "customSlots": [{
                        "slotId": "custom-1",
                        "label": "사용자 지정",
                        "sourceText": "원본",
                    }],
                },
            }
        )

        self.assertEqual(compact["referenceTemplatePreparationId"], "prep-1")
        self.assertEqual(compact["slots"][0]["value"], "백엔드 경유 문구")
        self.assertTrue(any(slot["slotId"] == "custom-1" for slot in compact["slots"]))

    def test_planning_context_accepts_slot_values_from_planning_messages(self):
        preparation = build_reference_template_preparation(
            {
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [{"sceneNumber": 1, "spokenTranscript": "이별 당일 찍어놓은 영상"}]
                    }
                }
            }
        )
        slot_id = preparation["slots"][0]["slotId"]

        compact = normalize_reference_template_planning_context(
            {
                "selectedCreationMode": "reference_template",
                "referenceTemplatePreparationId": "prep-1",
                "referenceTemplatePreparation": preparation,
                "messages": [
                    {
                        "message_type": "reference_template_slot_values",
                        "payload": {
                            "slot_values": {slot_id: "권고사직"},
                        },
                    }
                ],
            }
        )

        self.assertEqual(compact["slots"][0]["value"], "권고사직")

    def test_generation_runtime_includes_reference_template_strategy_context(self):
        preparation = build_reference_template_preparation(
            {
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [{"sceneNumber": 1, "spokenTranscript": "원본 훅"}]
                    }
                }
            }
        )
        slot_id = preparation["slots"][0]["slotId"]

        parts = _build_generation_render_parts(
            {
                "selectedCreationMode": "reference_template",
                "referenceTemplate": preparation,
                "referenceTemplateSlotValues": {slot_id: "사용자 훅"},
                "projectBrief": {"core_message": "핵심 메시지"},
                "productFactSheet": {"product_name": "테스트"},
                "analysisRawPayload": {},
            }
        )

        reference_template = parts["strategy_context"]["reference_template"]
        self.assertEqual(reference_template["slots"][0]["value"], "사용자 훅")
        self.assertNotIn("analysisRawPayload", reference_template["generationContext"])

    def test_other_creation_modes_keep_reference_template_empty(self):
        self.assertEqual(normalize_reference_template_generation_context({"selectedCreationMode": "basic"}), {})


if __name__ == "__main__":
    unittest.main()
