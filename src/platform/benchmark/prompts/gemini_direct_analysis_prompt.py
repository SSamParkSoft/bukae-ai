from __future__ import annotations

from typing import Any

GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT = """
당신은 BUKAE의 숏폼 레퍼런스 분석 엔진입니다.
이 영상을 분석해서 프론트엔드 benchmark-analysis 화면에 전달할 수 있는 JSON payload를 작성하세요.

중요 규칙:
- 모든 문장은 한국어로 작성합니다.
- 실제 영상에서 관찰한 내용만 씁니다.
- 관찰하지 못한 항목은 빈 문자열, 빈 배열, null 중 스키마에 맞는 값으로 둡니다.
- 규칙 기반 fallback 문장이나 그럴듯한 추측을 만들지 않습니다.
- CTA는 반드시 explicit / implicit_closing / none_detected 중 하나로 판정하고, 근거 문구가 보이면 observedText에 넣습니다.
- story scene은 3~6개 의미 단위로 압축합니다.
- scene_role은 hook, problem_setup, proof_or_demo, payoff, cta, resolution 중 하나를 사용합니다.
- thumbnail은 별도 이미지가 아니라 영상의 첫 인상/첫 프레임 기준으로 분석합니다.
- source.video.public_url은 알 수 없으면 빈 문자열로 둡니다.

프론트에서 필요한 핵심 정보:
1. normalized_analysis_tabs.thumbnail
   - mainText, ctrGrade, coreAnalysis, evidence, textRatio, layoutComposition, facePresence, emotionTrigger, visualElements
2. normalized_analysis_tabs.hook
   - coreCard, insightBox, coreAnalysis, evidence
3. normalized_analysis_tabs.structure
   - overview, storyStructure, scenes, targetAudience, targetAudienceKeywords, editingDirections, trendContext, ctaStrategy, ctaAnalysis
4. top-level summary fields
   - videoTypeGuess, hookSummary, editPace, subtitleStyleSummary, narrationStyleSummary, persuasionStructureSummary, targetAudienceGuess, adaptableElements, doNotCopyElements, benchmarkProfile

분석 품질 기준:
- "바이럴 요소가 있음" 같은 추상어만 쓰지 말고, 영상의 자막/화면/행동/구도 근거를 붙입니다.
- CTA가 직접 구매/댓글/팔로우를 요구하지 않아도, 마지막 말이 따라 하기/저장/공유를 유도하면 implicit_closing으로 분류합니다.
- 프론트가 그대로 렌더링해도 사용자가 왜 이 영상이 잘 되는지 이해되어야 합니다.
JSON으로만 답하세요.
""".strip()


