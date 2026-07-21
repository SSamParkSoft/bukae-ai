import json
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from src.platform.generation.generation_runtime import (
    _build_generation_render_parts,
    render_generation_result,
    render_generation_result_async,
)
from src.platform.reference_template import (
    ReferenceTemplateContractError,
    build_reference_template_preparation,
    build_reference_template_preparation_async,
    normalize_reference_template_generation_context,
    normalize_reference_template_planning_context,
    normalize_reference_template_payload,
)
from src.platform.reference_template.contracts import MAX_GENERATION_CONTEXT_CHARS
from src.platform.reference_template.runtime import _reference_template_candidate_schema
from src.platform.reference_transfer import ReferenceTransferContractError
from src.platform.benchmark.script_tracks import build_benchmark_script_tracks


def _candidate(
    scene_number: int,
    original_text: str,
    label: str,
    *,
    field: str = "spoken_transcript",
    reason: str = "원본에서 바꿔야 하는 핵심 가변 요소입니다.",
) -> dict:
    return {
        "sceneNumber": scene_number,
        "field": field,
        "originalText": original_text,
        "label": label,
        "prompt": f"새 영상에서 바꿀 {label}을 입력해주세요.",
        "reason": reason,
    }


def _v1_script_tracks(
    *,
    narration: list[str] | tuple[str, ...] = (),
    subtitles: list[str] | tuple[str, ...] = (),
    narration_ranges: list[tuple[float, float]] | tuple[tuple[float, float], ...] | None = None,
    subtitle_ranges: list[tuple[float, float]] | tuple[tuple[float, float], ...] | None = None,
) -> dict:
    segments = []
    cursor = 0.0
    for segment_type, texts, ranges in (
        ("SPEECH", narration, narration_ranges),
        ("ON_SCREEN_TEXT", subtitles, subtitle_ranges),
    ):
        if ranges is not None and len(ranges) != len(texts):
            raise AssertionError(f"{segment_type} fixture ranges must match text count")
        for index, text in enumerate(texts):
            if ranges is None:
                start_time, end_time = cursor, cursor + 1.0
            else:
                start_time, end_time = ranges[index]
            segments.append(
                {
                    "type": segment_type,
                    "start_time_sec": start_time,
                    "end_time_sec": end_time,
                    "text": text,
                    "is_overlay": False,
                }
            )
            cursor = max(cursor, end_time)
    return build_benchmark_script_tracks({"segments": segments})


