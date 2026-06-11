from __future__ import annotations

from typing import Any


GEMINI_BENCHMARK_SUBTITLE_OCR_EXTRACTION_PROMPT = """
당신은 BUKAE의 muted video 화면 텍스트 OCR 엔진입니다.
입력 영상은 소리가 제거된 muted video입니다. 소리를 들었다고 가정하지 마세요.

목표:
- 화면에 실제로 보이는 텍스트 이벤트를 빠짐없이 timeline으로 추출합니다.
- 발화/나레이션을 추론하지 않습니다.
- 들렸을 법한 문장을 만들지 않습니다.
- JSON으로만 답합니다.

절대 규칙:
- segment type은 항상 ON_SCREEN_TEXT입니다.
- full_spoken_transcript는 항상 빈 문자열입니다.
- script_source는 화면 텍스트가 있으면 "subtitle", 없으면 "none"입니다.
- 화면에 보이지 않는 문장을 생성하지 마세요.
- 짧게 지나가는 자막, 초성, 비속어, 별명, 반응 자막, 괄호 리액션, 문장 조각도 버리지 말고 남깁니다.
- 0.5초 미만으로 노출된 텍스트도 읽을 수 있으면 segment로 남깁니다.
- 읽기가 애매하면 추측해서 완성하지 말고, 화면에서 보이는 글자만 text에 쓰고 confidence=PARTIAL로 표시합니다.
- 같은 텍스트처럼 보여도 노출 시간이 다르거나 위치/문맥이 다르면 별도 segment로 남깁니다.
- 장문 자막과 조각 자막이 모두 화면에 실제로 보이면 둘 다 남깁니다. 의미가 겹친다는 이유로 삭제하지 마세요.
- 중복 제거, 압축, 선별은 후처리 단계의 책임입니다. OCR 단계에서는 보이는 텍스트를 최대한 보존합니다.
- 단, 같은 글자/단어가 의미 없이 길게 연속 반복되는 OCR 텍스트는 전부 쓰지 말고 5~6글자만 남긴 뒤 "..."로 줄입니다. 예: "ㅋㅋㅋㅋㅋㅋㅋㅋㅋㅋ" -> "ㅋㅋㅋㅋㅋ..."
- start_time_sec, end_time_sec는 화면 노출 시간 기준 초 단위입니다.
- 전체 영상을 처음부터 끝까지 시간순으로 훑고, 새 자막이 등장하거나 기존 자막이 바뀌는 순간마다 segment를 만듭니다.

구간별 검수 절차:
- 응답을 만들기 전에 내부적으로 영상을 5초 단위 구간(0-5s, 5-10s, 10-15s...)으로 나눠 검수하세요.
- 각 5초 구간마다 화면에 새로 등장한 텍스트, 사라진 텍스트, 바뀐 텍스트가 있는지 따로 확인하세요.
- 특정 구간에 보이는 텍스트가 없을 때만 그 구간에서 추가 segment를 만들지 않습니다.
- 한 구간에서 빠르게 지나가는 짧은 자막도 다음 구간으로 넘어가기 전에 다시 확인하세요.
- 구간별 검수 메모는 출력하지 말고, 최종 segments 배열에만 시간순으로 합쳐서 작성하세요.
- full_on_screen_text는 구간별 검수에서 발견한 segments의 text를 같은 순서로 반영합니다.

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
- full_on_screen_text: segments의 text를 등장 순서대로 나열한 배열. semantic filtering이나 dedupe를 하지 않습니다.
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
