from __future__ import annotations

from collections.abc import Callable
from typing import Any, Mapping

from src.platform.planning.planning_state_payload_support import (
    _build_copy_guardrails,
    _first_non_empty,
    _non_empty_list,
)


def _public_brief_text(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if "사용자 답변:" in text:
        answer = text.split("사용자 답변:", 1)[1]
        for marker in (" / 질문 의도:", " / 대상 슬롯:", " / 질문 맥락:"):
            answer = answer.split(marker, 1)[0]
        text = answer.strip()
    for marker in ("질문 맥락:", "질문 의도:", "대상 슬롯:"):
        text = text.replace(marker, "").strip()
    return " ".join(text.split())


def _build_updated_brief_draft(state: Mapping[str, Any], *, risk_memo: list[str]) -> dict[str, Any]:
    creative_brief = dict(state.get("creative_brief", {}) or {})
    creative_brief_review = dict(state.get("creative_brief_review", {}) or {})
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    target_audience = _first_non_empty(
        creative_brief_review.get("audience_frame"),
        creative_brief.get("target_audience"),
        "핵심 타겟 시청자",
    )
    core_message = _first_non_empty(
        creative_brief_review.get("core_promise"),
        creative_brief.get("core_message"),
        "핵심 메시지 정리 필요",
    )
    hook_direction = _first_non_empty(
        creative_brief_review.get("hook_line"),
        creative_brief_review.get("final_angle"),
        creative_brief.get("hook_point"),
        creative_brief.get("hook_model"),
        benchmark_dna.get("hook_model"),
        "문제 제기형",
    )
    story_direction = _first_non_empty(
        creative_brief.get("story_direction"),
        creative_brief.get("editing_direction"),
        benchmark_dna.get("edit_rhythm"),
        "문제 제기 -> 해결 -> CTA",
    )
    target_reaction = _first_non_empty(
        creative_brief.get("target_reaction"),
        creative_brief_review.get("tone_direction"),
        "공감과 신뢰 형성",
    )
    tone_direction = _first_non_empty(
        creative_brief_review.get("tone_direction"),
        creative_brief.get("target_reaction"),
        creative_brief.get("style_preference"),
        "생활 밀착형",
    )
    cta_direction = _first_non_empty(
        creative_brief.get("cta_goal"),
        creative_brief.get("cta_intent"),
        "상세페이지 클릭 유도",
    )
    must_keep = _non_empty_list(
        [creative_brief_review.get("shot_focus"), benchmark_dna.get("edit_rhythm"), benchmark_dna.get("subtitle_style")],
        "벤치마크 구조 리듬 유지",
    )
    return {
        "objective": str(state.get("video_type") or "미분류"),
        "target_audience": _public_brief_text(target_audience),
        "core_message": _public_brief_text(core_message),
        "hook_direction": _public_brief_text(hook_direction),
        "story_direction": _public_brief_text(story_direction),
        "target_reaction": _public_brief_text(target_reaction),
        "tone_direction": _public_brief_text(tone_direction),
        "cta_direction": _public_brief_text(cta_direction),
        "editing_direction": _first_non_empty(
            creative_brief.get("story_direction"),
            benchmark_dna.get("edit_rhythm"),
            creative_brief_review.get("shot_focus"),
            "초반 템포는 빠르게, 자막은 짧고 강하게",
        ),
        "must_keep": must_keep,
        "must_avoid": _build_copy_guardrails(state),
        "risk_memo": risk_memo,
    }


def _build_updated_adaptation_rules(state: Mapping[str, Any]) -> dict[str, Any]:
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    creative_brief_review = dict(state.get("creative_brief_review", {}) or {})
    keep_rules = _non_empty_list(
        [
            benchmark_dna.get("edit_rhythm"),
            benchmark_dna.get("hook_model"),
            benchmark_dna.get("subtitle_style"),
            creative_brief_review.get("must_keep_signals"),
        ],
        "문제-해결 구조 유지",
    )
    change_rules = _non_empty_list(
        [
            creative_brief_review.get("tone_direction"),
            creative_brief_review.get("differentiation_note"),
            "자막 문장은 제품 기준으로 새로 작성",
        ],
        "벤치마크 문구 직접 재사용 금지",
    )
    return {
        "keep_rules": keep_rules,
        "change_rules": change_rules,
        "copy_guardrails": _build_copy_guardrails(state),
    }


def _build_updated_risk_report(
    state: Mapping[str, Any],
    *,
    risk_item_factory: Callable[..., Any],
) -> dict[str, Any]:
    claim_safety_report = dict(state.get("claim_safety_report", {}) or {})
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    person_identity_hint = dict(state.get("person_identity_hint", {}) or {})
    risk_items: list[Any] = []
    risky_claims = [str(item).strip() for item in claim_safety_report.get("risky_claims", []) or [] if str(item).strip()]
    for claim in risky_claims:
        risk_items.append(
            risk_item_factory(
                type="claim_risk",
                severity=str(claim_safety_report.get("risk_level") or "medium"),
                description=f"'{claim}' 표현은 검증 가능한 근거 없이 사실 claim처럼 쓰면 안 됩니다.",
            )
        )
    if benchmark_dna.get("public_figure_context"):
        risk_items.append(
            risk_item_factory(
                type="reference_risk",
                severity="high",
                description="정치인·공인 맥락이 있는 레퍼런스라 카피/오인 리스크가 높습니다.",
            )
        )
    if person_identity_hint.get("status") in {"medium", "high"}:
        risk_items.append(
            risk_item_factory(
                type="identity_risk",
                severity=str(person_identity_hint.get("status")),
                description="특정 인물 오인 가능성이 있어 인물 묘사와 카피를 더 보수적으로 써야 합니다.",
            )
        )
    if not risk_items:
        risk_items.append(
            risk_item_factory(
                type="copy_risk",
                severity="low",
                description="벤치마크 리듬은 참고 가능하지만 자막/장면 문구는 새로 작성해야 합니다.",
            )
        )
    return {
        "copy_risk_level": str(benchmark_dna.get("reference_risk_level") or "low"),
        "claim_risk_level": str(claim_safety_report.get("risk_level") or "low"),
        "risk_items": risk_items,
        "safe_borrowing_rules": _build_copy_guardrails(state),
    }
