from __future__ import annotations

from typing import Any


GEMINI_BENCHMARK_SUBTITLE_OCR_EXTRACTION_PROMPT = """
당신은 BUKAE의 muted video 화면 텍스트 OCR 엔진입니다.
입력 영상은 소리가 제거된 muted video입니다. 소리를 들었다고 가정하지 마세요.

목표:
- 화면에 실제로 보이는 텍스트만 timeline으로 추출합니다.
- 발화/나레이션을 추론하지 않습니다.
- 들렸을 법한 문장을 만들지 않습니다.
- JSON으로만 답합니다.

절대 규칙:
- segment type은 항상 ON_SCREEN_TEXT입니다.
- full_spoken_transcript는 항상 빈 문자열입니다.
- script_source는 화면 텍스트가 있으면 "subtitle", 없으면 "none"입니다.
- 화면에 보이지 않는 문장을 생성하지 마세요.
- 같은 텍스트가 장문/조각으로 중복 잡히면 화면에서 더 자연스럽게 읽히는 단위 하나만 남깁니다.
- start_time_sec, end_time_sec는 화면 노출 시간 기준 초 단위입니다.

role 분류:
- speech_caption: 실제 발화를 받아쓴 것으로 보이는 자막
- content_caption: 영상 핵심 내용/설명 문구
- persistent_title: 계속 떠 있는 제목/주제
- brand_or_source: 브랜드/계정/출처/워터마크
- reaction_or_decoration: 괄호 리액션, 웃음, 감탄, 장식 문구
- cta_or_ui: 좋아요, 저장, 팔로우, 버튼, 앱 UI 텍스트

overlay 검수:
- role을 먼저 분류한 뒤, 마지막에 overlay 여부를 별도로 다시 판별하세요.
- role과 overlay는 서로 배타적이지 않습니다.
- 어떤 role이든 여러 scene에 걸쳐 지속되거나 같은 위치에 반복/고정되어 보이면 is_overlay=true입니다.
- 겹치면 일단 overlay로 판별하세요.
- 브랜드 계정명이 계속 떠 있으면 role=brand_or_source, is_overlay=true입니다.
- 영상 제목이 계속 떠 있으면 role=persistent_title, is_overlay=true입니다.
- 발화 자막이 짧게 등장했다 사라지면 role=speech_caption, is_overlay=false입니다.

출력 스키마:
- version: "benchmark_transcript.v2"
- language: "ko"
- full_spoken_transcript: ""
- full_on_screen_text: 화면 텍스트를 등장 순서대로 나열한 배열
- script_source: "subtitle" 또는 "none"
- script_source_confidence: high, medium, low 중 하나
- script_source_reason: 화면 텍스트 추출 여부와 overlay 판단 기준 요약
- segments: ON_SCREEN_TEXT segment 배열

segment 필수 필드:
- index
- start_time_sec
- end_time_sec
- type: "ON_SCREEN_TEXT"
- text
- confidence: OBSERVED, PARTIAL, UNAVAILABLE 중 하나
- notes
- subtitle_role: speech_caption, content_caption, persistent_title, brand_or_source, reaction_or_decoration, cta_or_ui 중 하나
- is_overlay: true 또는 false
- overlay_type: none, persistent, repeated, fixed_position, unknown 중 하나
""".strip()


GEMINI_BENCHMARK_SUBTITLE_OCR_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "version": {"type": "string"},
        "language": {"type": "string"},
        "full_spoken_transcript": {"type": "string"},
        "full_on_screen_text": {"type": "array", "items": {"type": "string"}},
        "script_source": {"type": "string", "enum": ["subtitle", "none", "uncertain"]},
        "script_source_confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "script_source_reason": {"type": "string"},
        "segments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "index": {"type": "number"},
                    "start_time_sec": {"type": "number"},
                    "end_time_sec": {"type": "number"},
                    "type": {"type": "string", "enum": ["ON_SCREEN_TEXT"]},
                    "text": {"type": "string"},
                    "confidence": {"type": "string", "enum": ["OBSERVED", "PARTIAL", "UNAVAILABLE"]},
                    "notes": {"type": "string"},
                    "subtitle_role": {
                        "type": "string",
                        "enum": [
                            "speech_caption",
                            "content_caption",
                            "persistent_title",
                            "brand_or_source",
                            "reaction_or_decoration",
                            "cta_or_ui",
                        ],
                    },
                    "is_overlay": {"type": "boolean"},
                    "overlay_type": {
                        "type": "string",
                        "enum": ["none", "persistent", "repeated", "fixed_position", "unknown"],
                    },
                },
                "required": [
                    "index",
                    "start_time_sec",
                    "end_time_sec",
                    "type",
                    "text",
                    "confidence",
                    "notes",
                    "subtitle_role",
                    "is_overlay",
                    "overlay_type",
                ],
            },
        },
    },
    "required": [
        "version",
        "language",
        "full_spoken_transcript",
        "full_on_screen_text",
        "script_source",
        "script_source_confidence",
        "script_source_reason",
        "segments",
    ],
}


__all__ = [
    "GEMINI_BENCHMARK_SUBTITLE_OCR_EXTRACTION_PROMPT",
    "GEMINI_BENCHMARK_SUBTITLE_OCR_RESPONSE_SCHEMA",
]
