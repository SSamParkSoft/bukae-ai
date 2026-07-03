from __future__ import annotations

import json
import re
from typing import Any

from src.agent.llm_client import llm_client
from src.agent.sanitized_context import sanitize_for_llm, sanitize_text
from src.platform.generation.generation_duration import DEFAULT_GENERATION_MAX_DURATION_SEC
from src.platform.generation.generation_filming_guide import build_filming_guide
from src.platform.benchmark.visual_motion_analysis import compact_visual_motion_beats
from src.utils.settings import settings

_PROMPT_NAME = "generation_filming_guide_prompt"
_REPAIR_PROMPT_NAME = "generation_filming_guide_duration_repair_prompt"

_URL_PATTERN = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_CODELIKE_TOKEN_PATTERN = re.compile(r"\b[A-Za-z]*\d[A-Za-z0-9._/+:-]*\b")
_UPPER_ABBREVIATION_PATTERN = re.compile(r"\b[A-Z][A-Z0-9+-]*(?:-[A-Z0-9]+)*\b")
_MIXED_CASE_BRAND_PATTERN = re.compile(
    r"\b(?:iPhone|iPad|iOS|YouTube|Instagram|TikTok|Google|Gemini|Supabase|Temporal|Docker|PostgreSQL|API|JSON)\b"
)
_CAMERA_LOAN_TOKEN_PATTERN = re.compile(r"\b[A-Z]-[a-z]+\b")

_USER_FACING_TOP_LEVEL_STRING_PATHS = (
    ("hook_strategy",),
    ("viral_point",),
    ("benchmark_rationale",),
    ("camera_guide", "primary_angle"),
    ("camera_guide", "movement"),
    ("camera_guide", "face_instruction"),
    ("layout_guide", "subtitle_zone"),
    ("layout_guide", "text_density"),
    ("differentiation", "inspired_from_reference"),
    ("differentiation", "unique_to_creator"),
    ("differentiation", "target_audience"),
    ("differentiation", "core_message"),
    ("differentiation", "cta"),
    ("delivery_strategy", "visual_motif"),
    ("delivery_strategy", "transition_motif"),
)
_USER_FACING_TOP_LEVEL_LIST_PATHS = (
    ("delivery_strategy", "retention_devices"),
    ("delivery_strategy", "performance_notes"),
    ("delivery_strategy", "subtitle_keywords"),
    ("delivery_strategy", "proof_bridge_lines"),
    ("delivery_strategy", "cta_close_variants"),
    ("delivery_strategy", "tone_anchors"),
    ("delivery_strategy", "execution_guardrails"),
)
_USER_FACING_SCENE_STRING_FIELDS = (
    "role_purpose",
    "shot_type",
    "camera_action",
    "subject",
    "narration",
    "subtitle_text",
    "proof_insertion",
    "emotion_target",
    "retention_trigger",
    "proof_requirement",
    "scene_emphasis",
    "planning_rationale",
    "reference_mapping",
    "director_note",
)
_USER_FACING_SCENE_LIST_FIELDS = (
    "must_show",
    "must_say",
    "forbidden_moves",
)


class GenerationGuideLLMError(RuntimeError):
    pass


async def build_llm_filming_guide(
    *,
    context: dict[str, Any],
    validation_context: dict[str, Any],
    strategy_context: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
) -> dict[str, Any]:
    prompt_data = llm_client.load_prompt(_PROMPT_NAME)
    seed_guide = build_filming_guide(
        context=context,
        validation_context=validation_context,
        strategy_context=strategy_context,
        benchmark_breakdown=benchmark_breakdown,
    )
    generation_context = _build_generation_context_dump_v2(
        context=context,
        validation_context=validation_context,
        strategy_context=strategy_context,
        benchmark_breakdown=benchmark_breakdown,
        seed_guide=seed_guide,
    )
    prompt = str(prompt_data.get("prompt_template", "")).format(
        generation_context_dump=_json_dump(generation_context)
    )
    response = await llm_client.generate_json_structured_async(
        system_instruction=str(prompt_data.get("system_instruction", "")),
        prompt=prompt,
        schema=_response_schema(),
        route="quality",
        model_name=settings.generation_guide_model_name,
        temperature=0.28,
        prompt_name=_PROMPT_NAME,
    )
    max_duration_sec = int(
        seed_guide.get("meta", {}).get("target_duration_sec") or DEFAULT_GENERATION_MAX_DURATION_SEC
    )
    min_duration_sec = _duration_min_from_seed(seed_guide=seed_guide, max_duration_sec=max_duration_sec)
    try:
        return _normalize_llm_guide(
            response=response,
            seed_guide=seed_guide,
            max_duration_sec=max_duration_sec,
            min_duration_sec=min_duration_sec,
        )
    except GenerationGuideLLMError as exc:
        repaired_response = await _repair_llm_guide_response(
            invalid_response=response,
            validation_error=str(exc),
            generation_context=generation_context,
            max_duration_sec=max_duration_sec,
            min_duration_sec=min_duration_sec,
        )
        return _normalize_llm_guide(
            response=repaired_response,
            seed_guide=seed_guide,
            max_duration_sec=max_duration_sec,
            min_duration_sec=min_duration_sec,
        )


async def _repair_llm_guide_response(
    *,
    invalid_response: dict[str, Any],
    validation_error: str,
    generation_context: dict[str, Any],
    max_duration_sec: int,
    min_duration_sec: int | None,
) -> dict[str, Any]:
    prompt_data = llm_client.load_prompt(_REPAIR_PROMPT_NAME)
    repair_context = {
        "validation_error": validation_error,
        "max_duration_sec": max_duration_sec,
        "min_duration_sec": min_duration_sec,
        "duration_contract": _build_duration_contract(
            max_duration_sec=max_duration_sec,
            min_duration_sec=min_duration_sec,
        ),
        "required_scene_fields": _required_scene_fields(),
        "invalid_response": sanitize_for_llm(invalid_response, max_length=2400),
        "original_generation_context": generation_context,
    }
    prompt = str(prompt_data.get("prompt_template", "")).format(
        repair_context_dump=_json_dump(repair_context)
    )
    return await llm_client.generate_json_structured_async(
        system_instruction=str(prompt_data.get("system_instruction", "")),
        prompt=prompt,
        schema=_response_schema(),
        route="quality",
        model_name=settings.generation_guide_model_name,
        temperature=0.18,
        prompt_name=_REPAIR_PROMPT_NAME,
    )


