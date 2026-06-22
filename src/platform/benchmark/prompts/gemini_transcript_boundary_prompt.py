from __future__ import annotations

from typing import Any

GEMINI_TRANSCRIPT_BOUNDARY_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "selected_boundary_sec": {"type": "number"},
        "reason": {"type": "string"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
    },
    "required": ["selected_boundary_sec", "reason", "confidence"],
}


def build_gemini_transcript_boundary_prompt(
    *,
    target_sec: float,
    candidates: list[dict[str, Any]],
    previous_tail: dict[str, Any] | None = None,
    nearby_display_texts: list[str] | None = None,
) -> str:
    return (
        "당신은 BUKAE 전사 청크 경계 선택기입니다.\n"
        "목표는 다음 전사 청크가 이전 문장의 꼬리를 반복하지 않도록, "
        "목표 시간 근처에서 문장이 끝나는 경계를 고르는 것입니다.\n\n"
        "규칙:\n"
        "- JSON으로만 답하세요.\n"
        "- 후보 중 하나의 time_sec를 selected_boundary_sec로 고르세요.\n"
        "- safe_cut_sec는 시스템이 실제 청크 절단에 사용할 안전 버퍼 포함 시각입니다. 직접 고르지 마세요.\n"
        "- 판단 기준은 '이 문장 끝 어미까지 현재 청크에 완전히 포함해야 하는가'입니다.\n"
        "- Faster Whisper는 타이밍 후보 생성용입니다. Faster Whisper 문구를 문장 텍스트 source로 사용하지 마세요.\n"
        "- previous_tail은 이전 청크 LLM 나레이션 결과이며, 다음 청크에서 반복 배제할 문장입니다.\n"
        "- 화면 자막은 흐름 보조 근거일 뿐, 나레이션 문장을 새로 만들지 마세요.\n\n"
        f"target_sec: {float(target_sec):.3f}\n"
        f"candidates: {candidates}\n"
        f"previous_tail: {previous_tail or {}}\n"
        f"nearby_display_texts: {nearby_display_texts or []}\n"
    )