class ReferenceTemplateTest(unittest.IsolatedAsyncioTestCase):
    def test_reference_script_is_derived_from_v1_tracks_not_llm_text(self):
        with self.assertRaises(ReferenceTransferContractError):
            build_reference_template_preparation(
                {
                    "referenceTemplateCandidateResponse": {
                        "sceneAdaptationDrafts": [
                            {
                                "sceneNumber": 1,
                                "sourceSceneIds": ["source_scene_1"],
                                "referenceScript": "LLM이 임의로 바꾼 대사",
                                "sceneCore": "도입",
                            }
                        ],
                        "transitionAnalysis": {"scenes": []},
                    },
                    "analysisRawPayload": {
                        "benchmark_scene_transcripts": {
                            "scenes": [
                                {
                                    "sceneNumber": 1,
                                    "sceneId": "source_scene_1",
                                    "startSec": 0,
                                    "endSec": 2,
                                    "spokenTranscript": "legacy 대사",
                                }
                            ]
                        },
                        "benchmark_script_tracks": {
                            "version": "benchmark_script_tracks.v1",
                            "narration_segments": [
                                {"start_time_sec": 0, "end_time_sec": 2, "text": "canonical 대사"}
                            ],
                            "screen_text_events": [],
                            "fixed_overlays": [],
                        },
                    },
                }
            )

    def test_reference_script_is_unavailable_without_v1_tracks(self):
        result = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [_candidate(1, "LLM legacy candidate", "문구")],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "startSec": 0,
                                "endSec": 2,
                                "spokenTranscript": "legacy scene transcript",
                            }
                        ]
                    },
                },
            }
        )

        scene = result["displayFramework"]["scenes"][0]
        self.assertEqual(scene["spokenTranscript"], "")
        self.assertEqual(result["sourceMappings"], [])

    def test_user_payload_cannot_overwrite_canonical_source_scene_ids(self):
        preparation = build_reference_template_preparation(
            {
                "referenceTemplateCandidateResponse": {
                    "sceneAdaptationDrafts": [
                        {
                            "sceneNumber": 1,
                            "sourceSceneIds": ["source_scene_1"],
                            "timeRange": "0.0s - 2.0s",
                            "sourceTimeRange": "10.0s - 12.0s",
                            "sceneCore": "정본 장면",
                        }
                    ],
                    "transitionAnalysis": {"scenes": []},
                },
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {"sceneNumber": 1, "sceneId": "source_scene_1", "startSec": 10, "endSec": 12}
                        ]
                    }
                },
            }
        )

        with self.assertRaises(ReferenceTemplateContractError):
            normalize_reference_template_generation_context(
                {
                    "selectedCreationMode": "reference_template",
                    "referenceTemplate": preparation,
                    "referenceTemplatePayload": {
                        "adaptedScenes": [
                            {
                                "sceneNumber": 1,
                                "sourceSceneIds": ["unknown_scene"],
                                "sourceTimeRange": "0.0s - 1.0s",
                                "timeRange": "0.0s - 1.0s",
                                "finalScript": "사용자 대사",
                            }
                        ]
                    },
                }
            )

    def test_reference_template_preparation_schema_is_scene_adaptation_only(self):
        schema = _reference_template_candidate_schema()

        self.assertEqual(schema["required"], ["sceneAdaptationDrafts", "fixedOverlayNote", "transitionAnalysis"])
        self.assertIn("sceneAdaptationDrafts", schema["properties"])
        self.assertIn("fixedOverlayNote", schema["properties"])
        self.assertIn("transitionAnalysis", schema["properties"])
        self.assertNotIn("candidates", schema["properties"])
        self.assertNotIn("maxItems", schema["properties"]["sceneAdaptationDrafts"])
        transition_type_schema = (
            schema["properties"]["transitionAnalysis"]["properties"]["scenes"]["items"]["properties"]["type"]
        )
        self.assertEqual(transition_type_schema, {"type": "string"})

    def test_reference_template_preparation_prompt_treats_visual_reference_as_filming_pattern(self):
        prompt = Path("src/agent/prompts/generation/shared/reference_template_preparation_prompt.yaml").read_text(
            encoding="utf-8"
        )

        self.assertIn("레퍼런스의 촬영 문법", prompt)
        self.assertIn("원본 인물명/관계명/장소명/가격/메뉴/제품명/사건명", prompt)
        self.assertIn("subjectFocus", prompt)
        self.assertIn("말하는 인물, 반응하는 인물, 손동작, 제품 디테일", prompt)
        self.assertIn("사용자가 쓴 대사에서 실제로 찍을 대상은 생성 단계에서 다시 정합니다", prompt)
        self.assertIn("fixedOverlayNote는 고정자막 카드 오른쪽 Note 패널에 그대로 표시될 코칭 문구입니다", prompt)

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
                "referenceTemplateCandidates": [
                    _candidate(1, "히피펌", "행동/소재"),
                    _candidate(1, "이별", "핵심 상황"),
                ],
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
                    "benchmark_script_tracks": _v1_script_tracks(
                        narration=["난생 처음으로 히피펌을 하러 왔는데요. 무려 이별 당일 찍어놓은 영상이에요."],
                        subtitles=["아침 루틴"],
                    ),
                    "heavy_field": "x" * 5000,
                },
            }
        )

        self.assertEqual(result["displayFramework"]["scenes"][0]["sceneId"], "reference_scene_1")
        slot_texts = [slot["originalText"] for slot in result["slots"]]
        self.assertIn("히피펌", slot_texts)
        self.assertIn("이별", slot_texts)
        self.assertEqual(result["slots"][0]["reason"], "원본에서 바꿔야 하는 핵심 가변 요소입니다")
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

    def test_runtime_preserves_scene_adaptation_drafts_without_slots(self):
        result = build_reference_template_preparation(
            {
                "referenceUsageMode": "structure_transfer",
                "referenceTemplateCandidateResponse": {
                    "sceneAdaptationDrafts": [
                        {
                            "sceneNumber": 1,
                            "role": "hook",
                            "timeRange": "00:00 - 00:05",
                            "sceneCore": "불편한 상황을 한 문장으로 시작",
                            "referenceScript": "5만 2천원 나오셨습니다.",
                            "editableScript": "AI가 바꾸면 안 되는 값",
                            "note": {
                                "sceneRole": "갑질 시작",
                                "referenceDevice": "가격으로 갈등을 시작",
                                "adaptationGuidance": "내 영상에서는 같은 기능의 갈등 문장으로 바꿉니다.",
                                "sourceSpecificElements": ["5만 2천원"],
                            },
                            "visualReference": {
                                "visualRole": "계산대 앞 갈등",
                                "subjectFocus": "말하는 손님과 듣는 직원",
                                "shotComposition": "정면 투샷",
                                "cameraDistance": "미디엄샷",
                                "cameraMovement": "고정",
                                "keyAction": "가격을 듣고 따지는 행동",
                                "pacingNote": "짧게 끊어 긴장감 유지",
                                "avoidCopyingSpecifics": ["순옥이"],
                            },
                        }
                    ],
                    "fixedOverlayNote": {
                        "cardRole": "반복 노출되는 제목형 고정자막을 한 번에 바꾸는 카드입니다.",
                        "editingGuidance": "원본 제목을 새 영상의 전체 상황 제목으로 바꿉니다.",
                        "sourceSpecificElements": ["여자친구 삐졌을 때 대처법"],
                    },
                    "transitionAnalysis": {"scenes": []},
                },
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "00:00 - 00:05",
                                "role": "hook",
                                "spokenTranscript": "5만 2천원 나오셨습니다.",
                                "overlayText": ["여자친구 삐졌을 때 대처법"],
                                "visualSummary": "계산대 앞 대화",
                            }
                        ]
                    },
                    "benchmark_script_tracks": _v1_script_tracks(
                        narration=["5만 2천원 나오셨습니다."],
                        subtitles=["여자친구 삐졌을 때 대처법"],
                    ),
                },
            }
        )

        self.assertEqual(result["slots"], [])
        self.assertEqual(result["sourceMappings"], [])
        draft = result["sceneAdaptationDrafts"][0]
        self.assertEqual(draft["referenceScript"], "5만 2천원 나오셨습니다")
        self.assertEqual(draft["editableScript"], "5만 2천원 나오셨습니다")
        self.assertEqual(draft["overlayText"], ["여자친구 삐졌을 때 대처법"])
        self.assertEqual(draft["editableOverlayText"], ["여자친구 삐졌을 때 대처법"])
        self.assertEqual(result["fixedOverlayNote"]["cardRole"], "반복 노출되는 제목형 고정자막을 한 번에 바꾸는 카드입니다.")
        self.assertEqual(result["fixedOverlayNote"]["sourceSpecificElements"], ["여자친구 삐졌을 때 대처법"])
        self.assertEqual(draft["note"]["sourceSpecificElements"], ["5만 2천원"])
        self.assertEqual(draft["visualReference"]["avoidCopyingSpecifics"], ["순옥이"])
        self.assertIn("sceneOutline", result["generationContext"])
        self.assertNotIn("analysisRawPayload", result["generationContext"])

    def test_scene_adaptation_supports_source_scene_split_and_merge(self):
        result = build_reference_template_preparation(
            {
                "referenceTemplateCandidateResponse": {
                    "sceneAdaptationDrafts": [
                        {
                            "sceneNumber": 1,
                            "sourceSceneIds": ["source_scene_1"],
                            "timeRange": "00:00 - 00:02",
                            "referenceScript": "첫 장면 앞부분",
                            "sceneCore": "첫 장면을 둘로 나눔",
                        },
                        {
                            "sceneNumber": 2,
                            "sourceSceneIds": ["source_scene_1"],
                            "timeRange": "00:02 - 00:04",
                            "referenceScript": "첫 장면 뒷부분",
                            "sceneCore": "첫 장면을 둘로 나눔",
                        },
                        {
                            "sceneNumber": 3,
                            "sourceSceneIds": ["source_scene_2", "source_scene_3"],
                            "timeRange": "00:04 - 00:09",
                            "referenceScript": "두 장면을 하나로 합침",
                            "sceneCore": "두 장면의 공통 흐름",
                        },
                    ],
                    "transitionAnalysis": {"scenes": []},
                },
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "sceneId": "source_scene_1",
                                "sceneTitle": "첫 장면",
                                "scenePoint": "첫 장면의 핵심",
                                "timeRange": "00:00 - 00:04",
                                "role": "도입",
                                "spokenTranscript": "원본 첫 장면",
                            },
                            {
                                "sceneNumber": 2,
                                "sceneId": "source_scene_2",
                                "timeRange": "00:04 - 00:07",
                                "role": "전개",
                                "spokenTranscript": "원본 두 번째 장면",
                            },
                            {
                                "sceneNumber": 3,
                                "sceneId": "source_scene_3",
                                "timeRange": "00:07 - 00:09",
                                "role": "마무리",
                                "spokenTranscript": "원본 세 번째 장면",
                            },
                        ]
                    }
                },
            }
        )

        drafts = result["sceneAdaptationDrafts"]
        self.assertEqual(len(drafts), 3)
        self.assertEqual([draft["sourceSceneIds"] for draft in drafts], [
            ["source_scene_1"],
            ["source_scene_1"],
            ["source_scene_2", "source_scene_3"],
        ])
        self.assertEqual([scene["sourceSceneIds"] for scene in result["displayFramework"]["scenes"]], [
            ["source_scene_1"],
            ["source_scene_1"],
            ["source_scene_2", "source_scene_3"],
        ])
        self.assertEqual(drafts[0]["timeRange"], "00:00 - 00:02")
        self.assertEqual(drafts[2]["sourceTimeRange"], "4.00s - 9.00s")
        self.assertEqual(result["displayFramework"]["scenes"][0]["sceneTitle"], "첫 장면")
        self.assertEqual(result["displayFramework"]["scenes"][0]["scenePoint"], "첫 장면의 핵심")

    def test_step3_preserves_all_canonical_scenes_and_ignores_llm_timing(self):
        canonical_scenes = [
            {
                "sceneNumber": index,
                "timeRange": f"{(index - 1) * 5}.0s - {index * 5}.0s",
                "role": "body",
                "spokenTranscript": f"원본 대사 {index}",
                "onScreenText": f"원본 자막 {index}",
                "visualSummary": f"원본 장면 {index}",
            }
            for index in range(1, 41)
        ]
        llm_drafts = [
            {
                "sceneNumber": index,
                "timeRange": "0.0s - 1.0s",
                "role": "body",
                "sceneCore": f"장면 역할 {index}",
                "referenceScript": f"원본 대사 {index}",
                "visualReference": {},
            }
            for index in range(1, 41)
        ]

        preparation = build_reference_template_preparation(
            {
                "referenceTemplateCandidateResponse": {
                    "sceneAdaptationDrafts": llm_drafts,
                    "transitionAnalysis": {"scenes": []},
                },
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {"scenes": canonical_scenes}
                },
            }
        )

        expected_ranges = [scene["timeRange"] for scene in canonical_scenes]
        self.assertEqual(len(preparation["displayFramework"]["scenes"]), 40)
        self.assertEqual(len(preparation["sceneAdaptationDrafts"]), 40)
        self.assertEqual(len(preparation["generationContext"]["sceneOutline"]), 40)
        self.assertEqual(
            [scene["timeRange"] for scene in preparation["sceneAdaptationDrafts"]],
            expected_ranges,
        )

        compact = normalize_reference_template_generation_context(
            {
                "selectedCreationMode": "reference_template",
                "referenceTemplate": preparation,
                "referenceTemplatePayload": {
                    "displayFramework": [
                        {
                            "blockId": f"reference_scene_{index}",
                            "sceneNumber": index + 1000,
                            "timeRange": "999.0s - 1000.0s",
                            "body": f"사용자 대사 {index}",
                        }
                        for index in range(1, 41)
                    ],
                    "adaptedScenes": [
                        {
                            "sceneNumber": index,
                            "timeRange": "999.0s - 1000.0s",
                            "finalScript": f"최종 대사 {index}",
                        }
                        for index in range(1, 41)
                    ],
                },
            }
        )

        self.assertEqual(compact["displayFrameworkSummary"]["sceneCount"], 40)
        self.assertEqual(len(compact["displayFrameworkSummary"]["scenes"]), 40)
        self.assertEqual(len(compact["sceneAdaptationDrafts"]), 40)
        self.assertEqual(len(compact["adaptedScenes"]), 40)
        self.assertEqual(len(compact["generationContext"]["sceneOutline"]), 40)
        self.assertEqual(
            [scene["timeRange"] for scene in compact["displayFrameworkSummary"]["scenes"]],
            expected_ranges,
        )
        self.assertEqual(
            [scene["sceneNumber"] for scene in compact["displayFrameworkSummary"]["scenes"]],
            list(range(1, 41)),
        )
        self.assertEqual(
            [scene["timeRange"] for scene in compact["adaptedScenes"]],
            expected_ranges,
        )

    def test_step3_compacts_realistic_long_text_without_dropping_40_scene_identity(self):
        long_script = "현실적인 레퍼런스 대사와 화면 설명을 충분히 길게 유지합니다. " * 12
        canonical_scenes = [
            {
                "sceneNumber": index,
                "timeRange": f"{(index - 1) * 4}.0s - {index * 4}.0s",
                "role": "제품의 사용 맥락과 시청자 반응을 연결하는 본문 장면",
                "spokenTranscript": f"{index}번 {long_script}",
                "onScreenText": f"{index}번 핵심 자막 {long_script}",
                "visualSummary": f"{index}번 장면의 인물, 제품, 행동, 구도 설명 {long_script}",
            }
            for index in range(1, 41)
        ]
        preparation = build_reference_template_preparation(
            {
                "referenceTemplateCandidateResponse": {
                    "sceneAdaptationDrafts": [
                        {
                            "sceneNumber": index,
                            "role": "제품의 사용 맥락과 시청자 반응을 연결하는 본문 장면",
                            "sceneCore": long_script,
                            "referenceScript": f"{index}번 {long_script}",
                            "note": {
                                "adaptationGuidance": long_script,
                            },
                            "visualReference": {
                                "visualRole": long_script,
                                "shotComposition": long_script,
                            },
                        }
                        for index in range(1, 41)
                    ],
                    "transitionAnalysis": {"scenes": []},
                },
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {"scenes": canonical_scenes}
                },
            }
        )

        outline = preparation["generationContext"]["sceneOutline"]
        self.assertLessEqual(
            len(json.dumps(preparation["generationContext"], ensure_ascii=False, sort_keys=True)),
            MAX_GENERATION_CONTEXT_CHARS,
        )
        self.assertEqual(len(outline), 40)
        self.assertEqual(
            [(scene["sceneId"], scene["sceneNumber"], scene["timeRange"]) for scene in outline],
            [
                (
                    f"reference_scene_{index}",
                    index,
                    f"{(index - 1) * 4}.0s - {index * 4}.0s",
                )
                for index in range(1, 41)
            ],
        )

    def test_step3_rejects_missing_duplicate_and_unknown_scene_mappings(self):
        canonical_scenes = [
            {
                "sceneNumber": index,
                "timeRange": f"{index - 1}.0s - {index}.0s",
                "spokenTranscript": f"원본 대사 {index}",
            }
            for index in range(1, 4)
        ]

        def draft(scene_number: int) -> dict:
            return {
                "sceneNumber": scene_number,
                "referenceScript": f"원본 대사 {scene_number}",
                "visualReference": {},
            }

        invalid_mappings = {
            "missing": [draft(1), draft(2)],
            "duplicate": [draft(1), draft(1), draft(3)],
            "unknown": [draft(1), draft(2), draft(99)],
        }
        for label, scene_drafts in invalid_mappings.items():
            with self.subTest(label=label), self.assertRaises(ReferenceTemplateContractError):
                build_reference_template_preparation(
                    {
                        "referenceTemplateCandidateResponse": {
                            "sceneAdaptationDrafts": scene_drafts,
                            "transitionAnalysis": {"scenes": []},
                        },
                        "analysisRawPayload": {
                            "benchmark_scene_transcripts": {"scenes": canonical_scenes}
                        },
                    }
                )

        preparation = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [_candidate(1, "원본 대사 1", "핵심 문구")],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {"scenes": canonical_scenes}
                },
            }
        )
        invalid_display_mappings = {
            "missing": [
                {"blockId": "reference_scene_1", "body": "수정 1"},
                {"blockId": "reference_scene_2", "body": "수정 2"},
            ],
            "duplicate": [
                {"blockId": "reference_scene_1", "body": "수정 1"},
                {"blockId": "reference_scene_1", "body": "중복 1"},
                {"blockId": "reference_scene_3", "body": "수정 3"},
            ],
            "unknown": [
                {"blockId": "reference_scene_1", "body": "수정 1"},
                {"blockId": "reference_scene_2", "body": "수정 2"},
                {"blockId": "reference_scene_99", "body": "알 수 없음"},
            ],
        }
        for label, display_scenes in invalid_display_mappings.items():
            with self.subTest(user_mapping=label), self.assertRaises(ReferenceTemplateContractError):
                normalize_reference_template_generation_context(
                    {
                        "selectedCreationMode": "reference_template",
                        "referenceTemplate": preparation,
                        "referenceTemplatePayload": {"displayFramework": display_scenes},
                    }
                )

    def test_step3_preserves_visual_only_scene_with_empty_reference_script(self):
        preparation = build_reference_template_preparation(
            {
                "referenceTemplateCandidateResponse": {
                    "sceneAdaptationDrafts": [
                        {
                            "sceneNumber": 1,
                            "referenceScript": "첫 장면 대사",
                            "sceneCore": "첫 장면",
                            "visualReference": {},
                        },
                        {
                            "sceneNumber": 2,
                            "referenceScript": "",
                            "sceneCore": "대사 없이 제품을 보여주는 장면",
                            "visualReference": {
                                "visualRole": "제품 디테일을 보여준다",
                            },
                        },
                    ],
                    "transitionAnalysis": {"scenes": []},
                },
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "0.0s - 3.0s",
                                "spokenTranscript": "첫 장면 대사",
                            },
                            {
                                "sceneNumber": 2,
                                "timeRange": "3.0s - 6.0s",
                                "spokenTranscript": "",
                                "visualSummary": "제품 디테일 클로즈업",
                            },
                        ]
                    }
                },
            }
        )

        self.assertEqual(len(preparation["sceneAdaptationDrafts"]), 2)
        self.assertEqual(len(preparation["displayFramework"]["scenes"]), 2)
        silent_scene = preparation["sceneAdaptationDrafts"][1]
        self.assertEqual(silent_scene["sceneNumber"], 2)
        self.assertEqual(silent_scene["timeRange"], "3.0s - 6.0s")
        self.assertEqual(silent_scene["referenceScript"], "")
        self.assertEqual(silent_scene["visualReference"]["visualRole"], "제품 디테일을 보여준다")

    def test_preparation_uses_selected_subtitle_source_for_slots(self):
        result = build_reference_template_preparation(
            {
                "scriptSourceChoice": "subtitle",
                "referenceTemplateCandidates": [
                    _candidate(1, "화면 자막 훅", "자막 훅", field="on_screen_text"),
                    _candidate(1, "나레이션 훅", "나레이션 훅", field="spoken_transcript"),
                ],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "0.0s - 2.0s",
                                "spokenTranscript": "나레이션 훅으로 시작합니다.",
                                "onScreenText": "화면 자막 훅",
                            }
                        ]
                    },
                    "benchmark_script_tracks": _v1_script_tracks(
                        narration=["나레이션 훅으로 시작합니다."],
                        subtitles=["화면 자막 훅"],
                    ),
                },
            }
        )

        scene = result["displayFramework"]["scenes"][0]
        self.assertEqual(scene["scriptSource"], "subtitle")
        self.assertIn("[자막 훅]", scene["subtitle"])
        self.assertEqual(scene["spokenTranscript"], "")
        self.assertEqual([slot["originalText"] for slot in result["slots"]], ["화면 자막 훅"])
        self.assertEqual(result["sourceMappings"][0]["field"], "on_screen_text")

    def test_preparation_uses_selected_narration_source_for_slots(self):
        result = build_reference_template_preparation(
            {
                "scriptSourceChoice": "narration",
                "referenceTemplateCandidates": [
                    _candidate(1, "화면 자막 훅", "자막 훅", field="on_screen_text"),
                    _candidate(1, "나레이션 훅", "나레이션 훅", field="spoken_transcript"),
                ],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "0.0s - 2.0s",
                                "spokenTranscript": "나레이션 훅으로 시작합니다.",
                                "onScreenText": "화면 자막 훅",
                            }
                        ]
                    },
                    "benchmark_script_tracks": _v1_script_tracks(
                        narration=["나레이션 훅으로 시작합니다."],
                        subtitles=["화면 자막 훅"],
                    ),
                },
            }
        )

        scene = result["displayFramework"]["scenes"][0]
        self.assertEqual(scene["scriptSource"], "narration")
        self.assertIn("[나레이션 훅]", scene["subtitle"])
        self.assertIn("[나레이션 훅]", scene["spokenTranscript"])
        self.assertEqual([slot["originalText"] for slot in result["slots"]], ["나레이션 훅"])
        self.assertEqual(result["sourceMappings"][0]["field"], "spoken_transcript")

    async def test_async_preparation_prompt_limits_candidates_to_selected_source(self):
        response = {"candidates": [_candidate(1, "화면 자막 훅", "자막 훅", field="on_screen_text")]}
        with patch(
            "src.platform.reference_template.runtime.llm_client.generate_json_structured_async",
            new=AsyncMock(return_value=response),
        ) as generate_json:
            await build_reference_template_preparation_async(
                {
                    "scriptSourceChoice": "subtitle",
                    "analysisRawPayload": {
                        "benchmark_scene_transcripts": {
                            "scenes": [
                                {
                                    "sceneNumber": 1,
                                    "timeRange": "0.0s - 2.0s",
                                    "spokenTranscript": "나레이션 훅으로 시작합니다.",
                                    "onScreenText": "화면 자막 훅",
                                }
                            ]
                        },
                        "benchmark_script_tracks": _v1_script_tracks(
                            narration=["나레이션 훅으로 시작합니다."],
                            subtitles=["화면 자막 훅"],
                        ),
                    },
                }
            )

        prompt = generate_json.await_args.kwargs["prompt"]
        self.assertIn('"scriptSourceChoice": "subtitle"', prompt)
        self.assertIn("화면 자막 훅", prompt)
        self.assertNotIn("나레이션 훅", prompt)

    def test_reference_template_preparation_preserves_scene_transition_analysis(self):
        result = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [
                    _candidate(1, "취업 준비", "핵심 상황"),
                ],
                "referenceTemplateTransitionAnalysis": {
                    "scenes": [
                        {
                            "sceneNumber": 1,
                            "type": "fade",
                            "label": "화면이 서서히 바뀌는 전환",
                            "evidence": "다음 장면으로 넘어갈 때 화면이 부드럽게 사라집니다.",
                            "confidence": 0.81,
                        }
                    ]
                },
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "0.0s - 2.0s",
                                "spokenTranscript": "취업 준비만 1년 했는데 이걸 이제야 발견함.",
                                "onScreenText": "취업준비만 1년 했는데 이걸 이제야 발견함...",
                                "visualSummary": "메모지를 보여주는 장면",
                            }
                        ]
                    },
                    "benchmark_script_tracks": _v1_script_tracks(
                        narration=["취업 준비만 1년 했는데 이걸 이제야 발견함."],
                        subtitles=["취업준비만 1년 했는데 이걸 이제야 발견함..."],
                    ),
                },
            }
        )

        scene = result["displayFramework"]["scenes"][0]
        self.assertEqual(scene["transition"]["type"], "fade")
        self.assertEqual(scene["transition"]["label"], "화면이 서서히 바뀌는 전환")
        self.assertEqual(scene["transition"]["confidence"], 0.81)

        compact = normalize_reference_template_generation_context(
            {
                "selectedCreationMode": "reference_template",
                "referenceTemplate": result,
            }
        )
        self.assertEqual(
            compact["displayFrameworkSummary"]["scenes"][0]["transition"]["label"],
            "화면이 서서히 바뀌는 전환",
        )

    def test_runtime_uses_short_variable_units_instead_of_whole_sentences(self):
        result = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [
                    _candidate(1, "머리", "핵심 소재"),
                ],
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

    def test_runtime_applies_repeated_candidate_to_every_matching_scene(self):
        result = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [
                    _candidate(1, "스윙스", "핵심인물"),
                ],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "0.0s - 2.0s",
                                "spokenTranscript": "스윙스를 떠난 오카시 멤버들 이야기를 나눴습니다.",
                            },
                            {
                                "sceneNumber": 2,
                                "timeRange": "2.0s - 4.0s",
                                "spokenTranscript": "스윙스 형이랑 길게 얘기를 나눴어요.",
                            },
                            {
                                "sceneNumber": 3,
                                "timeRange": "4.0s - 6.0s",
                                "spokenTranscript": "마지막에 스윙스 형이 응원한다고 했습니다.",
                            },
                        ]
                    },
                    "benchmark_script_tracks": _v1_script_tracks(
                        narration=[
                            "스윙스를 떠난 오카시 멤버들 이야기를 나눴습니다.",
                            "스윙스 형이랑 길게 얘기를 나눴어요.",
                            "마지막에 스윙스 형이 응원한다고 했습니다.",
                        ],
                        narration_ranges=[(0.0, 0.5), (2.0, 2.5), (4.0, 4.5)],
                    ),
                },
            }
        )

        scenes = result["displayFramework"]["scenes"]
        self.assertEqual(len(result["slots"]), 1)
        self.assertIn("[핵심인물]를 떠난", scenes[0]["spokenTranscript"])
        self.assertIn("[핵심인물] 형이랑", scenes[1]["spokenTranscript"])
        self.assertIn("[핵심인물] 형이", scenes[2]["spokenTranscript"])
        self.assertEqual(
            [mapping["slotId"] for mapping in result["sourceMappings"]],
            [result["slots"][0]["slotId"]] * 3,
        )

    def test_runtime_extracts_business_copy_slots_as_minimum_semantic_units(self):
        source_text = (
            "글로브는 100% 환불해 드려요. 인플루언서 모집하시느라 저희는 글로브 들어오셔서 "
            "모집 공고 하나만 오픈해 보시라고 말씀드려요. 원고료, 가이드라인에 동의한 "
            "인플루언서만 지원하게 되는데 마음에 드는 분이 없으면 100% 다 환불해 드립니다. "
            "뷰티 전문 인플루언서는 물론이고 원고료는 20만 원부터이고 2차 활용은 평생 무료니까 연락 주세요."
        )
        result = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [
                    _candidate(1, "글로브", "브랜드명"),
                    _candidate(1, "100% 환불", "핵심 혜택"),
                    _candidate(1, "인플루언서 모집", "고객의 목적"),
                    _candidate(1, "모집 공고 하나만 오픈", "최소 행동 요구"),
                    _candidate(1, "원고료, 가이드라인에 동의한", "참여 조건"),
                    _candidate(1, "인플루언서", "메인 타겟"),
                ],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [{"sceneNumber": 1, "timeRange": "0.0s - 10.0s", "spokenTranscript": source_text}]
                    },
                    "benchmark_script_tracks": _v1_script_tracks(narration=[source_text]),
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
            "새벽 루틴 챌린지를 도전한 사람입니다. 아침부터 파도가 웃으면? 해웃음 이런 농담을 하고 "
            "하늘 크래커를 먹었습니다."
        )
        result = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [
                    _candidate(1, "새벽 루틴 챌린지", "핵심 도전/목표"),
                    _candidate(1, "파도가 웃으면? 해웃음", "농담/밈 문구"),
                    _candidate(1, "하늘 크래커", "브랜드/상품명"),
                ],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [{"sceneNumber": 1, "timeRange": "0.0s - 10.0s", "spokenTranscript": source_text}]
                    },
                    "benchmark_script_tracks": _v1_script_tracks(narration=[source_text]),
                }
            }
        )

        slot_texts_by_label = {}
        for slot in result["slots"]:
            slot_texts_by_label.setdefault(slot["label"], []).append(slot["originalText"])

        self.assertIn("새벽 루틴 챌린지", slot_texts_by_label["핵심 도전/목표"])
        self.assertIn("파도가 웃으면? 해웃음", slot_texts_by_label["농담/밈 문구"])
        self.assertIn("하늘 크래커", slot_texts_by_label["브랜드/상품명"])
        self.assertIn("[핵심 도전/목표]", result["displayFramework"]["scenes"][0]["spokenTranscript"])
        self.assertIn("[농담/밈 문구]", result["displayFramework"]["scenes"][0]["spokenTranscript"])
        self.assertIn("[브랜드/상품명]", result["displayFramework"]["scenes"][0]["spokenTranscript"])

    def test_runtime_keeps_generation_context_under_budget_for_long_reference_timeline(self):
        scenes = [
            {
                "sceneNumber": index,
                "timeRange": f"00:{index:02d}-00:{index + 1:02d}",
                "spokenTranscript": f"원본 문구 {index} " + ("긴 나레이션 " * 30),
                "onScreenText": f"화면 자막 {index} " + ("긴 자막 " * 30),
                "visualSummary": "긴 장면 설명 " * 40,
                "sceneFunction": "긴 씬 기능 설명 " * 20,
            }
            for index in range(1, 17)
        ]

        result = build_reference_template_preparation(
            {
                "referenceUsageMode": "structure_transfer",
                "referenceFocusPoint": "자막과 컷 흐름 유지",
                "referenceTemplateCandidates": [
                    _candidate(1, "원본 문구 1", "핵심 문구"),
                ],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {"scenes": scenes},
                },
            }
        )

        encoded_context = json.dumps(result["generationContext"], ensure_ascii=False, sort_keys=True)
        self.assertLessEqual(len(encoded_context), MAX_GENERATION_CONTEXT_CHARS)
        self.assertNotIn("reference_timeline", result["generationContext"]["referenceTransfer"])
        self.assertEqual(result["generationContext"]["referenceTransfer"]["reference_scene_count"], 16)

    def test_generation_context_applies_user_slot_values(self):
        preparation = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [_candidate(1, "원본 문구", "핵심 문구")],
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
                "referenceTemplateCandidates": [_candidate(1, "원본 문구", "핵심 문구")],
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
                "referenceTemplateCandidates": [_candidate(1, "이별", "핵심 상황")],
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
                "referenceTemplateCandidates": [_candidate(1, "원본 훅", "핵심 문구")],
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
        self.assertEqual(parts["strategy_context"]["reference_transfer"]["reference_usage_mode"], "inspiration_only")
        self.assertEqual(parts["strategy_context"]["reference_transfer"]["silent_gap_beats"], [])

    def test_generation_runtime_uses_deterministic_reference_template_scenes(self):
        preparation = build_reference_template_preparation(
            {
                "referenceUsageMode": "structure_transfer",
                "referenceTemplateCandidates": [
                    _candidate(1, "스윙스", "핵심인물"),
                    _candidate(2, "오카시", "팀명"),
                ],
                "referenceTemplateTransitionAnalysis": {
                    "scenes": [
                        {
                            "sceneNumber": 1,
                            "type": "slide",
                            "label": "화면이 오른쪽으로 밀리듯 바뀌는 전환",
                            "evidence": "다음 화면이 옆에서 들어오는 구조입니다.",
                            "confidence": 0.76,
                        }
                    ]
                },
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "0.0s - 3.0s",
                                "spokenTranscript": "스윙스를 떠난 오카시 이야기를 나눕니다.",
                                "onScreenText": "스윙스 이슈",
                                "visualSummary": "출연자가 정면에서 진지한 표정으로 이야기하는 모습",
                            },
                            {
                                "sceneNumber": 2,
                                "timeRange": "3.0s - 7.0s",
                                "spokenTranscript": "오카시 멤버들이 바로 보여드릴게요.",
                                "onScreenText": "오카시 멤버",
                                "visualSummary": "출연자의 표정 변화가 보이는 클로즈업",
                            },
                        ]
                    },
                    "benchmark_script_tracks": _v1_script_tracks(
                        narration=[
                            "스윙스를 떠난 오카시 이야기를 나눕니다.",
                            "오카시 멤버들이 바로 보여드릴게요.",
                        ],
                        subtitles=["스윙스 이슈", "오카시 멤버"],
                        narration_ranges=[(0.0, 0.5), (3.5, 4.0)],
                        subtitle_ranges=[(0.0, 0.5), (3.5, 4.0)],
                    ),
                },
            }
        )
        slot_values = {slot["slotId"]: "침착맨" if slot["label"] == "핵심인물" else "샌드박스" for slot in preparation["slots"]}

        result = render_generation_result(
            {
                "selectedCreationMode": "reference_template",
                "referenceUsageMode": "structure_transfer",
                "referenceTemplate": preparation,
                "referenceTemplateSlotValues": slot_values,
                "projectBrief": {"core_message": "핵심 메시지"},
                "productFactSheet": {"product_name": "테스트"},
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "startSec": 0,
                                "endSec": 3,
                                "spokenTranscript": "스윙스를 떠난 오카시 이야기를 나눕니다.",
                            },
                            {
                                "sceneNumber": 2,
                                "startSec": 7,
                                "endSec": 10,
                                "spokenTranscript": "오카시 멤버들이 바로 보여드릴게요.",
                            },
                        ]
                    }
                },
            }
        )

        scenes = result["guideContent"]["filming_guide"]["scenes"]
        self.assertEqual([scene["beat_id"] for scene in scenes], ["reference_scene_1", "reference_scene_2"])
        self.assertFalse(any("silent_gap" in scene["beat_id"] for scene in scenes))
        self.assertEqual(scenes[0]["narration"], "침착맨을 떠난 샌드박스 이야기를 나눕니다.")
        self.assertEqual(scenes[1]["narration"], "샌드박스 멤버들이 바로 보여드릴게요.")
        self.assertEqual(scenes[0]["transition"], "화면이 오른쪽으로 밀리듯 바뀌는 전환")
        self.assertEqual(scenes[1]["transition"], "전환 방식 판단 불가")
        self.assertIn("출연자가 정면", scenes[0]["subject"])
        self.assertIn("## Scene 1", result["scriptContent"])
        self.assertIn("# Shotlist", result["scriptContent"])
        self.assertIn("## Scene 2", result["scriptContent"])

    def test_generation_runtime_preserves_long_reference_template_timeline(self):
        scenes = [
            {
                "sceneNumber": index,
                "timeRange": f"{(index - 1) * 5}.0s - {index * 5}.0s",
                "spokenTranscript": f"원본 문구 {index}",
                "onScreenText": f"자막 {index}",
                "visualSummary": f"{index}번 장면",
            }
            for index in range(1, 17)
        ]
        preparation = build_reference_template_preparation(
            {
                "referenceUsageMode": "structure_transfer",
                "referenceTemplateCandidates": [_candidate(1, "원본 문구 1", "핵심 문구")],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {"scenes": scenes}
                },
            }
        )
        slot_id = preparation["slots"][0]["slotId"]

        result = render_generation_result(
            {
                "selectedCreationMode": "reference_template",
                "referenceUsageMode": "structure_transfer",
                "referenceTemplate": preparation,
                "referenceTemplateSlotValues": {slot_id: "사용자 문구"},
                "projectBrief": {"core_message": "핵심 메시지"},
                "productFactSheet": {"product_name": "테스트"},
                "analysisRawPayload": {},
            }
        )

        guide = result["guideContent"]["filming_guide"]
        self.assertEqual(guide["meta"]["target_duration_sec"], 80.0)
        self.assertEqual(len(guide["scenes"]), 16)
        self.assertEqual(
            [scene["time_range"] for scene in guide["scenes"]],
            [f"{(index - 1) * 5:.1f}s - {index * 5:.1f}s" for index in range(1, 17)],
        )

    def test_generation_runtime_does_not_copy_script_into_visual_guide_when_visual_is_missing(self):
        preparation = build_reference_template_preparation(
            {
                "referenceUsageMode": "structure_transfer",
                "referenceTemplateCandidates": [_candidate(1, "원본 문구", "핵심 문구")],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "0.0s - 3.0s",
                                "spokenTranscript": "원본 문구를 말합니다.",
                                "onScreenText": "원본 문구를 말합니다.",
                                "visualSummary": "",
                            }
                        ]
                    }
                },
            }
        )
        slot_id = preparation["slots"][0]["slotId"]

        result = render_generation_result(
            {
                "selectedCreationMode": "reference_template",
                "referenceUsageMode": "structure_transfer",
                "referenceTemplate": preparation,
                "referenceTemplateSlotValues": {slot_id: "사용자 문구"},
                "projectBrief": {"core_message": "핵심 메시지"},
                "productFactSheet": {"product_name": "테스트"},
                "analysisRawPayload": {},
            }
        )

        scene = result["guideContent"]["filming_guide"]["scenes"][0]
        self.assertEqual(scene["subject"], "레퍼런스 1번 장면의 화면 구도와 피사체 배치")
        self.assertEqual(scene["must_show"], ["레퍼런스 1번 장면의 화면 구도와 피사체 배치"])
        self.assertNotIn("사용자 문구", scene["subject"])
        self.assertNotIn("사용자 문구", " ".join(scene["must_show"]))

    def test_reference_template_filming_guide_removes_source_specific_visual_words(self):
        context = {
            "selectedCreationMode": "reference_template",
            "analysisRawPayload": {
                "generation_validation_context": {
                    "cps": 8.0,
                    "silence_ratio": 0.1,
                }
            },
            "referenceTemplate": {
                "selectedCreationMode": "reference_template",
                "displayFramework": {"scenes": []},
                "slots": [],
                "sourceMappings": [],
                "replacementDirectives": [],
                "generationContext": {},
                "adaptedScenes": [
                    {
                        "sceneNumber": 1,
                        "role": "hook",
                        "timeRange": "00:00 - 00:05",
                        "sceneCore": "무리한 요구가 시작되는 순간을 보여준다",
                        "referenceScript": "나 순옥이 친구인데 할인 없어요?",
                        "finalScript": "이 신발 오늘 바로 수선 가능해요?",
                        "note": {
                            "sceneRole": "요구가 시작되는 훅",
                            "referenceDevice": "권위를 빌려 요구를 시작하는 장치",
                            "adaptationGuidance": "사용자가 쓴 새 대사의 상황을 기준으로 촬영한다",
                            "sourceSpecificElements": ["순옥이", "손님", "사장", "할인"],
                        },
                        "visualReference": {
                            "visualRole": "요구하는 인물과 당황한 상대를 번갈아 보여주는 장면",
                            "subjectFocus": "손님과 사장",
                            "shotComposition": "음식점 계산대 앞 정면 투샷",
                            "cameraDistance": "허리 위 미디엄 샷",
                            "cameraMovement": "대사 끝에 상대 반응으로 짧게 컷",
                            "keyAction": "손님이 뻔뻔하게 할인 요구",
                            "pacingNote": "대사 직후 0.5초 리액션 컷",
                            "avoidCopyingSpecifics": ["순옥이", "손님", "사장", "음식점", "할인"],
                        },
                    }
                ],
            },
        }

        result = render_generation_result(context)
        scene = result["guideContent"]["filming_guide"]["scenes"][0]
        joined = " ".join(
            [
                str(scene.get("subject", "")),
                " ".join(scene.get("must_show", []) or []),
                str(scene.get("director_note", "")),
                str(scene.get("planning_rationale", "")),
                str(scene.get("reference_mapping", "")),
            ]
        )

        self.assertEqual(scene["narration"], "이 신발 오늘 바로 수선 가능해요?")
        self.assertEqual(scene["subtitle_text"], "이 신발 오늘 바로 수선 가능해요?")
        self.assertEqual(scene["transition"], "바로 다음 장면으로 전환")
        self.assertIn("이 신발 오늘 바로 수선 가능해요?", scene["shot_type"])
        self.assertNotIn("미디엄 샷", scene["shot_type"])
        self.assertNotIn("순옥이", joined)
        self.assertNotIn("음식점", joined)
        self.assertNotIn("할인", joined)
        self.assertNotIn("손님과 사장", joined)
        self.assertIn("촬영 문법", scene["reference_mapping"])
        self.assertTrue(any("말하는 인물" in item or "반응" in item for item in scene["must_show"]))

    def test_reference_template_filming_guide_renumbers_sparse_adapted_scenes(self):
        context = {
            "selectedCreationMode": "reference_template",
            "analysisRawPayload": {
                "generation_validation_context": {
                    "cps": 8.0,
                    "silence_ratio": 0.1,
                }
            },
            "referenceTemplate": {
                "selectedCreationMode": "reference_template",
                "displayFramework": {"scenes": []},
                "slots": [],
                "sourceMappings": [],
                "replacementDirectives": [],
                "generationContext": {},
                "adaptedScenes": [
                    {
                        "sceneNumber": 1,
                        "role": "hook",
                        "timeRange": "00:00 - 00:05",
                        "sceneCore": "첫 장면",
                        "referenceScript": "원본 1",
                        "finalScript": "내 대사 1",
                        "note": {},
                        "visualReference": {},
                    },
                    {
                        "sceneNumber": 8,
                        "role": "cta",
                        "timeRange": "00:05 - 00:10",
                        "sceneCore": "마지막 장면",
                        "referenceScript": "원본 8",
                        "finalScript": "내 대사 2",
                        "note": {},
                        "visualReference": {},
                    },
                ],
            },
        }

        result = render_generation_result(context)
        scenes = result["guideContent"]["filming_guide"]["scenes"]

        self.assertEqual([scene["scene_number"] for scene in scenes], [1, 2])
        self.assertEqual([scene["source_scene_number"] for scene in scenes], [1, 8])
        self.assertIn("레퍼런스 Scene 8", scenes[1]["planning_rationale"])

    def test_reference_template_shot_type_uses_filming_instruction_language(self):
        from src.platform.generation.reference_template_filming_guide_builder import (
            _infer_reference_camera_action,
            _infer_reference_shot_type,
        )

        self.assertEqual(
            _infer_reference_shot_type("인물 얼굴 표정이 크게 보입니다."),
            "얼굴이나 표정이 읽히도록 가까운 거리에서 촬영",
        )
        self.assertNotEqual(_infer_reference_shot_type("인물 얼굴 표정이 크게 보입니다."), "클로즈업")
        self.assertEqual(
            _infer_reference_camera_action("인물이 화면 왼쪽으로 움직입니다."),
            "피사체 움직임을 따라가며 안정적으로 촬영",
        )
        self.assertNotEqual(_infer_reference_camera_action("인물이 화면 왼쪽으로 움직입니다."), "레퍼런스 움직임 유지")

    def test_reference_template_director_text_rejects_shot_jargon_without_rewriting(self):
        from src.platform.generation.reference_template_filming_guide_builder import (
            _merge_reference_template_director_comment,
        )

        scene = {
            "scene_number": 1,
            "shot_type": "방문자가 음식 전체와 매장 분위기를 함께 볼 수 있게 촬영",
            "director_note": "방문자가 음식 전체와 매장 분위기를 함께 볼 수 있게 촬영하세요.",
            "planning_rationale": "방문 권유 대사가 화면 행동으로 보이게 합니다.",
            "reference_mapping": "",
            "emotion_target": "",
        }

        updated = _merge_reference_template_director_comment(
            scene,
            {
                1: {
                    "shot_type": "롱샷",
                    "director_note": "바스트 샷으로 시작하고 다음 컷은 풀샷으로 공간을 보여주세요.",
                    "planning_rationale": "클로즈업이 필요합니다.",
                    "reference_mapping": "전환 리듬만 유지합니다.",
                }
            },
        )

        self.assertEqual(updated["shot_type"], "방문자가 음식 전체와 매장 분위기를 함께 볼 수 있게 촬영")
        self.assertEqual(updated["director_note"], "방문자가 음식 전체와 매장 분위기를 함께 볼 수 있게 촬영하세요.")
        self.assertEqual(updated["planning_rationale"], "방문 권유 대사가 화면 행동으로 보이게 합니다.")
        self.assertEqual(updated["reference_mapping"], "전환 리듬만 유지합니다.")

    def test_generation_runtime_replaces_custom_slots_and_flattens_subtitle_lists(self):
        preparation = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [_candidate(1, "취업준비", "핵심 상황")],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "0.0s - 2.0s",
                                "spokenTranscript": "취업준비만 1년 했는데 이걸 이제야 발견함.",
                                "onScreenText": "취업준비만 1년 했는데 이걸 이제야 발견함.",
                                "visualSummary": "작성할 문항을 보여주며 공고 분석 장면을 촬영합니다.",
                            }
                        ]
                    },
                    "benchmark_script_tracks": _v1_script_tracks(
                        narration=["취업준비만 1년 했는데 이걸 이제야 발견함."],
                        subtitles=["취업준비만 1년 했는데 이걸 이제야 발견함."],
                    ),
                },
            }
        )
        slot_id = preparation["slots"][0]["slotId"]
        preparation["displayFramework"]["scenes"][0]["subtitle"] = "['[핵심 상황]만 1년 했는데 이걸 이제야 발견함.']"

        result = render_generation_result(
            {
                "selectedCreationMode": "reference_template",
                "referenceTemplate": preparation,
                "referenceTemplatePayload": {
                    "slotValues": {
                        slot_id: "릴스 준비",
                        "custom-url": "레퍼런스 URL",
                        "custom-topic": "영상",
                    },
                    "customSlots": [
                        {
                            "slotId": "custom-url",
                            "label": "사용자 지정",
                            "sourceText": "작성할 문항",
                        },
                        {
                            "slotId": "custom-topic",
                            "label": "사용자 지정",
                            "sourceText": "공고 분석",
                        },
                    ],
                },
            }
        )

        scene = result["guideContent"]["filming_guide"]["scenes"][0]
        self.assertEqual(scene["narration"], "릴스 준비만 1년 했는데 이걸 이제야 발견함.")
        self.assertEqual(scene["subtitle_text"], "릴스 준비만 1년 했는데 이걸 이제야 발견함.")
        self.assertNotIn("[", scene["subtitle_text"])
        self.assertIn("레퍼런스 URL을 보여주며 영상 장면", scene["subject"])

    def test_generation_runtime_applies_replacement_directives_to_filming_guide(self):
        preparation = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [_candidate(1, "남친", "핵심 인물")],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "0.0s - 4.0s",
                                "spokenTranscript": "남친이 옷을 골라주는 장면입니다.",
                                "onScreenText": "남친이 옷을 골라주는 장면",
                                "visualSummary": "남친이 옷을 고르는 장면",
                            }
                        ]
                    }
                },
            }
        )
        slot_id = preparation["slots"][0]["slotId"]

        result = render_generation_result(
            {
                "selectedCreationMode": "reference_template",
                "referenceTemplate": preparation,
                "referenceTemplatePayload": {
                    "slotValues": {
                        slot_id: "직원분",
                    },
                    "replacementDirectives": [
                        {
                            "slotId": slot_id,
                            "label": "핵심 인물",
                            "originalText": "남친",
                            "replacementText": "직원분",
                            "source": "ai",
                            "applyTo": ["script", "visualGuide", "directorComment"],
                        }
                    ],
                },
            }
        )

        scene = result["guideContent"]["filming_guide"]["scenes"][0]
        self.assertIn("직원분", scene["subject"])
        self.assertIn("직원분", " ".join(scene["must_show"]))
        self.assertIn("직원분", scene["director_note"])
        self.assertNotIn("남친", scene["subject"])
        self.assertNotIn("남친", " ".join(scene["must_show"]))
        self.assertNotIn("남친", scene["director_note"])

    def test_generation_runtime_uses_latest_frontend_reference_template_payload(self):
        preparation = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [
                    _candidate(1, "재킷", "제품명"),
                    _candidate(2, "팬츠", "제품명"),
                    _candidate(2, "맛집", "핵심 상황"),
                    _candidate(2, "3일", "핵심 상황"),
                ],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "0.0s - 4.0s",
                                "spokenTranscript": "첫 번째는 재킷. 특가까지 확인하세요.",
                                "onScreenText": "첫 번째는 재킷. 특가까지 확인하세요.",
                                "visualSummary": "재킷 이미지를 화면 중앙에 보여주는 장면",
                            },
                            {
                                "sceneNumber": 2,
                                "timeRange": "4.0s - 8.0s",
                                "spokenTranscript": "두 번째는 팬츠. 지금부터 딱 맛집 안에 3일.",
                                "onScreenText": "두 번째는 팬츠. 지금부터 딱 맛집 안에 3일.",
                                "visualSummary": "팬츠 이미지를 화면 중앙에 보여주는 장면",
                            },
                        ]
                    }
                },
            }
        )
        slot_ids = {slot["originalText"]: slot["slotId"] for slot in preparation["slots"]}

        result = render_generation_result(
            {
                "selectedCreationMode": "reference_template",
                "referenceTemplate": preparation,
                "referenceTemplatePayload": {
                    "displayFramework": [
                        {
                            "blockId": "reference_scene_1",
                            "title": "proof_or_demo",
                            "body": "첫 번째는 [제품명]. 특가까지 확인하세요.",
                            "slotIds": [slot_ids["재킷"]],
                        },
                        {
                            "blockId": "reference_scene_2",
                            "title": "proof_or_demo",
                            "body": "두 번째는 [제품명]. 지금부터 딱 [핵심 상황] 안에 [핵심 상황].",
                            "slotIds": [
                                slot_ids["팬츠"],
                                slot_ids["맛집"],
                                slot_ids["3일"],
                            ],
                        },
                    ],
                    "finalScriptScenes": [
                        {
                            "sceneId": "reference_scene_1",
                            "title": "proof_or_demo",
                            "script": "첫 번째는 가방. 특가까지 확인하세요.",
                        },
                        {
                            "sceneId": "reference_scene_2",
                            "title": "proof_or_demo",
                            "script": "두 번째는 반지. 지금부터 딱 선물 맛집 안에 3일.",
                        },
                    ],
                    "slotValues": {
                        slot_ids["재킷"]: "가방",
                        slot_ids["팬츠"]: "반지",
                        slot_ids["맛집"]: "선물 맛집",
                    },
                    "replacementDirectives": [
                        {
                            "slotId": slot_ids["팬츠"],
                            "label": "제품명",
                            "originalText": "팬츠",
                            "replacementText": "반지",
                            "source": "ai",
                            "applyTo": ["script", "visualGuide", "directorComment"],
                        },
                        {
                            "slotId": slot_ids["맛집"],
                            "label": "핵심 상황",
                            "originalText": "맛집",
                            "replacementText": "선물 맛집",
                            "source": "ai",
                            "applyTo": ["script", "visualGuide", "directorComment"],
                        },
                    ],
                },
            }
        )

        scene = result["guideContent"]["filming_guide"]["scenes"][1]
        self.assertEqual(scene["narration"], "두 번째는 반지. 지금부터 딱 선물 맛집 안에 3일.")
        self.assertEqual(scene["subtitle_text"], "두 번째는 반지. 지금부터 딱 선물 맛집 안에 3일.")
        self.assertNotIn("팬츠", scene["narration"])
        self.assertNotIn("맛집 안에 맛집", scene["narration"])
        self.assertIn("반지", scene["subject"])
        self.assertIn("반지", " ".join(scene["must_show"]))
        self.assertNotIn("팬츠 이미지", scene["subject"])
        self.assertNotIn("팬츠 이미지", " ".join(scene["must_show"]))
        self.assertNotIn("레퍼런스 2번 장면", scene["subject"])

    def test_generation_runtime_reinterprets_reference_visuals_with_slot_context(self):
        preparation = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [_candidate(1, "버스정류장", "장소")],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "0.0s - 3.0s",
                                "spokenTranscript": "버스정류장에서 기다리는 장면입니다.",
                                "onScreenText": "버스정류장에서 기다리는 장면입니다.",
                                "visualSummary": "버스 정류장 앞에서 인물이 휴대폰을 들고 서 있는 모습",
                            }
                        ]
                    }
                },
            }
        )
        slot_id = preparation["slots"][0]["slotId"]

        result = render_generation_result(
            {
                "selectedCreationMode": "reference_template",
                "referenceTemplate": preparation,
                "referenceTemplateSlotValues": {slot_id: "지하철역"},
            }
        )

        scene = result["guideContent"]["filming_guide"]["scenes"][0]
        self.assertIn("지하철역", scene["subject"])
        self.assertIn("지하철역", " ".join(scene["must_show"]))
        self.assertIn("새 비주얼 맥락: 지하철역", scene["director_note"])
        self.assertNotIn("버스 정류장", scene["subject"])
        self.assertNotIn("버스정류장", scene["director_note"])

    def test_generation_runtime_flattens_multi_item_stringified_subtitle_lists(self):
        preparation = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [_candidate(1, "취업준비", "핵심 상황")],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "0.0s - 2.0s",
                                "spokenTranscript": "취업준비 1년차입니다.",
                                "onScreenText": "취업준비 1년차입니다.",
                            }
                        ]
                    }
                },
            }
        )
        slot_id = preparation["slots"][0]["slotId"]
        preparation["displayFramework"]["scenes"][0]["subtitle"] = "['[핵심 상황] 1년차입니다.', '이제야 발견함.']"

        result = render_generation_result(
            {
                "selectedCreationMode": "reference_template",
                "referenceTemplate": preparation,
                "referenceTemplateSlotValues": {slot_id: "크리에이터"},
            }
        )

        scene = result["guideContent"]["filming_guide"]["scenes"][0]
        self.assertEqual(scene["subtitle_text"], "크리에이터 1년차입니다. 이제야 발견함.")
        self.assertNotIn("[", scene["subtitle_text"])
        self.assertNotIn("]", scene["subtitle_text"])

    def test_reference_template_director_comment_prompt_prioritizes_final_script_and_filming_language(self):
        from src.platform.generation.reference_template_filming_guide_builder import (
            _reference_template_director_comment_prompt,
        )

        filming_guide = {
            "scenes": [
                {
                    "scene_number": 1,
                    "scene_role": "hook",
                    "time_range": "00:00 - 00:05",
                    "subject": "말하는 인물의 질문과 상대 반응이 함께 보이게 촬영",
                    "shot_type": "허리 위 미디엄 샷",
                    "camera_action": "대사 끝에 상대 반응으로 짧게 컷",
                    "transition": "바로 다음 장면으로 전환",
                    "must_show": ["말하는 인물", "반응 컷"],
                    "narration": "이 신발 오늘 바로 수선 가능해요?",
                    "subtitle_text": "이 신발 오늘 바로 수선 가능해요?",
                    "director_note": "기존 코멘트",
                    "planning_rationale": "기존 근거",
                    "reference_mapping": "기존 매핑",
                }
            ]
        }
        reference_template = {
            "slots": [],
            "replacementDirectives": [
                {"originalText": "순옥이", "replacementText": ""},
                {"originalText": "손님", "replacementText": ""},
            ],
        }

        prompt = _reference_template_director_comment_prompt(
            filming_guide=filming_guide,
            reference_template=reference_template,
        )

        self.assertIn("finalScript 기준", prompt)
        self.assertIn("원본 고유 소재 단어", prompt)
        self.assertIn("촬영감독", prompt)
        self.assertIn("구도, 거리, 움직임, 컷 리듬, 자막 호흡", prompt)
        self.assertIn("레퍼런스 내용을 재현하지 마세요", prompt)

    async def test_async_generation_enriches_reference_template_director_comments(self):
        preparation = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [_candidate(1, "취업준비", "핵심 상황")],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "0.0s - 2.0s",
                                "spokenTranscript": "취업준비만 1년 했는데 이걸 이제야 발견함.",
                                "onScreenText": "취업준비만 1년 했는데 이걸 이제야 발견함.",
                                "visualSummary": "메모지를 든 손을 화면 중앙에 보여주는 디테일 샷",
                            }
                        ]
                    },
                    "benchmark_script_tracks": _v1_script_tracks(
                        narration=["취업준비만 1년 했는데 이걸 이제야 발견함."],
                        subtitles=["취업준비만 1년 했는데 이걸 이제야 발견함."],
                    ),
                },
            }
        )
        slot_id = preparation["slots"][0]["slotId"]
        response = {
            "scenes": [
                {
                    "sceneNumber": 1,
                    "directorNote": "손에 든 메모지가 먼저 읽히도록 화면 중앙에 고정하고, 자막은 손 아래 여백에 짧게 붙이세요.",
                    "planningRationale": "레퍼런스의 발견감은 손에 든 메모지와 짧은 자막이 동시에 보일 때 살아납니다.",
                    "referenceMapping": "원본의 메모지 발견 구조를 크리에이터 준비 상황으로 치환합니다.",
                    "emotionTarget": "드디어 찾았다는 발견감",
                }
            ]
        }

        with patch(
            "src.platform.generation.reference_template_filming_guide_builder.llm_client.generate_json_structured_async",
            new=AsyncMock(return_value=response),
        ) as generate_json:
            result = await render_generation_result_async(
                {
                    "selectedCreationMode": "reference_template",
                    "referenceTemplate": preparation,
                    "referenceTemplateSlotValues": {slot_id: "크리에이터 준비"},
                }
            )

        scene = result["guideContent"]["filming_guide"]["scenes"][0]
        self.assertEqual(generate_json.await_count, 1)
        self.assertEqual(scene["director_note"], response["scenes"][0]["directorNote"])
        self.assertEqual(scene["planning_rationale"], response["scenes"][0]["planningRationale"])
        self.assertEqual(scene["reference_mapping"], response["scenes"][0]["referenceMapping"])
        self.assertEqual(scene["emotion_target"], response["scenes"][0]["emotionTarget"])
        self.assertEqual(scene["subtitle_text"], "크리에이터 준비만 1년 했는데 이걸 이제야 발견함.")
        prompt = generate_json.await_args.kwargs["prompt"]
        self.assertIn("contextTransformRules", prompt)
        self.assertIn("finalScript 기준", prompt)
        self.assertIn("레퍼런스 내용을 재현하지 마세요", prompt)
        self.assertIn("취업준비", prompt)
        self.assertIn("크리에이터 준비", prompt)

    async def test_async_generation_keeps_reference_template_fallback_when_director_comment_llm_fails(self):
        preparation = build_reference_template_preparation(
            {
                "referenceTemplateCandidates": [_candidate(1, "취업준비", "핵심 상황")],
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {
                                "sceneNumber": 1,
                                "timeRange": "0.0s - 2.0s",
                                "spokenTranscript": "취업준비만 1년 했는데 이걸 이제야 발견함.",
                                "onScreenText": "취업준비만 1년 했는데 이걸 이제야 발견함.",
                                "visualSummary": "메모지를 든 손을 화면 중앙에 보여주는 디테일 샷",
                            }
                        ]
                    },
                    "benchmark_script_tracks": _v1_script_tracks(
                        narration=["취업준비만 1년 했는데 이걸 이제야 발견함."],
                        subtitles=["취업준비만 1년 했는데 이걸 이제야 발견함."],
                    ),
                },
            }
        )
        slot_id = preparation["slots"][0]["slotId"]

        with patch(
            "src.platform.generation.reference_template_filming_guide_builder.llm_client.generate_json_structured_async",
            new=AsyncMock(side_effect=RuntimeError("director comment timeout")),
        ):
            result = await render_generation_result_async(
                {
                    "selectedCreationMode": "reference_template",
                    "referenceTemplate": preparation,
                    "referenceTemplateSlotValues": {slot_id: "크리에이터 준비"},
                }
            )

        scene = result["guideContent"]["filming_guide"]["scenes"][0]
        self.assertIn("메모지를 든 손", scene["director_note"])
        self.assertEqual(scene["emotion_target"], "레퍼런스와 같은 장면 감정 유지")
        self.assertEqual(scene["subtitle_text"], "크리에이터 준비만 1년 했는데 이걸 이제야 발견함.")

    async def test_async_preparation_retries_llm_candidate_extraction_once(self):
        response = {
            "candidates": [
                _candidate(1, "주인공 이름", "인물/핵심 대상"),
                _candidate(1, "현장 부스", "이벤트/현장 명칭"),
            ]
        }
        with patch(
            "src.platform.reference_template.runtime.llm_client.generate_json_structured_async",
            new=AsyncMock(side_effect=[RuntimeError("temporary llm failure"), response]),
        ) as generate_json:
            result = await build_reference_template_preparation_async(
                {
                    "analysisRawPayload": {
                        "benchmark_scene_transcripts": {
                            "scenes": [
                                {
                                    "sceneNumber": 1,
                                    "spokenTranscript": "주인공 이름! 현장 부스 가셔서 제 이름 말하세요.",
                                }
                            ]
                        }
                    }
                }
            )

        self.assertEqual(generate_json.await_count, 2)
        self.assertEqual([slot["originalText"] for slot in result["slots"]], ["주인공 이름", "현장 부스"])

    async def test_async_preparation_retries_when_llm_candidates_are_unusable(self):
        unusable_response = {"candidates": [_candidate(1, "없는 문구", "핵심 문구")]}
        usable_response = {"candidates": [_candidate(1, "원본 문구", "핵심 문구")]}
        with patch(
            "src.platform.reference_template.runtime.llm_client.generate_json_structured_async",
            new=AsyncMock(side_effect=[unusable_response, usable_response]),
        ) as generate_json:
            result = await build_reference_template_preparation_async(
                {
                    "analysisRawPayload": {
                        "benchmark_scene_transcripts": {
                            "scenes": [{"sceneNumber": 1, "spokenTranscript": "원본 문구"}]
                        }
                    }
                }
            )

        self.assertEqual(generate_json.await_count, 2)
        self.assertEqual([slot["originalText"] for slot in result["slots"]], ["원본 문구"])

    async def test_async_preparation_fails_after_single_retry(self):
        with patch(
            "src.platform.reference_template.runtime.llm_client.generate_json_structured_async",
            new=AsyncMock(side_effect=[RuntimeError("first"), RuntimeError("second")]),
        ) as generate_json:
            with self.assertRaises(ReferenceTemplateContractError):
                await build_reference_template_preparation_async(
                    {
                        "analysisRawPayload": {
                            "benchmark_scene_transcripts": {
                                "scenes": [{"sceneNumber": 1, "spokenTranscript": "반복 이름! 반복 이름!"}]
                            }
                        }
                    }
                )

        self.assertEqual(generate_json.await_count, 2)

    def test_other_creation_modes_keep_reference_template_empty(self):
        self.assertEqual(normalize_reference_template_generation_context({"selectedCreationMode": "basic"}), {})


if __name__ == "__main__":
    unittest.main()