def _build_generation_context_dump(
    *,
    context: dict[str, Any],
    validation_context: dict[str, Any],
    strategy_context: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
    seed_guide: dict[str, Any],
) -> dict[str, Any]:
    analysis_raw_payload = dict(context.get("analysisRawPayload") or {})
    project_brief = dict(context.get("projectBrief") or {})
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    product_facts = dict(strategy_context.get("product_facts") or {})
    return sanitize_for_llm(
        {
            "target_duration_sec": seed_guide.get("meta", {}).get("target_duration_sec"),
            "frontend_contract_note": (
                "seed guide와 같은 DTO 필드를 반환하되, generic seed 문장은 복제하지 않습니다. "
                "모든 사용자 노출 문자열은 한국어로 작성합니다."
            ),
            "language_contract": (
                "JSON key와 내부 enum/code를 제외한 모든 사용자 노출 문자열은 한국어로 작성합니다. "
                "브랜드명, URL, 모델명, 제품 코드, AI/TTS/CTA/BGM/SNS 같은 짧은 약어만 원문 유지할 수 있습니다."
            ),
            "visible_field_contract": {
                "subject": "화면/피사체 칸에 노출됩니다. 촬영자가 바로 찍을 수 있는 한국어 장면 설명으로 작성합니다.",
                "shot_type": "화면/피사체 칸에 함께 노출됩니다. 촬영자가 바로 이해할 수 있게 풀어서 작성합니다. 예: 가슴 위까지 보이게 촬영, 허리 위까지 보이게 촬영.",
                "camera_action": "카메라 움직임을 한국어로 작성합니다.",
                "planning_rationale": "기획 및 산출 근거입니다. 레퍼런스 근거, 사용자 입력, scene 목적을 한국어 3문장 이상으로 설명합니다.",
                "reference_mapping": "레퍼런스 전이 규칙입니다. 무엇을 무엇으로 바꿨는지 한국어로 설명합니다.",
                "director_note": "AI 디렉팅으로 노출됩니다. 현장에서 배우/피사체에게 줄 표정, 시선, 손동작, 몸 방향, 리액션 타이밍, 감정 톤, 미세 행동 중심의 한국어 지시문으로 작성합니다.",
                "narration": "입으로 말할 수 있는 자연스러운 한국어 문장입니다.",
                "subtitle_text": "화면에 올릴 짧은 한국어 자막입니다. narration과 같은 문장을 반복하지 않습니다.",
            },
            "user_input_coverage_requirements": _build_user_input_coverage_requirements(
                project_brief=project_brief,
                product_fact_sheet=dict(context.get("productFactSheet") or {}),
                filled_slots=filled_slots,
                product_facts=product_facts,
            ),
            "reference_transfer_requirements": _build_reference_transfer_requirements(
                analysis_raw_payload=analysis_raw_payload,
                benchmark_breakdown=benchmark_breakdown,
                benchmark_profile=dict(context.get("benchmarkProfile") or {}),
            ),
            "validation_context": validation_context,
            "benchmark_profile": context.get("benchmarkProfile") or {},
            "benchmark_dna": context.get("benchmarkDna") or {},
            "benchmark_breakdown": benchmark_breakdown,
            "analysis_evidence_summary": analysis_raw_payload.get("analysis_evidence_summary") or {},
            "frontend_analysis": {
                "thumbnail": analysis_raw_payload.get("thumbnail") or {},
                "hook": analysis_raw_payload.get("hook") or {},
                "structure": analysis_raw_payload.get("structure") or {},
            },
            "project_brief": project_brief,
            "canonical_slot_state": context.get("canonicalSlotState") or {},
            "product_fact_sheet": context.get("productFactSheet") or {},
            "filled_slots": filled_slots,
            "creative_brief": strategy_context.get("creative_brief") or {},
            "product_facts": product_facts,
            "reference_dimension_cards": strategy_context.get("reference_dimension_cards") or [],
            "selection_policy": strategy_context.get("selection_policy") or {},
            "planning_blueprint": {
                "storyboard_rewrite_plan": project_brief.get("storyboard_rewrite_plan") or [],
                "filming_guide_blueprint": project_brief.get("filming_guide_blueprint") or {},
                "script_blueprint": project_brief.get("script_blueprint") or {},
            },
            "seed_guide_shape": {
                "top_level_keys": list(seed_guide.keys()),
                "scene_field_keys": list((seed_guide.get("scenes") or [{}])[0].keys()),
            },
        },
        max_length=1800,
    )


def _build_generation_context_dump_v2(
    *,
    context: dict[str, Any],
    validation_context: dict[str, Any],
    strategy_context: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
    seed_guide: dict[str, Any],
) -> dict[str, Any]:
    analysis_raw_payload = dict(context.get("analysisRawPayload") or {})
    project_brief = dict(context.get("projectBrief") or {})
    product_fact_sheet = dict(context.get("productFactSheet") or {})
    canonical_slot_state = dict(context.get("canonicalSlotState") or {})
    filled_slots = _merge_filled_slots(
        dict(canonical_slot_state.get("filled_slots") or {}),
        dict(strategy_context.get("filled_slots") or {}),
    )
    product_facts = dict(strategy_context.get("product_facts") or {})
    reference_transfer = dict(strategy_context.get("reference_transfer") or {})
    reference_template = dict(strategy_context.get("reference_template") or {})
    planning_blueprint = _build_compact_planning_blueprint(project_brief)
    return sanitize_for_llm(
        {
            "prompt_budget_version": "2026.05.generation-context-v2",
            "target_duration_sec": seed_guide.get("meta", {}).get("target_duration_sec"),
            "frontend_contract_note": (
                "seed guide와 같은 DTO 필드를 반환하되, generic seed 문장은 복제하지 않습니다. "
                "모든 사용자 노출 문자열은 한국어로 작성합니다."
            ),
            "language_contract": (
                "JSON key와 내부 enum/code를 제외한 모든 사용자 노출 문자열은 한국어로 작성합니다. "
                "브랜드명, URL, 모델명, 제품 코드, AI/TTS/CTA/BGM/SNS 같은 짧은 약어만 원문 유지할 수 있습니다."
            ),
            "visible_field_contract": {
                "subject": "화면/피사체 칸에 노출됩니다. 촬영자가 바로 찍을 수 있는 한국어 장면 설명으로 작성합니다.",
                "shot_type": "화면/피사체 칸에 함께 노출됩니다. 촬영자가 바로 이해할 수 있게 풀어서 작성합니다. 예: 가슴 위까지 보이게 촬영, 허리 위까지 보이게 촬영.",
                "camera_action": "카메라 움직임을 한국어로 작성합니다.",
                "planning_rationale": "기획 및 산출 근거입니다. 레퍼런스 근거, 사용자 입력, scene 목적을 한국어 3문장 이상으로 설명합니다.",
                "reference_mapping": "레퍼런스 전이 규칙입니다. 무엇을 무엇으로 바꿨는지 한국어로 설명합니다.",
                "director_note": "AI 디렉팅으로 노출됩니다. 현장에서 배우/피사체에게 줄 표정, 시선, 손동작, 몸 방향, 리액션 타이밍, 감정 톤, 미세 행동 중심의 한국어 지시문으로 작성합니다.",
                "narration": "입으로 말할 수 있는 자연스러운 한국어 문장입니다.",
                "subtitle_text": "화면에 올릴 짧은 한국어 자막입니다. narration과 같은 문장을 반복하지 않습니다.",
            },
            "user_answer_pack": _build_user_answer_pack(
                project_brief=project_brief,
                product_fact_sheet=product_fact_sheet,
                filled_slots=filled_slots,
                product_facts=product_facts,
                canonical_slot_state=canonical_slot_state,
            ),
            "reference_video_pack": _build_reference_video_pack(
                analysis_raw_payload=analysis_raw_payload,
                benchmark_breakdown=benchmark_breakdown,
                benchmark_profile=dict(context.get("benchmarkProfile") or {}),
                benchmark_dna=dict(context.get("benchmarkDna") or {}),
            ),
            "generation_contract": {
                "validation_context": _compact_validation_context(validation_context),
                "scene_count_hint": len(list((seed_guide.get("scenes") or []))),
                "reference_transfer_contract": _build_reference_transfer_contract(reference_transfer, filled_slots),
                "reference_template_contract": _build_reference_template_contract(reference_template),
                "duration_contract": _build_duration_contract(
                    max_duration_sec=int(
                        seed_guide.get("meta", {}).get("target_duration_sec")
                        or DEFAULT_GENERATION_MAX_DURATION_SEC
                    ),
                    min_duration_sec=_duration_min_from_seed(
                        seed_guide=seed_guide,
                        max_duration_sec=int(
                            seed_guide.get("meta", {}).get("target_duration_sec")
                            or DEFAULT_GENERATION_MAX_DURATION_SEC
                        ),
                    ),
                ),
                "seed_guide_shape": {
                    "top_level_keys": list(seed_guide.keys()),
                    "scene_field_keys": list((seed_guide.get("scenes") or [{}])[0].keys()),
                },
            },
            "planning_pack": {
                "project_brief_summary": _build_project_brief_summary(project_brief),
                "planning_blueprint": planning_blueprint,
                "reference_dimension_cards": _compact_reference_dimension_cards(
                    strategy_context.get("reference_dimension_cards")
                ),
                "selection_policy": _shrink_value(
                    strategy_context.get("selection_policy"),
                    max_string=220,
                    max_items=6,
                ),
                "winning_angle": _shrink_value(strategy_context.get("winning_angle"), max_string=220, max_items=6),
            },
            "safety_pack": {
                "claim_safety_report": _shrink_value(
                    strategy_context.get("claim_safety_report"),
                    max_string=260,
                    max_items=6,
                ),
                "risk_report": _shrink_value(context.get("riskReport"), max_string=220, max_items=6),
            },
        },
        max_length=1400,
    )


