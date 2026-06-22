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
- overlay는 화면에서 같은 높이/위치에 유지되거나 반복 고정되어 보이는 텍스트입니다.
- 짧게 한 번 나타났다가 사라지는 텍스트는 overlay가 아닙니다. 이런 경우 is_overlay=false로 두세요.
- 발화 내용에 맞춰 계속 바뀌는 일반 자막은 speech_caption이며, 같은 위치에 나타나더라도 is_overlay=false입니다.
- persistent_title로 판단하려면 제목/주제 텍스트가 짧게 사라지지 않고 같은 높이/위치에서 유지되어야 합니다.
- persistent_title 또는 is_overlay=true로 판단한 segment는 실제 영상에서 관측한 전체 노출 구간을 start_time_sec와 end_time_sec에 반드시 반영하세요.
- overlay인지 애매하거나 지속 시간을 확인할 수 없으면 is_overlay=false 또는 subtitle_role=unknown/content_caption으로 낮추세요.
- 브랜드 계정명, 워터마크, 출처가 계속 떠 있으면 role=brand_or_source, is_overlay=true입니다.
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


def build_gemini_benchmark_subtitle_ocr_chunk_prompt(
    *,
    start_time_sec: float,
    end_time_sec: float,
    local_clip: bool = False,
    original_start_time_sec: float | None = None,
    original_end_time_sec: float | None = None,
) -> str:
    if local_clip:
        original_start = float(original_start_time_sec or 0.0)
        original_end = float(original_end_time_sec or original_start)
        return (
            f"{GEMINI_BENCHMARK_SUBTITLE_OCR_EXTRACTION_PROMPT}\n\n"
            "추가 범위 제한:\n"
            f"- 이번 호출 영상은 원본 muted 영상의 {original_start:.1f}초부터 {original_end:.1f}초까지를 실제로 잘라낸 clip입니다.\n"
            f"- 이 clip 안에서만 실제로 보이는 화면 텍스트를 {start_time_sec:.1f}초부터 {end_time_sec:.1f}초까지 OCR합니다.\n"
            "- start_time_sec와 end_time_sec는 반드시 clip 내부 0초 기준 상대 시간으로 작성합니다.\n"
            "- 원본 전체 영상 기준 시간이 아니라 clip 기준 시간을 씁니다. 서버가 원본 시간으로 보정합니다.\n"
            "- clip 밖에서 등장하는 화면 텍스트는 추정하거나 포함하지 않습니다.\n"
            "- 구간 경계에 걸친 자막은 보이는 만큼만 포함하고 confidence를 PARTIAL로 둡니다.\n"
        )
    return (
        f"{GEMINI_BENCHMARK_SUBTITLE_OCR_EXTRACTION_PROMPT}\n\n"
        "추가 범위 제한:\n"
        f"- 이번 호출에서는 muted 영상 전체가 아니라 {start_time_sec:.1f}초부터 {end_time_sec:.1f}초까지의 구간만 OCR합니다.\n"
        "- start_time_sec와 end_time_sec는 반드시 전체 영상 기준 절대 시간으로 작성합니다.\n"
        "- 지정 구간 밖에서만 등장하는 화면 텍스트는 포함하지 않습니다.\n"
        "- 구간 경계에 걸친 자막은 보이는 만큼만 포함하고 confidence를 PARTIAL로 둡니다.\n"
    )


def build_gemini_benchmark_subtitle_ocr_compact_retry_prompt(
    *,
    start_time_sec: float,
    end_time_sec: float,
    failure_excerpt: str,
) -> str:
    return (
        f"{GEMINI_BENCHMARK_SUBTITLE_OCR_EXTRACTION_PROMPT}\n\n"
        "추가 재시도 지시:\n"
        f"- 이전 OCR 호출이 출력 길이 문제로 실패했습니다. 실패 단서: {str(failure_excerpt)[:900]}\n"
        f"- {start_time_sec:.1f}초부터 {end_time_sec:.1f}초까지의 화면 텍스트만 다시 OCR합니다.\n"
        "- 의미 없이 반복되는 장식/목록/동일 텍스트는 OCR 규칙에 따라 5~6글자와 \"...\"로 줄입니다.\n"
        "- 그래도 실제로 보이는 서로 다른 자막 이벤트는 누락하지 않습니다.\n"
    )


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
    "build_gemini_benchmark_subtitle_ocr_chunk_prompt",
    "build_gemini_benchmark_subtitle_ocr_compact_retry_prompt",
]
