from __future__ import annotations

from typing import Any, Mapping


_DIMENSION_LABELS = {
    "structure": "전개 구조",
    "hook_idea": "훅 아이디어",
    "edit_pace": "편집 템포",
    "subtitle_style": "자막 스타일",
    "tone": "톤/말투",
    "cta": "CTA 설계",
    "proof": "증거 배치",
    "narration": "나레이션 방식",
}

_DIMENSION_PRIORITIES = {
    "hook_idea": 1,
    "structure": 2,
    "proof": 3,
    "cta": 4,
    "edit_pace": 5,
    "subtitle_style": 6,
    "tone": 7,
    "narration": 8,
}


def _build_reference_selection_profile(state: Mapping[str, Any]) -> dict[str, Any]:
    reference_selection = dict(state.get("reference_selection", {}) or {})
    explicit_dimensions = _normalize_dimension_list(reference_selection.get("selected_dimensions"))
    explicit_preferred = _normalize_dimension_list(reference_selection.get("preferred_dimensions"))
    explicit_avoided = _normalize_dimension_list(reference_selection.get("avoided_dimensions"))
    selection_notes = _blank_to_none(reference_selection.get("selection_notes"))
    selected_dimensions = explicit_dimensions or _build_selected_dimensions(state)
    preferred_dimensions = explicit_preferred or list(selected_dimensions)
    preferred_dimensions = [item for item in preferred_dimensions if item not in explicit_avoided]
    avoided_dimensions = [item for item in explicit_avoided if item not in preferred_dimensions]

    dimension_priorities = {
        dimension: _safe_int(priority, default=_DIMENSION_PRIORITIES.get(dimension, index + 1)) or (index + 1)
        for index, (dimension, priority) in enumerate(
            dict(reference_selection.get("dimension_priorities", {}) or {}).items()
        )
        if str(dimension).strip()
    }
    if not dimension_priorities:
        dimension_priorities = {
            dimension: _DIMENSION_PRIORITIES.get(dimension, index + 1)
            for index, dimension in enumerate(selected_dimensions, start=1)
        }

    explicit_strengths = {
        str(dimension).strip(): _normalize_strength_label(value)
        for dimension, value in dict(reference_selection.get("dimension_strengths", {}) or {}).items()
        if str(dimension).strip()
    }
    default_strength = "high" if "강하게" in (selection_notes or "") else "medium"
    dimension_strengths = {
        dimension: explicit_strengths.get(
            dimension,
            "high" if index < 2 and default_strength == "high" else default_strength,
        )
        for index, dimension in enumerate(selected_dimensions)
    }

    rationale_cards = list(reference_selection.get("selection_rationale_cards") or [])
    if not rationale_cards:
        rationale_cards = [
            {
                "dimension_id": dimension,
                "intent": "prefer" if dimension in preferred_dimensions else "avoid" if dimension in avoided_dimensions else "observe",
                "priority": dimension_priorities.get(dimension, index + 1),
                "strength": dimension_strengths.get(dimension, "medium"),
                "reason": selection_notes or f"{_DIMENSION_LABELS.get(dimension, dimension)} 차원을 현재 기획에 맞게 조정합니다.",
            }
            for index, dimension in enumerate(selected_dimensions, start=1)
        ]

    return {
        "selected_dimensions": selected_dimensions,
        "selection_notes": selection_notes or _build_reference_selection_note(state),
        "preferred_dimensions": preferred_dimensions,
        "avoided_dimensions": avoided_dimensions,
        "dimension_priorities": dimension_priorities,
        "dimension_strengths": dimension_strengths,
        "selection_rationale_cards": rationale_cards,
    }


def _build_selected_dimensions(state: Mapping[str, Any]) -> list[str]:
    reference_selection = dict(state.get("reference_selection", {}) or {})
    explicit_dimensions = _normalize_dimension_list(reference_selection.get("selected_dimensions"))
    if explicit_dimensions:
        return explicit_dimensions

    selected = ["structure"]
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    if benchmark_dna.get("subtitle_style"):
        selected.append("subtitle_style")
    if benchmark_dna.get("hook_model"):
        selected.append("hook_idea")
    if benchmark_dna.get("edit_rhythm"):
        selected.append("edit_pace")
    if benchmark_dna.get("proof_style"):
        selected.append("proof")
    if benchmark_dna.get("cta_style"):
        selected.append("cta")
    if state.get("candidate_angles"):
        selected.append("tone")
    return _normalize_dimension_list(selected)