def _build_duration_contract(*, max_duration_sec: int, min_duration_sec: int | None = None) -> dict[str, Any]:
    valid_examples = _duration_examples_for_max_duration(
        max_duration_sec=max_duration_sec,
        min_duration_sec=min_duration_sec,
    )
    total_duration_rule = (
        "sum(scenes[].duration_sec) must be <= max_duration_sec and must cover all required content"
        if min_duration_sec is None
        else (
            "sum(scenes[].duration_sec) must be between min_duration_sec and max_duration_sec "
            "while covering all required content"
        )
    )
    return {
        "min_duration_sec": min_duration_sec,
        "max_duration_sec": max_duration_sec,
        "preferred_duration_range_sec": {"min": min_duration_sec, "max": max_duration_sec},
        "total_duration_rule": total_duration_rule,
        "duration_semantics": "duration_sec is final timeline scene duration, not a single cut duration",
        "storyboard_count_is_not_required_scene_count": True,
        "scene_count_rule": (
            "choose 3 to 8 scenes from content density; do not hard-code scene count from max duration"
        ),
        "recommended_scene_count_by_density": {
            "simple": {"min": 3, "max": 5},
            "standard": {"min": 4, "max": 7},
            "dense": {"min": 6, "max": 8},
        },
        "scene_duration_bands": {
            "hook_or_opening": {"min": 2.0, "max": 4.0},
            "context_or_problem": {"min": 3.0, "max": 6.0},
            "demo_or_proof": {"min": 4.0, "max": 8.0},
            "cta_or_closing": {"min": 2.0, "max": 4.0},
        },
        "valid_examples": valid_examples,
        "self_check_before_return": [
            "count scenes",
            "sum duration_sec",
            "confirm sum is within the preferred duration range when min_duration_sec is present",
            "confirm sum <= max_duration_sec",
            "confirm all required content is covered",
            "remove filler scenes",
            "split overlong scenes only when the split adds meaning",
        ],
    }


def _duration_examples_for_max_duration(
    *,
    max_duration_sec: int,
    min_duration_sec: int | None = None,
) -> list[list[float]]:
    if max_duration_sec >= 60:
        examples = [
            [3.0, 4.0, 5.5, 4.5],
            [3.0, 5.0, 7.0, 7.0, 5.0],
            [3.0, 5.0, 7.0, 8.0, 8.0, 6.0],
            [3.0, 5.0, 7.0, 8.0, 8.0, 8.0, 6.0],
            [3.0, 6.0, 8.0, 9.0, 10.0, 9.0, 8.0, 6.0],
        ]
    else:
        examples = [
            [3.0, 4.0, 5.5, 3.5],
            [3.0, 4.0, 5.0, 5.0, 4.0],
            [3.0, 4.0, 4.5, 5.0, 5.0, 4.0],
            [3.0, 4.0, 4.5, 4.5, 5.0, 5.0, 4.0],
        ]
    if min_duration_sec is None:
        return examples
    return [example for example in examples if sum(example) >= float(min_duration_sec)] or examples[-2:]