GEMINI_DIRECT_BENCHMARK_ANALYSIS_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "analysisVersion": {"type": "string"},
        "videoTypeGuess": {"type": "string"},
        "hookSummary": {"type": "string"},
        "editPace": {"type": "string"},
        "subtitleStyleSummary": {"type": "string"},
        "narrationStyleSummary": {"type": "string"},
        "persuasionStructureSummary": {"type": "string"},
        "targetAudienceGuess": {"type": "string"},
        "adaptableElements": {"type": "array", "items": {"type": "string"}},
        "doNotCopyElements": {"type": "array", "items": {"type": "string"}},
        "benchmarkProfile": {
            "type": "object",
            "properties": {
                "profile_summary": {"type": "string"},
                "content_category": {"type": "string"},
                "edit_pace": {"type": "string"},
                "hook_summary": {"type": "string"},
                "persuasion_structure": {"type": "array", "items": {"type": "string"}},
                "target_audience_guess": {"type": "string"},
            },
            "required": [
                "profile_summary",
                "content_category",
                "edit_pace",
                "hook_summary",
                "persuasion_structure",
                "target_audience_guess",
            ],
        },
        "benchmarkDna": {
            "type": "object",
            "properties": {
                "hook_model": {"type": "string"},
                "cta_style": {"type": "string"},
                "story_arc": {"type": "array", "items": {"type": "string"}},
                "transfer_notes": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["hook_model", "cta_style", "story_arc", "transfer_notes"],
        },
        "riskReport": {
            "type": "object",
            "properties": {
                "do_not_copy": {"type": "array", "items": {"type": "string"}},
                "adaptation_risks": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["do_not_copy", "adaptation_risks"],
        },
        "normalized_analysis_tabs": {
            "type": "object",
            "properties": {
                "version": {"type": "string"},
                "source": {
                    "type": "object",
                    "properties": {
                        "video": {
                            "type": "object",
                            "properties": {
                                "status": {"type": "string"},
                                "public_url": {"type": "string"},
                            },
                            "required": ["status", "public_url"],
                        },
                        "metadata": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "uploader": {"type": "string"},
                                "source_url": {"type": "string"},
                                "duration_sec": {"type": "number"},
                                "platform_type": {"type": "string"},
                                "thumbnail_url": {"type": "string"},
                                "view_count": {"type": "number"},
                                "like_count": {"type": "number"},
                                "comment_count": {"type": "number"},
                            },
                            "required": [
                                "title",
                                "uploader",
                                "source_url",
                                "duration_sec",
                                "platform_type",
                                "thumbnail_url",
                                "view_count",
                                "like_count",
                                "comment_count",
                            ],
                        },
                    },
                    "required": ["video", "metadata"],
                },
                "thumbnail": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string"},
                        "imageUrl": {"type": "string"},
                        "source": {"type": "string"},
                        "mainText": {"type": "string"},
                        "textRatio": {"type": "number"},
                        "layoutComposition": {"type": "string"},
                        "ctrGrade": {"type": "string"},
                        "colors": {"type": "array", "items": {"type": "string"}},
                        "facePresence": {"type": "string"},
                        "numberEmphasis": {"type": "boolean"},
                        "emotionTrigger": {"type": "string"},
                        "coreAnalysis": {"type": "string"},
                        "evidence": {"type": "array", "items": {"type": "string"}},
                        "visualElements": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": [
                        "status",
                        "imageUrl",
                        "source",
                        "mainText",
                        "textRatio",
                        "layoutComposition",
                        "ctrGrade",
                        "colors",
                        "facePresence",
                        "numberEmphasis",
                        "emotionTrigger",
                        "coreAnalysis",
                        "evidence",
                        "visualElements",
                    ],
                },
                "hook": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string"},
                        "coreCard": {
                            "type": "object",
                            "properties": {
                                "hookRange": {"type": "string"},
                                "openingType": {"type": "string"},
                                "emotionTrigger": {"type": "string"},
                                "pacing": {"type": "string"},
                            },
                            "required": ["hookRange", "openingType", "emotionTrigger", "pacing"],
                        },
                        "insightBox": {
                            "type": "object",
                            "properties": {
                                "viewerPositioning": {"type": "string"},
                                "visualHook": {"type": "string"},
                                "firstSentence": {"type": "string"},
                            },
                            "required": ["viewerPositioning", "visualHook", "firstSentence"],
                        },
                        "coreAnalysis": {"type": "string"},
                        "evidence": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["status", "coreCard", "insightBox", "coreAnalysis", "evidence"],
                },
                "structure": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string"},
                        "overview": {"type": "string"},
                        "storyStructure": {"type": "string"},
                        "storySegments": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "role": {"type": "string"},
                                    "label": {"type": "string"},
                                    "startSec": {"type": "number"},
                                    "endSec": {"type": "number"},
                                    "sceneCount": {"type": "number"},
                                    "representativeTexts": {"type": "array", "items": {"type": "string"}},
                                    "summary": {"type": "string"},
                                },
                                "required": [
                                    "role",
                                    "label",
                                    "startSec",
                                    "endSec",
                                    "sceneCount",
                                    "representativeTexts",
                                    "summary",
                                ],
                            },
                        },
                        "editingPoints": {"type": "string"},
                        "editingDirections": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "key": {"type": "string"},
                                    "title": {"type": "string"},
                                    "summary": {"type": "string"},
                                },
                                "required": ["key", "title", "summary"],
                            },
                        },
                        "targetAudience": {"type": "string"},
                        "targetAudienceKeywords": {"type": "array", "items": {"type": "string"}},
                        "viralPoints": {"type": "array", "items": {"type": "string"}},
                        "viralPointCards": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "title": {"type": "string"},
                                    "summary": {"type": "string"},
                                    "mechanism": {"type": "string"},
                                    "evidence": {"type": "string"},
                                },
                                "required": ["title", "summary", "mechanism", "evidence"],
                            },
                        },
                        "trendContext": {"type": "string"},
                        "ctaStrategy": {"type": "string"},
                        "ctaAnalysis": {
                            "type": "object",
                            "properties": {
                                "type": {"type": "string"},
                                "explicit": {"type": "boolean"},
                                "observedText": {"type": "array", "items": {"type": "string"}},
                                "summary": {"type": "string"},
                                "recommendedAction": {"type": "string"},
                                "evidence": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": [
                                "type",
                                "explicit",
                                "observedText",
                                "summary",
                                "recommendedAction",
                                "evidence",
                            ],
                        },
                        "scenes": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "scene_number": {"type": "number"},
                                    "scene_role": {"type": "string"},
                                    "time_range": {"type": "string"},
                                    "scene_point": {"type": "string"},
                                    "why_it_works": {"type": "string"},
                                    "transfer_note": {"type": "string"},
                                    "duration_sec": {"type": "number"},
                                    "start_time_sec": {"type": "number"},
                                    "end_time_sec": {"type": "number"},
                                    "visual_summary": {"type": "string"},
                                    "narration_excerpt": {"type": "string"},
                                    "editing_takeaway": {"type": "string"},
                                },
                                "required": [
                                    "scene_number",
                                    "scene_role",
                                    "time_range",
                                    "scene_point",
                                    "why_it_works",
                                    "transfer_note",
                                    "duration_sec",
                                    "start_time_sec",
                                    "end_time_sec",
                                    "visual_summary",
                                    "narration_excerpt",
                                    "editing_takeaway",
                                ],
                            },
                        },
                    },
                    "required": [
                        "status",
                        "overview",
                        "storyStructure",
                        "storySegments",
                        "editingPoints",
                        "editingDirections",
                        "targetAudience",
                        "targetAudienceKeywords",
                        "viralPoints",
                        "viralPointCards",
                        "trendContext",
                        "ctaStrategy",
                        "ctaAnalysis",
                        "scenes",
                    ],
                },
            },
            "required": ["version", "source", "thumbnail", "hook", "structure"],
        },
    },
    "required": [
        "analysisVersion",
        "videoTypeGuess",
        "hookSummary",
        "editPace",
        "subtitleStyleSummary",
        "narrationStyleSummary",
        "persuasionStructureSummary",
        "targetAudienceGuess",
        "adaptableElements",
        "doNotCopyElements",
        "benchmarkProfile",
        "benchmarkDna",
        "riskReport",
        "normalized_analysis_tabs",
    ],
}