def _build_reference_selection_note(state: Mapping[str, Any]) -> str:
    reference_selection = dict(state.get("reference_selection", {}) or {})
    explicit_note = _blank_to_none(reference_selection.get("selection_notes"))
    if explicit_note:
        return explicit_note
    creative_brief = dict(state.get("creative_brief", {}) or {})
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    style = _blank_to_none(creative_brief.get("style_preference")) or "말투와 표현은 현재 제품에 맞춰 조정"
    keep = _blank_to_none(benchmark_dna.get("edit_rhythm")) or "벤치마크 리듬"
    return f"{keep}와 구조는 참고하되 {style}"


def _build_copy_guardrails(state: Mapping[str, Any]) -> list[str]:
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    rules = [
        "장면 구성 1:1 복제 금지",
        "레퍼런스 자막 문구 직접 재사용 금지",
    ]
    if benchmark_dna.get("public_figure_context"):
        rules.append("공인/정치 맥락은 분위기만 참고하고 인물·문구는 직접 차용하지 않기")
    return rules


def _build_persuasion_structure(benchmark_dna: Mapping[str, Any]) -> list[str]:
    structure = benchmark_dna.get("story_arc")
    if isinstance(structure, list):
        return [str(item).strip() for item in structure if str(item).strip()]
    if isinstance(structure, str) and structure.strip():
        return [segment.strip() for segment in structure.split(">") if segment.strip()]
    return ["hook", "problem", "proof", "cta"]


def _normalize_dimension_list(values: Any) -> list[str]:
    aliases = {
        "hook": "hook_idea",
        "hook_model": "hook_idea",
        "hookidea": "hook_idea",
        "hook_idea": "hook_idea",
        "structure": "structure",
        "story": "structure",
        "story_arc": "structure",
        "edit": "edit_pace",
        "edit_pace": "edit_pace",
        "pace": "edit_pace",
        "subtitle": "subtitle_style",
        "subtitle_style": "subtitle_style",
        "tone": "tone",
        "cta": "cta",
        "cta_style": "cta",
        "proof": "proof",
        "proof_style": "proof",
        "narration": "narration",
        "narration_mode": "narration",
    }
    ordered: list[str] = []
    seen: set[str] = set()
    raw_values = values if isinstance(values, list) else [values]
    for value in raw_values:
        normalized = str(value).strip().lower()
        if not normalized:
            continue
        normalized = normalized.replace("-", "_").replace(" ", "_")
        canonical = aliases.get(normalized, normalized)
        if canonical in seen:
            continue
        seen.add(canonical)
        ordered.append(canonical)
    return ordered


def _normalize_string_values(values: Any, *, fallback: list[str] | None = None) -> list[str]:
    normalized = _non_empty_list(values)
    if normalized:
        return normalized
    return list(fallback or [])


def _normalize_strength_label(value: Any) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in {"very_high", "critical", "highest"}:
        return "high"
    if normalized in {"low", "medium", "high"}:
        return normalized
    if normalized in {"soft", "light"}:
        return "low"
    if normalized in {"strong", "hard"}:
        return "high"
    return "medium"


def _first_non_empty(*values: Any) -> str:
    for value in values:
        if isinstance(value, str):
            normalized = value.strip()
            if normalized:
                return normalized
    return ""


def _first_list_item(values: Any) -> str:
    if isinstance(values, list):
        for value in values:
            normalized = str(value).strip()
            if normalized:
                return normalized
    return ""


def _blank_to_none(value: Any) -> str | None:
    normalized = str(value).strip() if value is not None else ""
    return normalized or None


def _truncate(text: str, limit: int) -> str:
    normalized = " ".join(text.split())
    if len(normalized) <= limit:
        return normalized
    return normalized[: limit - 1].rstrip() + "…"


def _safe_int(value: Any, default: int | None = None) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _non_empty_list(*values: Any) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for value in values:
        items = value if isinstance(value, list) else [value]
        for item in items:
            normalized = str(item).strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            ordered.append(normalized)
    return ordered


def _dedupe(values: list[str]) -> list[str]:
    return _non_empty_list(values)