def _merge_filled_slots(*slot_maps: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for slot_map in slot_maps:
        for key, value in slot_map.items():
            if value not in (None, "", [], {}):
                merged[str(key)] = value
    return merged


def _build_user_answer_pack(
    *,
    project_brief: dict[str, Any],
    product_fact_sheet: dict[str, Any],
    filled_slots: dict[str, Any],
    product_facts: dict[str, Any],
    canonical_slot_state: dict[str, Any],
) -> dict[str, Any]:
    requested_values = dict(canonical_slot_state.get("requested_values") or {})
    coverage = _build_user_input_coverage_requirements(
        project_brief=project_brief,
        product_fact_sheet=product_fact_sheet,
        filled_slots=filled_slots,
        product_facts=product_facts,
    )
    return {
        "instruction": (
            "Reflect these values across scenes. Important user inputs must appear in subject, narration, "
            "subtitle_text, must_show, planning_rationale, reference_mapping, or director_note."
        ),
        "coverage_requirements": coverage,
        "filled_slots": _shrink_value(filled_slots, max_string=260, max_items=16),
        "requested_values": _shrink_value(requested_values, max_string=260, max_items=10),
        "priority_slots": _string_list(canonical_slot_state.get("priority_slots"))[:12],
        "revision_target_slots": _string_list(canonical_slot_state.get("revision_target_slots"))[:12],
        "promotion_subject_type": _first_non_empty(
            product_facts.get("promotion_subject_type"),
            filled_slots.get("promotion_subject_type"),
        ),
        "promotion_subject_reason": _first_non_empty(
            product_facts.get("promotion_subject_reason"),
            filled_slots.get("promotion_subject_reason"),
        ),
        "product_facts": _pick_dict(
            product_facts,
            [
                "promotion_subject_type",
                "promotion_subject_reason",
                "product_name",
                "summary",
                "primary_benefits",
                "proof_points",
                "price_points",
                "reference_url",
                "cta_goal",
            ],
            max_string=260,
            max_items=8,
        ),
    }


def _build_reference_video_pack(
    *,
    analysis_raw_payload: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
) -> dict[str, Any]:
    frontend_structure = dict((analysis_raw_payload.get("structure") or {}))
    frontend_hook = dict((analysis_raw_payload.get("hook") or {}))
    frontend_thumbnail = dict((analysis_raw_payload.get("thumbnail") or {}))
    scenes = list(benchmark_breakdown.get("scenes") or [])
    evidence = benchmark_breakdown.get("scene_evidence") or []
    return {
        "instruction": (
            "Use these observed reference mechanics as transfer sources. Do not copy wording; convert the "
            "mechanic into the user's subject, proof, and CTA."
        ),
        "overview": _shrink_value(benchmark_breakdown.get("overview"), max_string=420, max_items=8),
        "profile_summary": _pick_dict(
            benchmark_profile,
            [
                "hook_summary",
                "structure_summary",
                "edit_pace",
                "narration_mode",
                "cta_summary",
                "target_audience",
                "content_category",
            ],
            max_string=260,
            max_items=8,
        ),
        "thumbnail_mechanics": _compact_list(
            frontend_thumbnail.get("mainText"),
            frontend_thumbnail.get("layout"),
            frontend_thumbnail.get("emotionTrigger"),
            frontend_thumbnail.get("coreAnalysis"),
        ),
        "hook_mechanics": _compact_list(
            frontend_hook.get("openingType"),
            frontend_hook.get("emotionTrigger"),
            frontend_hook.get("coreAnalysis"),
            frontend_hook.get("evidence"),
        ),
        "structure_mechanics": _compact_list(
            benchmark_profile.get("structure_summary"),
            frontend_structure.get("oneLineSummary"),
            frontend_structure.get("editingPoints"),
            frontend_structure.get("viralPoints"),
            frontend_structure.get("ctaStrategy"),
        ),
        "story_beats": [
            _compact_reference_scene(scene)
            for scene in _select_representative_items(scenes, max_items=8)
        ],
        "visual_motion_beats": compact_visual_motion_beats(analysis_raw_payload.get("visual_motion_analysis")),
        "evidence_beats": [
            _compact_reference_evidence(item)
            for item in _select_representative_items(_as_list(evidence), max_items=6)
        ],
        "benchmark_dna": _shrink_value(benchmark_dna, max_string=180, max_items=8),
    }


def _build_reference_transfer_contract(
    reference_transfer: dict[str, Any],
    filled_slots: dict[str, Any],
) -> dict[str, Any]:
    mode = _first_non_empty(reference_transfer.get("reference_usage_mode"), "inspiration_only")
    timeline = list(reference_transfer.get("reference_timeline") or [])
    gap_beats = list(reference_transfer.get("silent_gap_beats") or [])
    if mode != "structure_transfer":
        return {
            "mode": mode,
            "instruction": (
                "Existing inspiration-only behavior: borrow useful mechanics without preserving exact scene structure."
            ),
        }
    expected_sequence = _build_reference_transfer_sequence(timeline, gap_beats)
    silent_gap_strategy = _text(filled_slots.get("silent_gap_strategy"), 260) if gap_beats else ""
    return {
        "mode": mode,
        "instruction": (
            "Preserve the reference timeline order. Generate one scene per reference_timeline scene plus each "
            "silent_gap beat; do not collapse into generic hook/problem/proof/CTA."
        ),
        "reference_scene_count": len(timeline),
        "silent_gap_count": len(gap_beats),
        "required_total_scene_count": len(timeline) + len(gap_beats),
        "required_ordered_mapping_sequence": expected_sequence,
        "reference_focus_point": _text(reference_transfer.get("reference_focus_point"), 180),
        **({"silent_gap_strategy": silent_gap_strategy} if silent_gap_strategy else {}),
        "reference_timeline": _shrink_value(timeline, max_string=220, max_items=16),
        "silent_gap_beats": _shrink_value(gap_beats, max_string=220, max_items=8),
        "strict_rules": [
            "Each generated scene reference_mapping must name the source reference scene or silent gap.",
            "The generated scenes count and order must exactly match required_ordered_mapping_sequence.",
            "Silent gap beats must keep narration empty unless silent_gap_strategy asks for voiceover.",
            "Preserve scene order and do not merge adjacent reference scenes.",
        ],
    }


def _build_reference_template_contract(reference_template: dict[str, Any]) -> dict[str, Any]:
    if not reference_template:
        return {"mode": "none"}
    adapted_scenes = reference_template.get("adaptedScenes") or reference_template.get("adapted_scenes")
    if isinstance(adapted_scenes, list) and adapted_scenes:
        return {
            "mode": "reference_template",
            "instruction": (
                "Use adaptedScenes as the source of truth for scene order and finalScript. "
                "visualReference is a filming-pattern hint only: composition, distance, movement, cut rhythm, "
                "reaction structure, and subtitle breathing. Do not infer content, characters, places, props, "
                "or events from source-specific visual words."
            ),
            "preparation_id": _text(reference_template.get("referenceTemplatePreparationId"), 120),
            "adapted_scenes": _shrink_value(adapted_scenes, max_string=240, max_items=16),
            "generation_context": _shrink_value(
                reference_template.get("generationContext"),
                max_string=260,
                max_items=24,
            ),
            "strict_rules": [
                "Preserve adaptedScenes order and one generated scene per adapted scene.",
                "Use adaptedScenes[].finalScript as the content source for that scene.",
                "Use adaptedScenes[].sceneCore for story role, not source-specific wording.",
                "Do not treat visualReference as source content; use it only as filming-pattern hints.",
                "Do not use replacementDirectives, slots, or sourceMappings in this path.",
                "Do not copy source-specific names, relationships, places, products, props, prices, menus, or events listed in avoidCopyingSpecifics.",
                "Keep existing guideContent/scriptContent response shape unchanged.",
            ],
        }
    return {
        "mode": "reference_template",
        "instruction": (
            "Use generationContext.sceneOutline as the compact reference framework. Apply slots[].value to the "
            "matching sourceMappings before writing scenes; do not expose slot ids or raw source mapping internals."
        ),
        "preparation_id": _text(reference_template.get("referenceTemplatePreparationId"), 120),
        "display_framework": _shrink_value(
            reference_template.get("displayFrameworkSummary"),
            max_string=220,
            max_items=16,
        ),
        "slots": _shrink_value(reference_template.get("slots"), max_string=220, max_items=24),
        "source_mappings": _shrink_value(reference_template.get("sourceMappings"), max_string=180, max_items=32),
        "generation_context": _shrink_value(
            reference_template.get("generationContext"),
            max_string=260,
            max_items=24,
        ),
        "strict_rules": [
            "This is template-fill mode, not inspiration mode: first mentally replace mapped source text with "
            "slots[].value, then write the guide from that filled framework.",
            "Reflect each non-empty slot value in every generated scene where the mapped source text appears.",
            "Preserve the reference template scene order unless a user slot explicitly changes the flow.",
            "Preserve non-slot subtitle/spoken framework, scene role, pacing, and joke/story mechanics as closely as "
            "possible; only adjust grammar directly around replaced values.",
            "Do not convert the template into a generic product-promotion hook/problem/proof/CTA structure unless "
            "that structure is already present in generationContext.sceneOutline.",
            "Do not paste original reference wording when a slot value replaces it, but keep non-slot wording's "
            "meaning and order.",
            "Keep existing guideContent/scriptContent response shape unchanged.",
        ],
    }


def _build_reference_transfer_sequence(timeline: list[Any], gap_beats: list[Any]) -> list[dict[str, Any]]:
    gaps_by_scene: dict[int, list[dict[str, Any]]] = {}
    for gap in gap_beats:
        if not isinstance(gap, dict):
            continue
        try:
            scene_number = int(gap.get("from_scene_number") or 0)
        except (TypeError, ValueError):
            scene_number = 0
        if scene_number > 0:
            gaps_by_scene.setdefault(scene_number, []).append(gap)

    sequence: list[dict[str, Any]] = []
    for index, scene in enumerate(timeline, start=1):
        if not isinstance(scene, dict):
            continue
        try:
            scene_number = int(scene.get("scene_number") or index)
        except (TypeError, ValueError):
            scene_number = index
        sequence.append({"type": "reference_scene", "scene_number": scene_number})
        for gap in gaps_by_scene.get(scene_number, []):
            sequence.append(
                {
                    "type": "silent_gap",
                    "beat_id": gap.get("beat_id"),
                    "from_scene_number": gap.get("from_scene_number"),
                    "to_scene_number": gap.get("to_scene_number"),
                    "narration_rule": "empty_unless_silent_gap_strategy_requests_voiceover",
                }
            )
    return sequence


def _build_compact_planning_blueprint(project_brief: dict[str, Any]) -> dict[str, Any]:
    script_blueprint = dict(project_brief.get("script_blueprint") or {})
    filming_blueprint = dict(project_brief.get("filming_guide_blueprint") or {})
    return {
        "storyboard_rewrite_plan": [
            _compact_storyboard_beat(beat)
            for beat in list(project_brief.get("storyboard_rewrite_plan") or [])[:8]
            if isinstance(beat, dict)
        ],
        "script_blueprint": _pick_dict(
            script_blueprint,
            [
                "hook_line_candidates",
                "beat_script_outline",
                "cta_variants",
                "execution_contract",
                "risk_watchouts",
            ],
            max_string=240,
            max_items=8,
        ),
        "filming_guide_blueprint": _pick_dict(
            filming_blueprint,
            [
                "must_capture_shots",
                "proof_focus",
                "editing_rules",
                "execution_contract",
                "execution_guardrails",
                "subtitle_system",
            ],
            max_string=240,
            max_items=8,
        ),
    }


def _build_project_brief_summary(project_brief: dict[str, Any]) -> dict[str, Any]:
    return _pick_dict(
        project_brief,
        [
            "hook_direction",
            "story_direction",
            "core_message",
            "target_audience",
            "target_reaction",
            "cta_direction",
            "winning_angle",
            "must_keep",
            "must_avoid",
            "risk_memo",
        ],
        max_string=260,
        max_items=8,
    )


def _compact_validation_context(validation_context: dict[str, Any]) -> dict[str, Any]:
    return _pick_dict(
        validation_context,
        [
            "total_cuts",
            "cps",
            "silence_ratio",
            "face_appears_in_video",
            "face_exposure_plan",
            "video_type",
            "target_duration_sec",
            "reference_transfer",
        ],
        max_string=180,
        max_items=8,
    )


def _compact_reference_dimension_cards(value: Any) -> list[Any]:
    if not isinstance(value, list):
        return []
    return [_shrink_value(item, max_string=200, max_items=8) for item in value[:6]]


def _compact_reference_scene(scene: Any) -> dict[str, Any]:
    if not isinstance(scene, dict):
        return {"description": _text(scene, 320)}
    return {
        "time_range": _first_non_empty(scene.get("time_range"), scene.get("timestamp"), scene.get("start_end")),
        "role": _first_non_empty(scene.get("role"), scene.get("scene_role"), scene.get("phase")),
        "description": _first_non_empty(
            _text(scene.get("description"), 420),
            _text(scene.get("visual_summary"), 420),
            _text(scene.get("visual"), 420),
        ),
        "subtitle_or_text": _first_non_empty(
            _text(scene.get("subtitle_summary"), 240),
            _text(scene.get("subtitle"), 240),
            _text(scene.get("text"), 240),
        ),
        "observed_evidence": _first_non_empty(
            _text(scene.get("evidence"), 360),
            _text(scene.get("takeaway"), 360),
            _text(scene.get("insight"), 360),
        ),
        "transfer_hint": _first_non_empty(
            _text(scene.get("transfer_hint"), 260),
            _text(scene.get("why_it_works"), 260),
        ),
    }


def _compact_reference_evidence(item: Any) -> dict[str, Any]:
    if not isinstance(item, dict):
        return {"evidence": _text(item, 360)}
    return {
        "role": _first_non_empty(item.get("role"), item.get("scene_role"), item.get("phase")),
        "time_range": _first_non_empty(item.get("time_range"), item.get("timestamp"), item.get("start_end")),
        "evidence": _first_non_empty(
            _text(item.get("evidence"), 420),
            _text(item.get("description"), 420),
            _text(item.get("rationale"), 420),
        ),
        "mechanic": _first_non_empty(
            _text(item.get("mechanic"), 260),
            _text(item.get("viral_point"), 260),
            _text(item.get("takeaway"), 260),
        ),
    }


def _compact_storyboard_beat(beat: dict[str, Any]) -> dict[str, Any]:
    return {
        "beat_id": _text(beat.get("beat_id"), 120),
        "beat_goal": _text(beat.get("beat_goal"), 220),
        "visual_intent": _text(beat.get("visual_intent"), 260),
        "spoken_intent": _text(beat.get("spoken_intent"), 260),
        "subtitle_intent": _text(beat.get("subtitle_intent"), 180),
        "transition_rule": _text(beat.get("transition_rule"), 120),
        "reference_dimensions": _string_list(beat.get("reference_dimensions"))[:6],
        "proof_requirement": _text(beat.get("proof_requirement"), 180),
        "must_show": _string_list(beat.get("must_show"))[:4],
        "must_say": _string_list(beat.get("must_say"))[:4],
    }


def _select_representative_items(items: list[Any], *, max_items: int) -> list[Any]:
    if len(items) <= max_items:
        return items
    if max_items <= 2:
        return items[:max_items]
    selected: list[Any] = []
    seen_indexes: set[int] = set()
    candidate_indexes = [0, 1, 2, len(items) - 2, len(items) - 1]
    if max_items > len(candidate_indexes):
        step = (len(items) - 1) / float(max_items - 1)
        candidate_indexes.extend(round(step * index) for index in range(max_items))
    for index in candidate_indexes:
        if not 0 <= index < len(items) or index in seen_indexes:
            continue
        selected.append(items[index])
        seen_indexes.add(index)
        if len(selected) >= max_items:
            break
    return selected


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return list(value.values())
    return []


def _pick_dict(value: Any, keys: list[str], *, max_string: int, max_items: int) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    result: dict[str, Any] = {}
    for key in keys:
        if key not in value:
            continue
        compacted = _shrink_value(value.get(key), max_string=max_string, max_items=max_items)
        if compacted not in (None, "", [], {}):
            result[key] = compacted
    return result


def _shrink_value(value: Any, *, max_string: int, max_items: int) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        return _text(value, max_string)
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= max_items:
                break
            compacted = _shrink_value(item, max_string=max_string, max_items=max_items)
            if compacted not in (None, "", [], {}):
                result[str(key)] = compacted
        return result
    if isinstance(value, list):
        result = []
        for item in value[:max_items]:
            compacted = _shrink_value(item, max_string=max_string, max_items=max_items)
            if compacted not in (None, "", [], {}):
                result.append(compacted)
        return result
    return value


def _text(value: Any, max_length: int) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = json.dumps(sanitize_for_llm(value), ensure_ascii=False, sort_keys=True)
    return sanitize_text(str(value), max_length=max_length)


def _build_user_input_coverage_requirements(
    *,
    project_brief: dict[str, Any],
    product_fact_sheet: dict[str, Any],
    filled_slots: dict[str, Any],
    product_facts: dict[str, Any],
) -> dict[str, Any]:
    return {
        "instruction": (
            "Reflect these values across scenes. If a value is useful for the video, it should appear in "
            "subject, narration, subtitle_text, must_show, planning_rationale, or director_note."
        ),
        "promotion_subject_type": _first_non_empty(
            product_facts.get("promotion_subject_type"),
            filled_slots.get("promotion_subject_type"),
        ),
        "promotion_subject_reason": _first_non_empty(
            product_facts.get("promotion_subject_reason"),
            filled_slots.get("promotion_subject_reason"),
        ),
        "product_name": _first_non_empty(
            product_fact_sheet.get("product_name"),
            product_facts.get("product_name"),
            filled_slots.get("product_name"),
        ),
        "core_features_or_benefits": _compact_list(
            product_fact_sheet.get("core_benefits"),
            product_facts.get("primary_benefits"),
            filled_slots.get("core_message"),
        ),
        "differentiators": _compact_list(
            product_fact_sheet.get("differentiator"),
            product_fact_sheet.get("price_or_offer"),
            product_facts.get("price_points"),
            filled_slots.get("main_benefit"),
            filled_slots.get("core_message"),
        ),
        "target_audience": _first_non_empty(
            project_brief.get("target_audience"),
            filled_slots.get("target_audience"),
            product_facts.get("target_audience_hint"),
        ),
        "hook_direction": _first_non_empty(
            project_brief.get("hook_direction"),
            filled_slots.get("hook_point"),
        ),
        "story_direction": _first_non_empty(
            project_brief.get("story_direction"),
            filled_slots.get("story_direction"),
        ),
        "core_message": _first_non_empty(
            project_brief.get("core_message"),
            filled_slots.get("core_message"),
            product_fact_sheet.get("one_line_intro"),
        ),
        "proof_source": _first_non_empty(
            filled_slots.get("proof_source"),
            _first_list_item(product_fact_sheet.get("proof_points")),
            _first_list_item(product_facts.get("proof_points")),
        ),
        "cta_goal": _first_non_empty(
            project_brief.get("cta_direction"),
            filled_slots.get("cta_goal"),
            product_fact_sheet.get("cta_goal"),
            product_facts.get("cta_goal"),
        ),
    }


def _build_reference_transfer_requirements(
    *,
    analysis_raw_payload: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
    benchmark_profile: dict[str, Any],
) -> dict[str, Any]:
    frontend_structure = dict((analysis_raw_payload.get("structure") or {}))
    frontend_hook = dict((analysis_raw_payload.get("hook") or {}))
    frontend_thumbnail = dict((analysis_raw_payload.get("thumbnail") or {}))
    return {
        "instruction": (
            "Use these observed reference mechanics as transfer sources. Do not copy wording; convert the "
            "mechanic into the user's product, proof, and CTA."
        ),
        "thumbnail_mechanics": _compact_list(
            frontend_thumbnail.get("mainText"),
            frontend_thumbnail.get("layout"),
            frontend_thumbnail.get("emotionTrigger"),
            frontend_thumbnail.get("coreAnalysis"),
        ),
        "hook_mechanics": _compact_list(
            frontend_hook.get("openingType"),
            frontend_hook.get("emotionTrigger"),
            frontend_hook.get("coreAnalysis"),
            frontend_hook.get("evidence"),
        ),
        "structure_mechanics": _compact_list(
            benchmark_profile.get("structure_summary"),
            frontend_structure.get("oneLineSummary"),
            frontend_structure.get("editingPoints"),
            frontend_structure.get("viralPoints"),
            frontend_structure.get("ctaStrategy"),
        ),
        "reference_scenes": list(benchmark_breakdown.get("scenes") or [])[:8],
    }


def _normalize_llm_guide(
    *,
    response: dict[str, Any],
    seed_guide: dict[str, Any],
    max_duration_sec: int,
    min_duration_sec: int | None = None,
) -> dict[str, Any]:
    if min_duration_sec is None:
        min_duration_sec = _duration_min_from_seed(seed_guide=seed_guide, max_duration_sec=max_duration_sec)
    scenes = list(response.get("scenes") or [])
    if not 2 <= len(scenes) <= 16:
        raise GenerationGuideLLMError("LLM generation guide must contain 2 to 16 scenes")

    normalized_scenes = _normalize_scenes(
        scenes,
        max_duration_sec=max_duration_sec,
        min_duration_sec=min_duration_sec,
    )
    duration_check = _normalize_duration_check(
        response.get("duration_check"),
        normalized_scenes=normalized_scenes,
        max_duration_sec=max_duration_sec,
        min_duration_sec=min_duration_sec,
    )
    guide = dict(seed_guide)
    guide["hook_strategy"] = _string_value(response.get("hook_strategy"), guide.get("hook_strategy"))
    guide["viral_point"] = _string_value(response.get("viral_point"), guide.get("viral_point"))
    guide["benchmark_rationale"] = _string_value(
        response.get("benchmark_rationale"),
        guide.get("benchmark_rationale"),
    )
    guide["camera_guide"] = _merge_camera_guide(guide.get("camera_guide"), response.get("camera_guide"))
    guide["layout_guide"] = _merge_dict(guide.get("layout_guide"), response.get("layout_guide"))
    guide["differentiation"] = _merge_dict(guide.get("differentiation"), response.get("differentiation"))
    guide["delivery_strategy"] = _merge_dict(guide.get("delivery_strategy"), response.get("delivery_strategy"))
    production_specs = dict(guide.get("production_specs") or {})
    production_specs["recommended_cut_count"] = len(normalized_scenes)
    guide["production_specs"] = production_specs
    guide["duration_check"] = duration_check
    guide["scenes"] = normalized_scenes
    _validate_guide_language_contract(guide)
    return guide


def _normalize_scenes(
    raw_scenes: list[Any],
    *,
    max_duration_sec: int,
    min_duration_sec: int | None = None,
) -> list[dict[str, Any]]:
    durations = [_positive_float(dict(scene or {}).get("duration_sec")) for scene in raw_scenes]
    duration_sum = round(sum(durations), 2)
    if duration_sum > float(max_duration_sec) + 0.1:
        raise GenerationGuideLLMError(
            f"LLM scene durations exceed max duration: sum={duration_sum} max={max_duration_sec}"
        )
    if min_duration_sec is not None and duration_sum < float(min_duration_sec) - 0.1:
        raise GenerationGuideLLMError(
            f"LLM scene durations are below requested range: sum={duration_sum} min={min_duration_sec}"
        )

    normalized: list[dict[str, Any]] = []
    cursor = 0.0
    seen_subjects: set[str] = set()
    required_text_fields = (
        "scene_role",
        "role_purpose",
        "subject",
        "narration",
        "subtitle_text",
        "camera_action",
        "director_note",
        "planning_rationale",
        "reference_mapping",
    )
    for index, raw in enumerate(raw_scenes, start=1):
        scene = dict(raw or {})
        duration = _positive_float(scene.get("duration_sec"))
        normalized_scene = {
            "scene_number": index,
            "beat_id": _string_value(scene.get("beat_id"), f"llm_scene_{index}"),
            "scene_role": _string_value(scene.get("scene_role"), ""),
            "role_purpose": _string_value(scene.get("role_purpose"), ""),
            "time_range": _format_time_range(cursor, cursor + duration),
            "duration_sec": duration,
            "shot_type": _string_value(scene.get("shot_type"), ""),
            "camera_action": _string_value(scene.get("camera_action"), ""),
            "subject": _string_value(scene.get("subject"), ""),
            "narration": _string_value(scene.get("narration"), ""),
            "subtitle_text": _string_value(scene.get("subtitle_text"), ""),
            "transition": _string_value(scene.get("transition"), "hard_cut"),
            "reference_dimensions": _string_list(scene.get("reference_dimensions")),
            "proof_insertion": _string_value(scene.get("proof_insertion"), ""),
            "must_show": _string_list(scene.get("must_show")),
            "must_say": _string_list(scene.get("must_say")),
            "emotion_target": _string_value(scene.get("emotion_target"), ""),
            "retention_trigger": _string_value(scene.get("retention_trigger"), ""),
            "proof_requirement": _string_value(scene.get("proof_requirement"), ""),
            "forbidden_moves": _string_list(scene.get("forbidden_moves")),
            "line_budget_chars": _positive_int(scene.get("line_budget_chars"), 42),
            "subtitle_budget_chars": _positive_int(scene.get("subtitle_budget_chars"), 24),
            "scene_emphasis": _string_value(scene.get("scene_emphasis"), ""),
            "planning_rationale": _string_value(scene.get("planning_rationale"), ""),
            "reference_mapping": _string_value(scene.get("reference_mapping"), ""),
            "director_note": _string_value(scene.get("director_note"), ""),
            "reference_capture_hints": _normalize_reference_capture_hints(scene.get("reference_capture_hints")),
        }
        missing = [field for field in required_text_fields if not normalized_scene[field]]
        if missing:
            raise GenerationGuideLLMError(f"LLM scene {index} is missing required fields: {','.join(missing)}")
        subject = normalized_scene["subject"]
        if subject in seen_subjects:
            raise GenerationGuideLLMError(f"LLM scene subject duplicated: {subject}")
        _validate_scene_language_contract(normalized_scene, index=index)
        seen_subjects.add(subject)
        normalized.append(normalized_scene)
        cursor = round(cursor + duration, 2)
    return normalized


def _normalize_duration_check(
    value: Any,
    *,
    normalized_scenes: list[dict[str, Any]],
    max_duration_sec: int,
    min_duration_sec: int | None = None,
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise GenerationGuideLLMError("LLM response must include duration_check")

    actual_sum = round(sum(float(scene.get("duration_sec") or 0.0) for scene in normalized_scenes), 2)
    declared_max = _positive_float(value.get("max_duration_sec"))
    declared_sum = _positive_float(value.get("scene_duration_sum_sec"))
    declared_count = _positive_int(value.get("scene_count"), 0)
    if abs(declared_max - float(max_duration_sec)) > 0.1:
        raise GenerationGuideLLMError(
            f"LLM duration_check max_duration_sec mismatch: value={declared_max} max={max_duration_sec}"
        )
    if abs(declared_sum - actual_sum) > 0.1:
        raise GenerationGuideLLMError(
            f"LLM duration_check scene_duration_sum_sec mismatch: value={declared_sum} actual={actual_sum}"
        )
    if declared_sum > float(max_duration_sec) + 0.1:
        raise GenerationGuideLLMError(
            f"LLM duration_check exceeds max duration: value={declared_sum} max={max_duration_sec}"
        )
    if min_duration_sec is not None and declared_sum < float(min_duration_sec) - 0.1:
        raise GenerationGuideLLMError(
            f"LLM duration_check is below requested range: value={declared_sum} min={min_duration_sec}"
        )
    if declared_count != len(normalized_scenes):
        raise GenerationGuideLLMError(
            f"LLM duration_check scene_count mismatch: value={declared_count} actual={len(normalized_scenes)}"
        )
    if value.get("coverage_complete") is not True:
        raise GenerationGuideLLMError("LLM duration_check coverage_complete must be true")

    return {
        "min_duration_sec": min_duration_sec,
        "max_duration_sec": declared_max,
        "scene_duration_sum_sec": declared_sum,
        "scene_count": declared_count,
        "coverage_complete": True,
        "reasoning": _string_value(value.get("reasoning"), ""),
    }


def _validate_guide_language_contract(guide: dict[str, Any]) -> None:
    for path in _USER_FACING_TOP_LEVEL_STRING_PATHS:
        _assert_korean_user_facing_text(_value_at_path(guide, path), ".".join(path))
    for path in _USER_FACING_TOP_LEVEL_LIST_PATHS:
        value = _value_at_path(guide, path)
        for index, item in enumerate(_string_list(value)):
            _assert_korean_user_facing_text(item, f"{'.'.join(path)}[{index}]")


def _validate_scene_language_contract(scene: dict[str, Any], *, index: int) -> None:
    for field in _USER_FACING_SCENE_STRING_FIELDS:
        _assert_korean_user_facing_text(scene.get(field), f"scenes[{index}].{field}")
    for field in _USER_FACING_SCENE_LIST_FIELDS:
        for item_index, item in enumerate(_string_list(scene.get(field))):
            _assert_korean_user_facing_text(item, f"scenes[{index}].{field}[{item_index}]")


def _assert_korean_user_facing_text(value: Any, field_path: str) -> None:
    text = _string_value(value, "")
    if not text or not _is_probably_english_user_facing_text(text):
        return
    sample = _redact_language_error_sample(text)
    raise GenerationGuideLLMError(
        f"LLM user-facing text must be Korean: field={field_path} sample={sample}"
    )


def _is_probably_english_user_facing_text(text: str) -> bool:
    cleaned = _strip_allowed_non_korean_tokens(text)
    if len(cleaned.strip()) < 16:
        return False
    hangul_count = len(re.findall(r"[가-힣]", cleaned))
    latin_count = len(re.findall(r"[A-Za-z]", cleaned))
    if latin_count >= 12 and hangul_count == 0:
        return True
    return latin_count >= 24 and latin_count > hangul_count * 1.5


def _strip_allowed_non_korean_tokens(text: str) -> str:
    cleaned = _URL_PATTERN.sub(" ", text)
    cleaned = _MIXED_CASE_BRAND_PATTERN.sub(" ", cleaned)
    cleaned = _CODELIKE_TOKEN_PATTERN.sub(" ", cleaned)
    cleaned = _UPPER_ABBREVIATION_PATTERN.sub(" ", cleaned)
    cleaned = _CAMERA_LOAN_TOKEN_PATTERN.sub(" ", cleaned)
    return cleaned


def _redact_language_error_sample(text: str) -> str:
    sample = re.sub(r"\s+", " ", text).strip()
    if len(sample) > 120:
        return sample[:117] + "..."
    return sample


def _value_at_path(value: dict[str, Any], path: tuple[str, ...]) -> Any:
    current: Any = value
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _response_schema() -> dict[str, Any]:
    string_array = {"type": "array", "items": {"type": "string"}}
    scene_schema = {
        "type": "object",
        "properties": {
            "beat_id": {"type": "string"},
            "scene_role": {"type": "string"},
            "role_purpose": {"type": "string"},
            "duration_sec": {
                "type": "number",
                "minimum": 1.5,
                "maximum": 8.0,
                "description": (
                    "Final timeline duration of this scene in seconds. "
                    "The sum across all scenes must be less than or equal to max_duration_sec."
                ),
            },
            "shot_type": {"type": "string"},
            "camera_action": {"type": "string"},
            "subject": {"type": "string"},
            "narration": {"type": "string"},
            "subtitle_text": {"type": "string"},
            "transition": {"type": "string"},
            "reference_dimensions": {"type": "array", "items": {"type": "string"}},
            "proof_insertion": {"type": "string"},
            "must_show": {"type": "array", "items": {"type": "string"}},
            "must_say": {"type": "array", "items": {"type": "string"}},
            "emotion_target": {"type": "string"},
            "retention_trigger": {"type": "string"},
            "proof_requirement": {"type": "string"},
            "forbidden_moves": {"type": "array", "items": {"type": "string"}},
            "line_budget_chars": {"type": "integer"},
            "subtitle_budget_chars": {"type": "integer"},
            "scene_emphasis": {"type": "string"},
            "planning_rationale": {"type": "string"},
            "reference_mapping": {"type": "string"},
            "director_note": {"type": "string"},
            "reference_capture_hints": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "timestamp_sec": {"type": "number"},
                        "reason": {"type": "string"},
                    },
                    "required": ["timestamp_sec", "reason"],
                },
            },
        },
        "required": _required_scene_fields(),
    }
    duration_check_schema = {
        "type": "object",
        "properties": {
            "min_duration_sec": {"type": "number"},
            "max_duration_sec": {"type": "number"},
            "scene_duration_sum_sec": {"type": "number"},
            "scene_count": {"type": "integer"},
            "coverage_complete": {"type": "boolean"},
            "reasoning": {"type": "string"},
        },
        "required": [
            "max_duration_sec",
            "scene_duration_sum_sec",
            "scene_count",
            "coverage_complete",
            "reasoning",
        ],
    }
    return {
        "type": "object",
        "properties": {
            "duration_check": duration_check_schema,
            "hook_strategy": {"type": "string"},
            "viral_point": {"type": "string"},
            "benchmark_rationale": {"type": "string"},
            "camera_guide": {
                "type": "object",
                "properties": {
                    "primary_angle": {"type": "string"},
                    "movement": {"type": "string"},
                    "face_instruction": {"type": "string"},
                },
                "required": ["primary_angle", "movement", "face_instruction"],
            },
            "layout_guide": {
                "type": "object",
                "properties": {
                    "subtitle_zone": {"type": "string"},
                    "text_density": {"type": "string"},
                },
                "required": ["subtitle_zone", "text_density"],
            },
            "differentiation": {
                "type": "object",
                "properties": {
                    "inspired_from_reference": {"type": "string"},
                    "unique_to_creator": {"type": "string"},
                    "target_audience": {"type": "string"},
                    "core_message": {"type": "string"},
                    "cta": {"type": "string"},
                },
                "required": [
                    "inspired_from_reference",
                    "unique_to_creator",
                    "target_audience",
                    "core_message",
                    "cta",
                ],
            },
            "delivery_strategy": {
                "type": "object",
                "properties": {
                    "visual_motif": {"type": "string"},
                    "transition_motif": {"type": "string"},
                    "retention_devices": string_array,
                    "performance_notes": string_array,
                    "subtitle_keywords": string_array,
                    "proof_bridge_lines": string_array,
                    "cta_close_variants": string_array,
                    "tone_anchors": string_array,
                    "execution_guardrails": string_array,
                },
                "required": [
                    "visual_motif",
                    "transition_motif",
                    "retention_devices",
                    "performance_notes",
                    "subtitle_keywords",
                    "proof_bridge_lines",
                    "cta_close_variants",
                    "tone_anchors",
                    "execution_guardrails",
                ],
            },
            "scenes": {"type": "array", "items": scene_schema},
        },
        "required": [
            "duration_check",
            "hook_strategy",
            "viral_point",
            "benchmark_rationale",
            "camera_guide",
            "layout_guide",
            "differentiation",
            "delivery_strategy",
            "scenes",
        ],
    }


def _required_scene_fields() -> list[str]:
    return [
        "scene_role",
        "role_purpose",
        "duration_sec",
        "shot_type",
        "camera_action",
        "subject",
        "narration",
        "subtitle_text",
        "transition",
        "must_show",
        "must_say",
        "planning_rationale",
        "reference_mapping",
        "director_note",
    ]


def _compact_list(*values: Any) -> list[str]:
    items: list[str] = []
    for value in values:
        if isinstance(value, list):
            for item in value:
                text = _string_value(item, "")
                if text and text not in items:
                    items.append(text)
            continue
        text = _string_value(value, "")
        if text and text not in items:
            items.append(text)
    return items


def _first_non_empty(*values: Any) -> str:
    for value in values:
        if isinstance(value, list):
            value = _first_list_item(value)
        text = _string_value(value, "")
        if text:
            return text
    return ""


def _first_list_item(values: Any) -> str:
    if not isinstance(values, list):
        return ""
    for value in values:
        text = _string_value(value, "")
        if text:
            return text
    return ""


def _merge_dict(base: Any, override: Any) -> dict[str, Any]:
    merged = dict(base or {})
    if isinstance(override, dict):
        for key, value in override.items():
            if value not in (None, "", [], {}):
                merged[str(key)] = value
    return merged


def _merge_camera_guide(base: Any, override: Any) -> dict[str, Any]:
    merged = _merge_dict(base, override)
    base_instruction = _string_value(dict(base or {}).get("face_instruction"), "")
    merged_instruction = _string_value(merged.get("face_instruction"), "")
    if ("절대" in base_instruction or "금지" in base_instruction) and not (
        "절대" in merged_instruction or "금지" in merged_instruction
    ):
        merged["face_instruction"] = base_instruction
    return merged


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _format_time_range(start: float, end: float) -> str:
    return f"{start:.1f}s - {end:.1f}s"


def _duration_min_from_seed(*, seed_guide: dict[str, Any], max_duration_sec: int) -> int | None:
    meta = dict(seed_guide.get("meta") or {})
    raw_min = meta.get("target_duration_min_sec")
    try:
        min_duration_sec = int(raw_min)
    except (TypeError, ValueError):
        return None
    if min_duration_sec <= 0 or min_duration_sec >= max_duration_sec:
        return None
    return min_duration_sec


def _normalize_reference_capture_hints(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []

    hints: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        try:
            timestamp_sec = round(float(item.get("timestamp_sec")), 2)
        except (TypeError, ValueError):
            continue
        if timestamp_sec < 0:
            continue
        reason = _string_value(item.get("reason"), "")
        hints.append({
            "timestamp_sec": timestamp_sec,
            "reason": reason,
        })
    return hints[:4]


def _positive_float(value: Any) -> float:
    try:
        normalized = float(value)
    except (TypeError, ValueError):
        raise GenerationGuideLLMError("LLM scene duration_sec must be a positive number")
    if normalized <= 0:
        raise GenerationGuideLLMError("LLM scene duration_sec must be a positive number")
    return round(normalized, 2)


def _positive_int(value: Any, default: int) -> int:
    try:
        normalized = int(value)
    except (TypeError, ValueError):
        return default
    return normalized if normalized > 0 else default


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [text for text in (_string_value(item, "") for item in value) if text]


def _string_value(value: Any, fallback: Any = "") -> str:
    text = str(value if value is not None else fallback or "").strip()
    return text
