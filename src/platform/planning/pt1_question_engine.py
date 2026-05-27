from __future__ import annotations

import asyncio
import json
from typing import Any

from src.agent.llm_client import llm_client
from src.agent.prompt_registry import resolve_category_prompt_name
from src.agent.sanitized_context import sanitize_for_llm
from src.domain.category_profiles import PRODUCT_PROMOTION
from src.platform.planning.category_context import resolve_planning_category_context
from src.platform.planning.planning_llm_engine import is_planning_llm_available
from src.platform.planning.pt1_question_profiles import (
    PRODUCT_PROMOTION_AXIS_SLOT_MAP,
    PRODUCT_PROMOTION_PT1_COLLECTION_SLOTS,
    PRODUCT_PROMOTION_PRIORITY_SLOTS,
    PRODUCT_PROMOTION_REFERENCE_AXES,
    PRODUCT_PROMOTION_REQUIRED_SLOTS,
    PRODUCT_PROMOTION_SLOT_AXIS_MAP,
    product_promotion_profile,
)
from src.platform.planning.slot_readiness import evaluate_product_promotion_readiness
from src.platform.reference_transfer import (
    REFERENCE_USAGE_STRUCTURE_TRANSFER,
    compact_reference_transfer_context,
    normalize_reference_transfer_request,
)
from src.utils.runtime_logger import logger
from src.utils.settings import settings

FAST_PT1_PLANNING_MODE = "pt1_fast"
FAST_PT1_SOURCE_TYPE = "fast_pt1_questions"
_DEFAULT_QUESTION_TIMEOUT_SECONDS = 60.0
_DEFAULT_TEXT_CLASSIFICATION_TIMEOUT_SECONDS = 30.0
_MAX_QUESTION_GENERATION_ATTEMPTS = 2
_READINESS_TO_PT1_SLOT_MAP = {
    "viewer_problem": "hook_point",
    "main_benefit": "core_message",
    "benchmark_transfer_intent": "story_direction",
}


class FastPt1QuestionGenerationError(RuntimeError):
    """Raised when PT1 question generation cannot produce a valid LLM result."""


class FastPt1TextClassificationError(RuntimeError):
    """Raised when PT1 direct-text classification is required but unavailable."""


async def build_fast_pt1_question_result(
    context: dict[str, Any],
    *,
    allow_llm: bool = True,
    allow_text_classification: bool = True,
) -> dict[str, Any]:
    category_context = resolve_planning_category_context(context)
    user_intake = _build_user_intake(context)
    benchmark_compact = build_benchmark_compact_context(context)
    reference_transfer = normalize_reference_transfer_request(context)
    text_classification = await classify_direct_text_fields_once(context, allow_llm=allow_text_classification)
    source_prefill = _extract_source_prefill(text_classification)
    slot_state = build_product_promotion_slot_state(
        context,
        user_intake=user_intake,
        text_classification=text_classification,
    )
    slot_state["source_prefill"] = source_prefill
    slot_state["reference_transfer"] = compact_reference_transfer_context(reference_transfer)
    slot_state["filled_slots"]["reference_usage_mode"] = reference_transfer["reference_usage_mode"]
    if reference_transfer["reference_focus_point"]:
        slot_state["filled_slots"]["reference_focus_point"] = reference_transfer["reference_focus_point"]
    slot_state["text_field_classification"] = _compact_text_classification_for_prompt(text_classification)
    readiness_report = await evaluate_product_promotion_readiness(
        slot_state["filled_slots"],
        slot_status=slot_state["slot_status"],
        raw_category=category_context["category"],
        raw_variant=category_context["variant"],
        context_summary={
            "category": category_context["category"],
            "category_variant": category_context["variant"],
            "category_profile": category_context["profile"],
            "user_intake": user_intake,
            "benchmark_compact": benchmark_compact,
            "text_field_classification": text_classification,
        },
    )
    planning_readiness = dict(readiness_report["planning_readiness"])
    deterministic_blocking_slots = list(slot_state.get("blocking_slots") or [])
    target_question_slots = _target_question_slots(slot_state)
    deterministic_blocks_questions = (
        str(slot_state.get("readiness_level") or "").upper() == "INSUFFICIENT"
        and bool(deterministic_blocking_slots)
    )
    next_action = str(planning_readiness.get("next_action") or "").strip().lower()
    guide_ready = bool(planning_readiness.get("can_generate_filming_guide") or planning_readiness.get("guide_ready"))
    finalize_ready = bool(planning_readiness.get("finalize_ready"))
    should_skip_questions = (
        next_action == "proceed"
        and guide_ready
        and finalize_ready
        and not target_question_slots
        and not deterministic_blocking_slots
        and not planning_readiness.get("blocking_slots")
        and not deterministic_blocks_questions
    )
    if should_skip_questions:
        questions = []
    elif target_question_slots:
        questions = await generate_pt1_questions_once(
            user_intake=user_intake,
            slot_state=slot_state,
            benchmark_compact=benchmark_compact,
            category_context=category_context,
            allow_llm=allow_llm,
        )
    else:
        questions = _questions_from_readiness_next_question(
            planning_readiness,
            allowed_slots=set(target_question_slots or PRODUCT_PROMOTION_PT1_COLLECTION_SLOTS),
        )
    questions = _hydrate_question_field_defaults(questions, text_classification)
    questions = _append_silent_gap_strategy_question(
        questions,
        slot_state=slot_state,
        reference_transfer=reference_transfer,
    )
    ready_to_finalize = (
        next_action == "proceed"
        and guide_ready
        and finalize_ready
        and not questions
        and not target_question_slots
        and not deterministic_blocking_slots
        and not planning_readiness.get("blocking_slots")
        and not deterministic_blocks_questions
    )
    if not ready_to_finalize and not questions:
        raise FastPt1QuestionGenerationError(
            "PT1 requires user input but produced no clarifying questions"
        )
    planning_status = "WAITING_FOR_USER"
    latest_summary = (
        "PT1 정보만으로 기획안과 스크립트 초안 생성을 진행할 수 있습니다."
        if ready_to_finalize
        else "기획 질문이 준비되었습니다."
    )
    planning_summary = (
        "PT1 정보가 충분해 최종 기획 생성을 진행할 수 있습니다."
        if ready_to_finalize
        else "기획 질문이 준비되었습니다."
    )
    assistant_message = (
        "PT1에서 필요한 정보가 충분히 확보되어 최종 기획 생성을 진행할 수 있습니다."
        if ready_to_finalize
        else "홍보 기획에 필요한 핵심 질문을 준비했습니다."
    )
    canonical_slot_state = {
        "readiness_level": slot_state["readiness_level"],
        "required_slots": list(PRODUCT_PROMOTION_REQUIRED_SLOTS),
        "priority_slots": list(PRODUCT_PROMOTION_PRIORITY_SLOTS),
        "filled_slots": dict(slot_state["filled_slots"]),
        "missing_slots": list(slot_state["missing_slots"]),
        "blocking_slots": list(slot_state["blocking_slots"]),
        "slot_status": dict(slot_state["slot_status"]),
        "slot_readiness": dict(readiness_report["slot_readiness"]),
        "planning_readiness": planning_readiness,
        "source_prefill": source_prefill,
        "reference_usage_mode": reference_transfer["reference_usage_mode"],
        "reference_focus_point": reference_transfer["reference_focus_point"],
        "reference_transfer": compact_reference_transfer_context(reference_transfer),
    }
    return {
        "planningSessionId": context.get("planningSessionId"),
        "planningMode": FAST_PT1_PLANNING_MODE,
        "planningStatus": planning_status,
        "latestSummary": latest_summary,
        "candidateAngles": [],
        "decisionCards": [],
        "clarifyingQuestions": questions,
        "canonicalSlotState": canonical_slot_state,
        "planningArtifacts": {
            "pt1_question_context": {
                "category": category_context["category"],
                "category_variant": category_context["variant"],
                "category_profile": category_context["profile"],
                "user_intake": user_intake,
                "slot_state": slot_state,
                "slot_readiness": readiness_report["slot_readiness"],
                "planning_readiness": readiness_report["planning_readiness"],
                "benchmark_compact": benchmark_compact,
                "reference_transfer": compact_reference_transfer_context(reference_transfer),
                "text_field_classification": text_classification,
                "source_prefill": source_prefill,
                "question_source": "llm",
                "ready_to_finalize": ready_to_finalize,
            }
        },
        "briefTitle": "홍보 기획 준비",
        "projectBrief": {},
        "adaptationRules": {},
        "riskReport": {},
        "planningSummary": planning_summary,
        "readyForApproval": False,
        "sourceType": FAST_PT1_SOURCE_TYPE,
        "assistantMessage": assistant_message,
        "categoryProfile": category_context["profile"],
        "planningSurface": {
            "mode": FAST_PT1_PLANNING_MODE,
            "summary": "pt.1 정보만으로 최종 기획 생성이 가능합니다." if ready_to_finalize else "pt.1 질문 수집 단계입니다.",
            "canonical_slot_state": canonical_slot_state,
            "slot_readiness": readiness_report["slot_readiness"],
            "planning_readiness": planning_readiness,
            "benchmark_compact": benchmark_compact,
            "reference_transfer": compact_reference_transfer_context(reference_transfer),
            "source_prefill": source_prefill,
            "ready_to_finalize": ready_to_finalize,
        },
        "evaluationTrace": {
            "stage": "planning",
            "planningMode": FAST_PT1_PLANNING_MODE,
            "planningStatus": planning_status,
            "evaluationSummary": "fast pt.1 question generation" if not ready_to_finalize else "fast pt.1 ready to finalize",
        },
    }


async def generate_pt1_questions_once(
    *,
    user_intake: dict[str, Any],
    slot_state: dict[str, Any],
    benchmark_compact: dict[str, Any],
    category_context: dict[str, Any] | None = None,
    allow_llm: bool = True,
) -> list[dict[str, Any]]:
    target_slots = _target_question_slots(slot_state)
    if not target_slots:
        return []
    if not allow_llm or not is_planning_llm_available():
        raise FastPt1QuestionGenerationError("planning LLM is not available for PT1 question generation")
    timeout_seconds = _positive_float(
        getattr(settings, "fast_pt1_question_timeout_seconds", None),
        _DEFAULT_QUESTION_TIMEOUT_SECONDS,
    )
    normalized: list[dict[str, Any]] = []
    missing_target_slots = list(target_slots)
    for attempt in range(1, _MAX_QUESTION_GENERATION_ATTEMPTS + 1):
        attempt_slots = list(missing_target_slots)
        try:
            if attempt == 1:
                llm_questions = await asyncio.wait_for(
                    _generate_llm_questions(
                        user_intake=user_intake,
                        slot_state={**slot_state, "target_slots": attempt_slots},
                        benchmark_compact=benchmark_compact,
                        category_context=category_context or resolve_planning_category_context({}),
                    ),
                    timeout=timeout_seconds,
                )
            else:
                llm_questions = await asyncio.wait_for(
                    _repair_missing_llm_questions(
                        user_intake=user_intake,
                        slot_state={**slot_state, "target_slots": attempt_slots},
                        benchmark_compact=benchmark_compact,
                        category_context=category_context or resolve_planning_category_context({}),
                        missing_target_slots=attempt_slots,
                        generated_slots=[str(item.get("slotKey") or "").strip() for item in normalized],
                    ),
                    timeout=timeout_seconds,
                )
        except Exception as error:
            logger.warning(
                "[FastPT1] LLM question generation failed: attempt=%d/%d type=%s timeout_seconds=%.1f detail=%s",
                attempt,
                _MAX_QUESTION_GENERATION_ATTEMPTS,
                type(error).__name__,
                timeout_seconds,
                error,
            )
            if attempt == 1 and not normalized:
                raise FastPt1QuestionGenerationError(
                    f"PT1 question generation failed: {type(error).__name__}: {error}"
                ) from error
            break
        attempt_questions = _normalize_questions(llm_questions, allowed_slots=set(attempt_slots))
        existing_slots = {str(item.get("slotKey") or "").strip() for item in normalized}
        normalized.extend(
            item
            for item in attempt_questions
            if str(item.get("slotKey") or "").strip() not in existing_slots
        )
        generated_slots = {str(item.get("slotKey") or "").strip() for item in normalized}
        missing_target_slots = [slot for slot in target_slots if slot not in generated_slots]
        if not missing_target_slots:
            break
        if attempt < _MAX_QUESTION_GENERATION_ATTEMPTS:
            logger.warning(
                "[FastPT1] LLM question generation omitted target slots; retrying missing slots: "
                f"{', '.join(missing_target_slots)}"
            )
    if not normalized:
        logger.warning(
            "[FastPT1] LLM question generation returned no usable questions; "
            "using deterministic fallback questions for target slots: %s",
            ", ".join(target_slots),
        )
        normalized = _deterministic_pt1_fallback_questions(
            target_slots,
            user_intake=user_intake,
            benchmark_compact=benchmark_compact,
            category_context=category_context or resolve_planning_category_context({}),
            start_priority=1,
        )
    generated_slots = {str(item.get("slotKey") or "").strip() for item in normalized}
    missing_target_slots = [slot for slot in target_slots if slot not in generated_slots]
    if missing_target_slots:
        logger.warning(
            "[FastPT1] LLM question generation omitted target slots after retry; "
            "using deterministic fallback questions for missing slots: %s",
            ", ".join(missing_target_slots),
        )
        normalized.extend(
            _deterministic_pt1_fallback_questions(
                missing_target_slots,
                user_intake=user_intake,
                benchmark_compact=benchmark_compact,
                category_context=category_context or resolve_planning_category_context({}),
                start_priority=len(normalized) + 1,
            )
        )
    return normalized


async def classify_direct_text_fields_once(
    context: dict[str, Any],
    *,
    allow_llm: bool = True,
) -> dict[str, Any]:
    text_fields = _collect_direct_text_fields(context)
    if not text_fields:
        return {"source": "none", "fields": []}
    if not allow_llm or not is_planning_llm_available():
        raise FastPt1TextClassificationError("planning LLM is not available for PT1 text classification")
    timeout_seconds = _positive_float(
        getattr(settings, "fast_pt1_text_classification_timeout_seconds", None),
        _DEFAULT_TEXT_CLASSIFICATION_TIMEOUT_SECONDS,
    )
    try:
        category_context = resolve_planning_category_context(context)
        return await asyncio.wait_for(
            _classify_direct_text_fields_with_llm(text_fields, category_context=category_context),
            timeout=timeout_seconds,
        )
    except Exception as error:
        logger.warning(
            "[FastPT1] direct text classification failed: type=%s timeout_seconds=%.1f detail=%s",
            type(error).__name__,
            timeout_seconds,
            error,
        )
        raise FastPt1TextClassificationError(
            f"PT1 text classification failed: {type(error).__name__}: {error}"
        ) from error


async def _classify_direct_text_fields_with_llm(
    text_fields: list[dict[str, Any]],
    *,
    category_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    category_context = category_context or resolve_planning_category_context({})
    prompt_name = resolve_category_prompt_name(
        category_context["category"],
        "pt1_text_field_classifier",
        raw_variant=category_context["variant"],
    )
    prompt_data = llm_client.load_prompt(prompt_name)
    prompt = str(prompt_data.get("prompt_template", "")).format(
        text_fields_dump=_json_dump(text_fields),
    )
    schema = {
        "type": "object",
        "properties": {
            "fields": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "field_key": {"type": "string"},
                        "source": {"type": "string"},
                        "text_kind": {"type": "string"},
                        "concreteness": {"type": "string"},
                        "confidence": {"type": "number"},
                        "mapped_slots": {
                            "type": "object",
                            "properties": {
                                "core_subject": {"type": "string"},
                                "target_audience": {"type": "string"},
                                "viewer_problem": {"type": "string"},
                                "main_benefit": {"type": "string"},
                                "proof_source": {"type": "string"},
                                "cta_goal": {"type": "string"},
                                "shoot_environment": {"type": "string"},
                            },
                        },
                        "extracted_product": {
                            "type": "object",
                            "properties": {
                                "product_category": {"type": "string"},
                                "product_name": {"type": "string"},
                                "product_url": {"type": "string"},
                                "price_point": {"type": "string"},
                                "key_features": {"type": "array", "items": {"type": "string"}},
                                "differentiator": {"type": "string"},
                                "proof_material": {"type": "string"},
                            },
                        },
                        "promotion_subject_type": {"type": "string"},
                        "promotion_subject_reason": {"type": "string"},
                        "missing_detail_axes": {"type": "array", "items": {"type": "string"}},
                        "needs_detail_form": {"type": "boolean"},
                    },
                    "required": ["field_key", "text_kind", "concreteness", "confidence"],
                },
            }
        },
        "required": ["fields"],
    }
    response = await llm_client.generate_json_structured_async(
        system_instruction=str(prompt_data.get("system_instruction", "")),
        prompt=prompt,
        schema=schema,
        route="fast",
        temperature=0.1,
        prompt_name=prompt_name,
    )
    return {
        "source": "llm",
        "fields": _normalize_direct_text_classifications(response.get("fields"), text_fields),
    }


def build_product_promotion_slot_state(
    context: dict[str, Any],
    *,
    user_intake: dict[str, Any] | None = None,
    text_classification: dict[str, Any] | None = None,
) -> dict[str, Any]:
    intake = user_intake or _build_user_intake(context)
    product_facts = dict(context.get("productFactSheet") or {})
    reference_transfer = normalize_reference_transfer_request(context)
    messages = list(context.get("messages") or [])
    slot_answers = _extract_pt1_slot_answers(messages)
    classification_slots = _extract_slots_from_text_classification(text_classification or {})
    filled_slots = {
        "core_subject": _first_text(
            slot_answers.get("core_subject"),
            classification_slots.get("core_subject"),
            product_facts.get("product_name"),
            product_facts.get("one_line_intro"),
            intake.get("core_material"),
        ),
        "target_audience": _first_text(
            slot_answers.get("target_audience"),
            classification_slots.get("target_audience"),
            product_facts.get("target_customer"),
        ),
        "hook_point": _first_text(
            slot_answers.get("hook_point"),
            slot_answers.get("viewer_problem"),
            classification_slots.get("hook_point"),
            classification_slots.get("viewer_problem"),
            product_facts.get("core_problem"),
        ),
        "story_direction": _first_text(
            slot_answers.get("story_direction"),
            slot_answers.get("benchmark_transfer_intent"),
            classification_slots.get("story_direction"),
        ),
        "core_message": _first_text(
            slot_answers.get("core_message"),
            slot_answers.get("main_benefit"),
            classification_slots.get("core_message"),
            classification_slots.get("main_benefit"),
        ),
        "viewer_problem": _first_text(
            slot_answers.get("viewer_problem"),
            slot_answers.get("hook_point"),
            classification_slots.get("viewer_problem"),
            classification_slots.get("hook_point"),
            product_facts.get("core_problem"),
        ),
        "main_benefit": _first_text(
            slot_answers.get("main_benefit"),
            slot_answers.get("core_message"),
            classification_slots.get("main_benefit"),
            classification_slots.get("core_message"),
            product_facts.get("one_line_intro"),
            _first_list_item(product_facts.get("core_benefits")),
        ),
        "target_reaction": _first_text(slot_answers.get("target_reaction")),
        "proof_source": _first_text(
            slot_answers.get("proof_source"),
            classification_slots.get("proof_source"),
            _first_list_item(product_facts.get("proof_points")),
        ),
        "cta_goal": _first_text(
            slot_answers.get("cta_goal"), classification_slots.get("cta_goal"), product_facts.get("cta_goal")
        ),
        "benchmark_transfer_intent": _first_text(
            slot_answers.get("benchmark_transfer_intent"), slot_answers.get("story_direction")
        ),
        "production_constraints": _production_constraints_value(intake, product_facts, slot_answers),
        "silent_gap_strategy": _first_text(slot_answers.get("silent_gap_strategy")),
    }
    filled_slots = {key: value for key, value in filled_slots.items() if _is_usable(value)}
    slot_status = {
        slot: _slot_quality(
            filled_slots.get(slot),
            slot=slot,
            text_classification=_classification_for_slot(text_classification or {}, slot),
        )
        for slot in PRODUCT_PROMOTION_PT1_COLLECTION_SLOTS
    }
    missing_slots = [
        slot for slot in PRODUCT_PROMOTION_PT1_COLLECTION_SLOTS if slot_status.get(slot) in {"missing", "vague"}
    ]
    blocking_slots = [
        slot
        for slot in ("core_subject", "hook_point", "story_direction", "core_message", "cta_goal")
        if slot in missing_slots
    ]
    readiness_level = _readiness_level(filled_slots, blocking_slots)
    return {
        "filled_slots": filled_slots,
        "missing_slots": missing_slots,
        "priority_slots": [slot for slot in PRODUCT_PROMOTION_PRIORITY_SLOTS if slot in missing_slots],
        "blocking_slots": blocking_slots,
        "slot_status": slot_status,
        "readiness_level": readiness_level,
        "reference_transfer": compact_reference_transfer_context(reference_transfer),
    }


def build_benchmark_compact_context(context: dict[str, Any]) -> dict[str, Any]:
    profile = dict(context.get("benchmarkProfile") or {})
    dna = dict(context.get("benchmarkDna") or {})
    raw = dict(context.get("analysisRawPayload") or {})
    tabs = dict(raw.get("normalized_analysis_tabs") or {})
    hook = dict(tabs.get("hook") or {})
    structure = dict(tabs.get("structure") or {})
    evidence = dict(raw.get("analysis_evidence_summary") or {})
    deep_dive = dict(raw.get("deep_dive_analysis") or {})
    reference_axis_observations = _build_reference_axis_observations(
        profile=profile,
        dna=dna,
        raw=raw,
        tabs=tabs,
        evidence=evidence,
        deep_dive=deep_dive,
    )
    observations_by_axis = {
        str(item.get("axis") or ""): str(item.get("insight") or "").strip()
        for item in reference_axis_observations
        if isinstance(item, dict)
    }
    hook_pattern = _first_text(
        observations_by_axis.get("hook"),
        profile.get("hook_summary"),
        dna.get("hook_model"),
        hook.get("headline"),
        evidence.get("hook_summary"),
        "초반에 문제나 선택 기준을 빠르게 고정하는 훅",
    )
    story_pattern = _first_text(
        observations_by_axis.get("story"),
        profile.get("structure_summary"),
        structure.get("overview"),
        evidence.get("summary_lines"),
        "문제 제기 -> 근거/데모 -> 행동 유도",
    )
    cta_pattern = _first_text(
        observations_by_axis.get("cta"),
        profile.get("cta_summary"),
        dna.get("cta_model"),
        evidence.get("cta_summary"),
        deep_dive.get("cta_summary"),
        "마지막에 댓글, 저장, 구매, 문의 같은 다음 행동을 분명히 유도함",
    )
    emotion_pattern = _first_text(
        observations_by_axis.get("reaction"),
        profile.get("emotion_summary"),
        dna.get("emotion_model"),
        evidence.get("focus_points"),
        deep_dive.get("trend_overlay"),
        "공감, 신뢰, 구매 욕구, 댓글 반응 중 하나를 선명하게 만들도록 설계됨",
    )
    retention_pattern = _first_text(
        profile.get("retention_summary"),
        dna.get("retention_model"),
        deep_dive.get("final_deep_dive"),
        "초반 훅 이후 문제와 근거를 이어 붙여 끝까지 보게 만듦",
    )
    proof_pattern = _first_text(
        observations_by_axis.get("proof"),
        profile.get("proof_summary"),
        dna.get("proof_model"),
        evidence.get("proof_summary"),
        "주장만 하지 않고 화면, 사례, 수치, 전후 비교로 신뢰를 만듦",
    )
    message_pattern = _first_text(
        observations_by_axis.get("message"),
        proof_pattern,
        "영상이 끝난 뒤 하나의 제품 인식이나 변화 메시지를 남김",
    )
    return {
        "hook_pattern": hook_pattern,
        "story_pattern": story_pattern,
        "cta_pattern": cta_pattern,
        "emotion_pattern": emotion_pattern,
        "retention_pattern": retention_pattern,
        "proof_pattern": proof_pattern,
        "message_pattern": message_pattern,
        "editing_pattern": _first_text(
            profile.get("editing_summary"),
            raw.get("edit_pace"),
            "짧은 컷과 핵심 자막을 반복하는 빠른 편집",
        ),
        "viral_reason": _first_text(
            profile.get("viral_reason"),
            deep_dive.get("final_deep_dive"),
            "기존 선택을 재해석해 시청자가 저장하거나 비교하게 만듦",
        ),
        "transferable_points": _normalize_string_list(
            [
                dna.get("hook_model"),
                "문제 지적형 훅",
                "근거/데모 중심 전개",
                "명확한 행동 추천",
            ]
        ),
        "avoid_points": [
            "레퍼런스의 문구를 그대로 복제하지 않기",
            "원본 카테고리 고유 표현을 사용자 상품에 억지로 붙이지 않기",
        ],
        "reference_style_keywords": _normalize_string_list(
            [
                profile.get("tone_keyword"),
                "빠른 자막",
                "문제 제기",
                "추천형 결말",
            ]
        ),
        "reference_question_seed": _build_reference_question_seed(
            hook_pattern=hook_pattern,
            story_pattern=story_pattern,
            cta_pattern=cta_pattern,
            emotion_pattern=emotion_pattern,
            message_pattern=message_pattern,
            proof_pattern=proof_pattern,
        ),
        "reference_axis_observations": reference_axis_observations,
    }


def _build_reference_axis_observations(
    *,
    profile: dict[str, Any],
    dna: dict[str, Any],
    raw: dict[str, Any],
    tabs: dict[str, Any],
    evidence: dict[str, Any],
    deep_dive: dict[str, Any],
) -> list[dict[str, str]]:
    intrinsic = dict(deep_dive.get("intrinsic_analysis") or {})
    scene_visuals = _scene_visual_highlights(raw)
    hook_scene = _first_text(scene_visuals.get("hook"), scene_visuals.get("first"))
    proof_scene = _first_text(scene_visuals.get("demo"), scene_visuals.get("proof"))
    cta_scene = _first_text(scene_visuals.get("cta"), scene_visuals.get("last"))
    structure = dict(tabs.get("structure") or {})
    source = dict(tabs.get("source") or {})
    metadata = dict(source.get("metadata") or {})
    metadata_description = metadata.get("description")
    description = _compact_reference_sentence(metadata_description, limit=160)

    hook = _first_text(
        _compact_reference_sentence(intrinsic.get("hook_breakdown"), limit=180),
        _compact_reference_sentence(evidence.get("hook_summary"), limit=150),
        hook_scene,
        profile.get("hook_summary"),
        dna.get("hook_model"),
    )
    story = _first_text(
        _compact_reference_sentence(intrinsic.get("plot_breakdown"), limit=180),
        _compact_reference_sentence(structure.get("overview"), limit=150),
        _join_strings(profile.get("persuasion_structure")),
        dna.get("story_arc"),
    )
    message = _first_text(
        _compact_reference_sentence(intrinsic.get("viral_point_breakdown"), limit=180),
        _compact_reference_sentence(description, limit=150),
        _compact_reference_sentence(evidence.get("headline"), limit=150),
    )
    reaction = _first_text(
        _compact_reference_sentence(evidence.get("focus_points"), limit=160),
        _compact_reference_sentence(intrinsic.get("viral_point_breakdown"), limit=170),
        _compact_reference_sentence(intrinsic.get("target_audience_profile"), limit=160),
        _join_strings(intrinsic.get("target_audience_keywords")),
        profile.get("target_audience_guess"),
    )
    proof = _first_text(
        proof_scene,
        _compact_reference_sentence(intrinsic.get("editing_breakdown"), limit=170),
        _compact_reference_sentence(evidence.get("proof_summary"), limit=150),
        dna.get("proof_style"),
    )
    cta = _first_text(
        _compact_reference_sentence(evidence.get("cta_summary"), limit=150),
        _compact_reference_sentence(description, limit=150),
        cta_scene,
        dna.get("cta_style"),
    )
    items = [
        ("hook", hook, "초반 정지 훅"),
        ("story", story, "전개 구조"),
        ("message", message, "남길 인식"),
        ("reaction", reaction, "유도 반응"),
        ("proof", proof, "보여줄 증명 장면"),
        ("cta", cta, "마무리 행동"),
    ]
    return [
        {"axis": axis, "label": label, "insight": insight}
        for axis, insight, label in items
        if insight
    ]


def _scene_visual_highlights(raw: dict[str, Any]) -> dict[str, str]:
    local_vlm = dict(raw.get("local_vlm_payload") or {})
    summaries = [
        item
        for item in local_vlm.get("sceneVisualSummaries") or []
        if isinstance(item, dict)
    ]
    highlights: dict[str, str] = {}
    if not summaries:
        return highlights
    sorted_summaries = sorted(
        summaries,
        key=lambda item: _safe_float(item.get("sceneNumber"), default=9999.0),
    )
    highlights["first"] = _scene_summary_sentence(sorted_summaries[0])
    highlights["last"] = _scene_summary_sentence(sorted_summaries[-1])
    return highlights


def _scene_summary_sentence(item: dict[str, Any]) -> str:
    summary = _compact_reference_sentence(item.get("summary"), limit=130)
    evidence_items = _normalize_string_list(item.get("evidence"))[:2]
    evidence_text = _compact_reference_sentence(" / ".join(evidence_items), limit=110)
    if summary and evidence_text:
        return f"{summary} 화면 근거: {evidence_text}"
    return summary or evidence_text


def _compact_reference_sentence(value: Any, *, limit: int = 180) -> str:
    text = _first_text(value)
    if not text:
        return ""
    text = " ".join(text.replace("\n", " ").split())
    if len(text) <= limit:
        return text
    for separator in (". ", "다. ", "요. ", "! ", "? "):
        index = text.find(separator)
        if 20 <= index <= limit:
            return text[: index + len(separator)].strip()
    return f"{text[:limit].rstrip()}..."


def _build_reference_question_seed(
    *,
    hook_pattern: str,
    story_pattern: str,
    cta_pattern: str,
    emotion_pattern: str,
    message_pattern: str,
    proof_pattern: str,
) -> list[dict[str, str]]:
    return [
        {
            "axis": "hook",
            "insight": hook_pattern,
            "product_promotion_application": "홍보 대상 경험 후 가장 먼저 보여줄 변화, 장점, 문제 상황을 묻는다.",
        },
        {
            "axis": "story",
            "insight": story_pattern,
            "product_promotion_application": "결과 먼저, 문제 후 해결, 근거 중심 중 어떤 전개가 맞는지 묻는다.",
        },
        {
            "axis": "message",
            "insight": message_pattern,
            "product_promotion_application": "영상이 끝난 뒤 홍보 대상에 대해 남길 핵심 인식을 묻는다.",
        },
        {
            "axis": "reaction",
            "insight": emotion_pattern,
            "product_promotion_application": "구매/방문/저장 욕구, 신뢰, 공감, 댓글 반응 중 원하는 반응을 묻는다.",
        },
        {
            "axis": "proof",
            "insight": proof_pattern,
            "product_promotion_application": "사용 장면, 전후 비교, 후기/수치처럼 실제로 보여줄 수 있는 증명 소재를 묻는다.",
        },
        {
            "axis": "cta",
            "insight": cta_pattern,
            "product_promotion_application": "상세페이지, 구매, 방문, 문의, 댓글, 저장, 팔로우 등 마지막 행동을 묻는다.",
        },
    ]


async def _generate_llm_questions(
    *,
    user_intake: dict[str, Any],
    slot_state: dict[str, Any],
    benchmark_compact: dict[str, Any],
    category_context: dict[str, Any],
) -> list[dict[str, Any]]:
    prompt_name = resolve_category_prompt_name(
        category_context["category"],
        "pt1_fast_question",
        raw_variant=category_context["variant"],
    )
    prompt_data = llm_client.load_prompt(prompt_name)
    prompt = str(prompt_data.get("prompt_template", "")).format(
        profile_dump=_json_dump(category_context["profile"]),
        user_intake_dump=_json_dump(user_intake),
        slot_state_dump=_json_dump(slot_state),
        target_slots_dump=_json_dump(slot_state.get("target_slots") or []),
        benchmark_compact_dump=_json_dump(benchmark_compact),
    )
    response = await llm_client.generate_json_structured_async(
        system_instruction=str(prompt_data.get("system_instruction", "")),
        prompt=prompt,
        schema=_pt1_question_response_schema(),
        route="fast",
        temperature=0.35,
        prompt_name=prompt_name,
    )
    return list(response.get("questions") or [])


async def _repair_missing_llm_questions(
    *,
    user_intake: dict[str, Any],
    slot_state: dict[str, Any],
    benchmark_compact: dict[str, Any],
    category_context: dict[str, Any],
    missing_target_slots: list[str],
    generated_slots: list[str],
) -> list[dict[str, Any]]:
    prompt_name = resolve_category_prompt_name(
        category_context["category"],
        "pt1_missing_slot_repair",
        raw_variant=category_context["variant"],
    )
    prompt_data = llm_client.load_prompt(prompt_name)
    prompt = str(prompt_data.get("prompt_template", "")).format(
        profile_dump=_json_dump(category_context["profile"]),
        missing_target_slots_dump=_json_dump(missing_target_slots),
        generated_slots_dump=_json_dump(generated_slots),
        user_intake_dump=_json_dump(user_intake),
        slot_state_dump=_json_dump(slot_state),
        benchmark_compact_dump=_json_dump(benchmark_compact),
    )
    response = await llm_client.generate_json_structured_async(
        system_instruction=str(prompt_data.get("system_instruction", "")),
        prompt=prompt,
        schema=_pt1_question_response_schema(),
        route="fast",
        temperature=0.2,
        prompt_name=prompt_name,
    )
    return list(response.get("questions") or [])


def _pt1_question_response_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "questions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "question_id": {"type": "string"},
                        "slot_key": {"type": "string"},
                        "title": {"type": "string"},
                        "question": {"type": "string"},
                        "reference_insight": {"type": "string"},
                        "question_axis": {"type": "string"},
                        "reference_application": {"type": "string"},
                        "reason_why_asked": {"type": "string"},
                        "response_type": {"type": "string"},
                        "custom_placeholder": {"type": "string"},
                        "options": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "id": {"type": "string"},
                                    "label": {"type": "string"},
                                    "value": {"type": "string"},
                                },
                                "required": ["label", "value"],
                            },
                        },
                        "allow_custom": {"type": "boolean"},
                        "submit_label": {"type": "string"},
                        "fields": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "field_key": {"type": "string"},
                                    "label": {"type": "string"},
                                    "required": {"type": "boolean"},
                                    "placeholder": {"type": "string"},
                                    "input_type": {"type": "string"},
                                    "value": {"type": "string"},
                                },
                                "required": ["field_key", "label"],
                            },
                        },
                    },
                    "required": ["question_id", "slot_key", "title", "question"],
                },
            }
        },
        "required": ["questions"],
    }


def _positive_float(value: Any, fallback: float) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return fallback
    return numeric if numeric > 0 else fallback


def _target_question_slots(slot_state: dict[str, Any]) -> list[str]:
    priority = [slot for slot in slot_state.get("priority_slots", []) if slot in PRODUCT_PROMOTION_PRIORITY_SLOTS]
    if priority:
        return priority
    missing = [
        slot
        for slot in PRODUCT_PROMOTION_PT1_COLLECTION_SLOTS
        if slot in set(slot_state.get("missing_slots", []))
    ]
    return missing


def _questions_from_readiness_next_question(
    planning_readiness: dict[str, Any],
    *,
    allowed_slots: set[str],
) -> list[dict[str, Any]]:
    raw_question = planning_readiness.get("next_question") or planning_readiness.get("nextQuestion")
    if not isinstance(raw_question, dict):
        return []
    readiness_slot = str(
        raw_question.get("slot")
        or raw_question.get("slot_key")
        or raw_question.get("slotKey")
        or planning_readiness.get("highest_value_question_slot")
        or planning_readiness.get("highestValueQuestionSlot")
        or ""
    ).strip()
    pt1_slot = _pt1_slot_for_readiness_slot(readiness_slot)
    if not pt1_slot or pt1_slot not in allowed_slots:
        return []
    normalized_source = dict(raw_question)
    normalized_source["slot_key"] = pt1_slot
    normalized_source["slotKey"] = pt1_slot
    normalized_source.setdefault("question_axis", PRODUCT_PROMOTION_SLOT_AXIS_MAP.get(pt1_slot, ""))
    normalized_source.setdefault("questionAxis", PRODUCT_PROMOTION_SLOT_AXIS_MAP.get(pt1_slot, ""))
    normalized_source.setdefault("response_type", "single_select_with_custom")
    normalized_source.setdefault("allow_custom", True)
    normalized_source.setdefault("source", "llm_readiness")
    return _normalize_questions([normalized_source], allowed_slots={pt1_slot})


def _deterministic_pt1_fallback_questions(
    slots: list[str],
    *,
    user_intake: dict[str, Any],
    benchmark_compact: dict[str, Any],
    category_context: dict[str, Any],
    start_priority: int,
) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    seen: set[str] = set()
    for offset, slot in enumerate(slots):
        normalized_slot = str(slot or "").strip()
        if normalized_slot not in PRODUCT_PROMOTION_PT1_COLLECTION_SLOTS or normalized_slot in seen:
            continue
        seen.add(normalized_slot)
        questions.append(
            _deterministic_pt1_fallback_question(
                normalized_slot,
                user_intake=user_intake,
                benchmark_compact=benchmark_compact,
                category_context=category_context,
                priority=start_priority + offset,
            )
        )
    return questions


def _deterministic_pt1_fallback_question(
    slot: str,
    *,
    user_intake: dict[str, Any],
    benchmark_compact: dict[str, Any],
    category_context: dict[str, Any],
    priority: int,
) -> dict[str, Any]:
    axis = PRODUCT_PROMOTION_SLOT_AXIS_MAP.get(slot, "")
    title = PRODUCT_PROMOTION_SLOT_RULES_TITLE(slot)
    subject = _first_text(
        user_intake.get("core_material"),
        dict(category_context or {}).get("label"),
        "이번 영상",
    )
    hook_hint = _first_text(
        benchmark_compact.get("hook_pattern"),
        benchmark_compact.get("hook_model"),
        benchmark_compact.get("profile_summary"),
        "레퍼런스의 성공 구조",
    )
    single_select_defaults = _deterministic_pt1_single_select_defaults(slot, subject=subject)
    base = {
        "questionId": f"q_{slot}",
        "slotKey": slot,
        "questionAxis": axis,
        "title": title,
        "question": _deterministic_pt1_question_text(slot, subject=subject),
        "referenceInsight": f"{hook_hint}를 새 콘텐츠에 적용하려면 {title}을 먼저 확정해야 합니다.",
        "referenceApplication": "레퍼런스의 흐름은 참고하되, 사용자의 주제와 촬영 조건에 맞게 다시 설계합니다.",
        "reasonWhyAsked": "이 답변은 PT.1 이후 기획안, 장면 구성, 촬영 가이드의 기준값으로 사용됩니다.",
        "responseType": "single_select_with_custom",
        "fields": [],
        "options": single_select_defaults,
        "allowCustom": True,
        "customPlaceholder": "직접 답변을 입력해 주세요.",
        "submitLabel": "입력 반영",
        "required": True,
        "priority": priority,
        "source": "deterministic_pt1_fallback",
    }
    if slot == "core_subject":
        base["responseType"] = "form"
        base["fields"] = [
            {"fieldKey": "product_name", "label": "홍보 대상", "required": True, "inputType": "text", "value": subject},
            {"fieldKey": "target_customer", "label": "주요 타겟", "required": False, "inputType": "text", "value": ""},
            {"fieldKey": "proof_material", "label": "보여줄 근거/장면", "required": False, "inputType": "text", "value": ""},
        ]
        base["options"] = []
        base["allowCustom"] = False
    return base


def _deterministic_pt1_question_text(slot: str, *, subject: str) -> str:
    return {
        "core_subject": f"{subject}를 기획에 바로 쓸 수 있게 핵심 정보와 보여줄 수 있는 근거를 적어 주세요.",
        "target_audience": f"{subject} 영상을 가장 먼저 설득해야 할 시청자는 누구인가요?",
        "hook_point": f"{subject} 영상의 첫 3초에서 어떤 문제나 장면으로 시선을 잡을까요?",
        "story_direction": f"레퍼런스의 흐름을 참고해 {subject} 영상은 어떤 순서로 전개할까요?",
        "core_message": f"{subject} 영상에서 시청자가 반드시 기억해야 할 핵심 메시지는 무엇인가요?",
        "target_reaction": f"{subject} 영상을 본 시청자가 어떤 반응을 하길 원하나요?",
        "cta_goal": f"{subject} 영상 마지막에는 어떤 행동을 유도할까요?",
        "proof_source": f"{subject}의 메시지를 믿게 만들기 위해 어떤 장면, 자료, 비교, 후기를 보여줄 수 있나요?",
        "production_constraints": f"{subject} 영상을 촬영할 때 반드시 고려해야 할 장소, 인물, 장비, 시간 제약은 무엇인가요?",
        "viewer_problem": f"{subject} 영상에서 먼저 건드릴 시청자의 문제나 욕구는 무엇인가요?",
        "main_benefit": f"{subject}가 시청자에게 주는 가장 큰 장점은 무엇인가요?",
        "benchmark_transfer_intent": f"레퍼런스 영상에서 어떤 구조나 표현 방식을 {subject}에 적용하고 싶나요?",
    }.get(slot, f"{PRODUCT_PROMOTION_SLOT_RULES_TITLE(slot)}에 대해 어떤 방향이 가장 적합한가요?")


def _deterministic_pt1_single_select_defaults(slot: str, *, subject: str) -> list[dict[str, str]]:
    options_by_slot = {
        "target_audience": [
            ("a", "문제를 이미 느끼는 사람", "이미 같은 불편이나 니즈를 가진 시청자"),
            ("b", "비교하고 있는 사람", "비슷한 선택지 사이에서 고민하는 시청자"),
            ("c", "처음 알게 될 사람", "아직 문제를 명확히 인식하지 못한 시청자"),
        ],
        "hook_point": [
            ("a", "문제 제기", "시청자의 불편을 먼저 보여준다"),
            ("b", "결과 선공개", "완성 결과나 변화 후 모습을 먼저 보여준다"),
            ("c", "의외성", "예상과 다른 장면이나 문장으로 시작한다"),
        ],
        "story_direction": [
            ("a", "문제에서 해결로", "문제를 보여준 뒤 해결 흐름으로 전개한다"),
            ("b", "결과에서 과정으로", "좋은 결과를 먼저 보여주고 이유를 설명한다"),
            ("c", "비교 중심", "전후나 선택지 비교로 설득한다"),
        ],
        "core_message": [
            ("a", "쉽고 빠르다", f"{subject}를 쉽고 빠르게 이해하거나 사용할 수 있다는 메시지"),
            ("b", "확실한 차이가 있다", f"{subject}만의 차별점이 분명하다는 메시지"),
            ("c", "지금 바로 필요하다", f"{subject}가 현재 상황에 바로 도움이 된다는 메시지"),
        ],
        "target_reaction": [
            ("a", "공감", "내 이야기 같다고 느끼게 한다"),
            ("b", "신뢰", "근거가 충분하다고 느끼게 한다"),
            ("c", "시도 욕구", "직접 확인하거나 따라 해보고 싶게 한다"),
        ],
        "cta_goal": [
            ("a", "저장", "나중에 다시 보도록 저장을 유도한다"),
            ("b", "댓글", "질문이나 경험을 댓글로 남기게 한다"),
            ("c", "링크 이동", "프로필 링크나 상세 페이지로 이동하게 한다"),
        ],
        "proof_source": [
            ("a", "실제 사용 장면", "직접 사용하는 화면으로 메시지를 증명한다"),
            ("b", "전후 비교", "변화 전후를 비교해 차이를 보여준다"),
            ("c", "자료 또는 후기", "수치, 후기, 캡처 등 외부 근거를 보여준다"),
        ],
        "production_constraints": [
            ("a", "실내 촬영", "실내에서 촬영 가능한 장면으로 구성한다"),
            ("b", "얼굴 미노출", "얼굴 없이 손, 화면, 사물 중심으로 촬영한다"),
            ("c", "짧은 촬영", "짧은 시간 안에 찍을 수 있는 컷만 사용한다"),
        ],
        "viewer_problem": [
            ("a", "시간 부족", "시간이 부족한 상황을 먼저 건드린다"),
            ("b", "선택 어려움", "무엇을 고를지 모르는 문제를 건드린다"),
            ("c", "신뢰 부족", "믿을 만한 근거가 부족한 문제를 건드린다"),
        ],
        "main_benefit": [
            ("a", "시간 절약", "더 빠르게 해결할 수 있다는 장점"),
            ("b", "선택 확신", "결정하기 쉬워진다는 장점"),
            ("c", "실행 편의", "바로 따라 하거나 사용할 수 있다는 장점"),
        ],
        "benchmark_transfer_intent": [
            ("a", "흐름 참고", "레퍼런스의 전개 순서를 참고한다"),
            ("b", "톤 참고", "레퍼런스의 말투나 분위기를 참고한다"),
            ("c", "장면 구조 참고", "레퍼런스의 장면 배치를 참고한다"),
        ],
    }
    return [
        {"optionId": option_id, "label": label, "value": value}
        for option_id, label, value in options_by_slot.get(
            slot,
            [
                ("a", "명확하게", "가장 직관적인 방향으로 답변한다"),
                ("b", "구체적으로", "실제 장면과 근거를 포함해 답변한다"),
                ("c", "자유롭게", "직접 원하는 방향을 입력한다"),
            ],
        )
    ]


def _pt1_slot_for_readiness_slot(slot: str) -> str:
    normalized = str(slot or "").strip()
    mapped = _READINESS_TO_PT1_SLOT_MAP.get(normalized, normalized)
    return mapped if mapped in PRODUCT_PROMOTION_PT1_COLLECTION_SLOTS else ""


def _hydrate_question_field_defaults(
    questions: list[dict[str, Any]], text_classification: dict[str, Any]
) -> list[dict[str, Any]]:
    defaults = _product_field_defaults_from_classification(text_classification)
    if not defaults:
        return questions
    hydrated: list[dict[str, Any]] = []
    for question in questions:
        item = dict(question)
        if item.get("slotKey") != "core_subject" or str(item.get("responseType") or "").lower() != "form":
            hydrated.append(item)
            continue
        fields = []
        for field in item.get("fields") or []:
            field_item = dict(field)
            field_key = str(field_item.get("fieldKey") or field_item.get("field_key") or "").strip()
            if field_key in defaults and not _first_text(field_item.get("value")):
                field_item["value"] = defaults[field_key]
            fields.append(field_item)
        item["fields"] = fields
        item["prefilledFields"] = defaults
        hydrated.append(item)
    return hydrated


def _append_silent_gap_strategy_question(
    questions: list[dict[str, Any]],
    *,
    slot_state: dict[str, Any],
    reference_transfer: dict[str, Any],
) -> list[dict[str, Any]]:
    filled_slots = dict(slot_state.get("filled_slots") or {})
    if filled_slots.get("reference_usage_mode") != REFERENCE_USAGE_STRUCTURE_TRANSFER:
        return questions
    if not list(reference_transfer.get("silent_gap_beats") or []):
        return questions
    if _first_text(filled_slots.get("silent_gap_strategy")):
        return questions
    if any(str(question.get("slotKey") or question.get("slot_key") or "") == "silent_gap_strategy" for question in questions):
        return questions
    gap_count = len(list(reference_transfer.get("silent_gap_beats") or []))
    return [
        *questions,
        {
            "questionId": "q_silent_gap_strategy",
            "slotKey": "silent_gap_strategy",
            "questionAxis": "story",
            "title": "무음 구간 활용 방식",
            "question": "레퍼런스의 말 없는 전환 구간을 새 영상에서는 어떻게 살릴까요?",
            "referenceInsight": f"레퍼런스에서 1.5초 이상 비는 무음/전환 구간이 {gap_count}개 감지되었습니다.",
            "referenceApplication": "구조 전이 모드에서는 이 구간을 대사로 채우지 않고 의도적인 전환 beat로 설계해야 합니다.",
            "reasonWhyAsked": "무음 구간을 보존할지, 자막/효과음 중심으로 바꿀지에 따라 generation scene과 narration이 달라집니다.",
            "responseType": "single_select_with_custom",
            "fields": [],
            "options": [
                {
                    "optionId": "preserve_silent_pause",
                    "label": "무음 호흡 유지",
                    "value": "레퍼런스처럼 말 없는 전환 호흡을 유지하고 화면/효과음으로 의미를 전달합니다.",
                },
                {
                    "optionId": "subtitle_only_bridge",
                    "label": "자막 전환",
                    "value": "나레이션은 넣지 않고 짧은 자막으로만 전환 의미를 보강합니다.",
                },
                {
                    "optionId": "voiceover_bridge",
                    "label": "짧은 멘트 추가",
                    "value": "무음 대신 한 문장 이하의 짧은 나레이션으로 전환을 설명합니다.",
                },
            ],
            "allowCustom": True,
            "customPlaceholder": "예: 첫 무음은 화면만, 두 번째 무음은 효과음으로 처리",
            "submitLabel": "입력 반영",
            "required": True,
            "priority": len(questions) + 1,
            "source": "deterministic_reference_transfer",
        },
    ]


def _product_field_defaults_from_classification(text_classification: dict[str, Any]) -> dict[str, str]:
    defaults: dict[str, str] = {}
    for item in text_classification.get("fields") or []:
        if not isinstance(item, dict):
            continue
        product = dict(item.get("extractedProduct") or {})
        mapping = {
            "product_name": product.get("product_name"),
            "product_url": product.get("product_url"),
            "price_point": product.get("price_point"),
            "key_features": _join_strings(product.get("key_features")),
            "differentiator": product.get("differentiator"),
            "proof_material": product.get("proof_material"),
        }
        for key, value in mapping.items():
            text = _first_text(value)
            if text and key not in defaults:
                defaults[key] = text
    return defaults


def _collect_direct_text_fields(context: dict[str, Any]) -> list[dict[str, Any]]:
    fields: list[dict[str, Any]] = []
    intake_context = dict(context.get("intakeContext") or {})
    fixed_inputs = dict(intake_context.get("fixed_inputs") or {})
    product_facts = dict(context.get("productFactSheet") or {})
    candidates = [
        (
            "intake.core_material",
            "intake",
            fixed_inputs.get("core_material")
            or product_facts.get("core_material")
            or product_facts.get("one_line_intro"),
        ),
        (
            "intake.shoot_environment",
            "intake",
            fixed_inputs.get("shoot_environment") or product_facts.get("shoot_environment"),
        ),
        ("intake.raw_input_summary", "intake", intake_context.get("raw_input_summary")),
    ]
    for field_key, source, value in candidates:
        text = _first_text(value)
        if text:
            fields.append({"field_key": field_key, "source": source, "text": text})
    for index, message in enumerate(context.get("messages") or [], start=1):
        payload = dict(message.get("payload") or {})
        if str(message.get("message_type") or message.get("messageType") or "").strip() != "slot_answer":
            continue
        if str(payload.get("answer_source") or "").strip() != "planning_pt1":
            continue
        slot_key = str(payload.get("slot_key") or payload.get("slotKey") or payload.get("question_id") or "").strip()
        for key in (
            "custom_value",
            "customValue",
            "selected_option_value",
            "selectedOptionValue",
            "selected_option_label",
            "selectedOptionLabel",
        ):
            text = _first_text(payload.get(key))
            if text:
                fields.append(
                    {
                        "field_key": f"slot_answer.{index}.{slot_key}.{key}",
                        "source": "pt1_slot_answer",
                        "slot_key": slot_key,
                        "text": text,
                    }
                )
                break
        field_values = payload.get("field_values") or payload.get("fieldValues")
        if isinstance(field_values, dict):
            for field_key, value in field_values.items():
                text = _first_text(value)
                if text:
                    fields.append(
                        {
                            "field_key": f"slot_answer.{index}.{slot_key}.{field_key}",
                            "source": "pt1_form_field",
                            "slot_key": slot_key,
                            "form_field_key": field_key,
                            "text": text,
                        }
                    )
    seen: set[tuple[str, str]] = set()
    deduped: list[dict[str, Any]] = []
    for field in fields:
        key = (str(field.get("field_key")), str(field.get("text")))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(field)
    return deduped[:16]

def _normalize_direct_text_classifications(raw_items: Any, text_fields: list[dict[str, Any]]) -> list[dict[str, Any]]:
    raw_by_key = {
        str(item.get("field_key") or item.get("fieldKey") or ""): item
        for item in raw_items or []
        if isinstance(item, dict)
    }
    normalized = []
    for field in text_fields:
        field_key = str(field.get("field_key") or "")
        raw = dict(raw_by_key.get(field_key) or {})
        text = str(field.get("text") or "").strip()
        mapped_slots = raw.get("mapped_slots") or raw.get("mappedSlots") or {}
        extracted_product = raw.get("extracted_product") or raw.get("extractedProduct") or {}
        cleaned_extracted_product = _clean_product_extraction(extracted_product)
        needs_detail_form = raw.get("needs_detail_form", raw.get("needsDetailForm", False)) is True
        normalized.append(
            {
                "fieldKey": field_key,
                "source": str(raw.get("source") or field.get("source") or "").strip(),
                "slotKey": str(field.get("slot_key") or "").strip(),
                "formFieldKey": str(field.get("form_field_key") or "").strip(),
                "rawText": text,
                "textKind": str(raw.get("text_kind") or raw.get("textKind") or "unclassified_text").strip(),
                "concreteness": str(raw.get("concreteness") or "partial").strip(),
                "confidence": _safe_float(raw.get("confidence"), default=0.0),
                "mappedSlots": _clean_text_map(mapped_slots),
                "extractedProduct": cleaned_extracted_product,
                "promotionSubjectType": _normalize_promotion_subject_type(
                    raw.get("promotion_subject_type") or raw.get("promotionSubjectType")
                ),
                "promotionSubjectReason": _first_text(
                    raw.get("promotion_subject_reason") or raw.get("promotionSubjectReason")
                ),
                "missingDetailAxes": _normalize_string_list(
                    raw.get("missing_detail_axes") or raw.get("missingDetailAxes") or []
                )[:8],
                "needsDetailForm": needs_detail_form,
            }
        )
    return normalized


def _normalize_questions(raw_questions: Any, *, allowed_slots: set[str]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    seen_slots: set[str] = set()
    for index, raw in enumerate(raw_questions or [], start=1):
        if not isinstance(raw, dict):
            continue
        slot = str(raw.get("slot_key") or raw.get("slotKey") or "").strip()
        if slot not in allowed_slots or slot in seen_slots:
            continue
        question = str(raw.get("question") or raw.get("title") or "").strip()
        title = str(raw.get("title") or question or PRODUCT_PROMOTION_SLOT_RULES_TITLE(slot)).strip()
        response_type = (
            str(
                raw.get("response_type")
                or raw.get("responseType")
                or raw.get("question_type")
                or raw.get("questionType")
                or ""
            )
            .strip()
            .lower()
        )
        fields = _normalize_form_fields(raw.get("fields"))
        options = _normalize_options(raw.get("options"))
        if slot == "core_subject" and (response_type in {"form", "multi_field_form"} or fields):
            response_type = "form"
        else:
            response_type = "single_select_with_custom"
        if len(question) < 8:
            continue
        if response_type == "form" and not fields:
            continue
        if response_type != "form" and len(options) < 2:
            continue
        seen_slots.add(slot)
        normalized.append(
            {
                "questionId": str(raw.get("question_id") or raw.get("questionId") or f"q_{slot}").strip(),
                "slotKey": slot,
                "questionAxis": _normalize_question_axis(
                    raw.get("question_axis") or raw.get("questionAxis") or PRODUCT_PROMOTION_SLOT_AXIS_MAP.get(slot)
                ),
                "title": title,
                "question": question,
                "referenceInsight": str(raw.get("reference_insight") or raw.get("referenceInsight") or "").strip(),
                "referenceApplication": str(
                    raw.get("reference_application") or raw.get("referenceApplication") or ""
                ).strip(),
                "reasonWhyAsked": str(raw.get("reason_why_asked") or raw.get("reasonWhyAsked") or "").strip(),
                "responseType": response_type,
                "fields": fields,
                "options": options,
                "allowCustom": False
                if response_type == "form"
                else raw.get("allow_custom", raw.get("allowCustom", True)) is not False,
                "customPlaceholder": str(
                    raw.get("custom_placeholder") or raw.get("customPlaceholder") or "직접 답변을 입력해 주세요."
                ).strip(),
                "submitLabel": str(raw.get("submit_label") or raw.get("submitLabel") or "입력 반영").strip(),
                "required": raw.get("required", True) is not False,
                "priority": index,
                "source": "llm",
            }
        )
    return normalized


def _normalize_question_axis(value: Any) -> str:
    axis = str(value or "").strip()
    return axis if axis in PRODUCT_PROMOTION_REFERENCE_AXES else ""


def PRODUCT_PROMOTION_SLOT_RULES_TITLE(slot: str) -> str:
    return {
        "core_subject": "홍보 대상 구체화",
        "target_audience": "타겟 시청자",
        "hook_point": "후킹 소재",
        "story_direction": "스토리 구조",
        "core_message": "핵심 메시지",
        "viewer_problem": "시청자 문제",
        "main_benefit": "핵심 장점",
        "target_reaction": "시청자 반응",
        "cta_goal": "CTA 목표",
        "benchmark_transfer_intent": "레퍼런스 적용 방식",
        "proof_source": "보여줄 증명 장면",
    }.get(slot, slot)


def _normalize_options(raw_options: Any) -> list[dict[str, str]]:
    options: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_options or [], start=1):
        if isinstance(raw, dict):
            label = str(raw.get("label") or raw.get("title") or raw.get("value") or "").strip()
            value = str(raw.get("value") or label).strip()
            option_id = str(
                raw.get("id") or raw.get("option_id") or raw.get("optionId") or chr(96 + min(index, 26))
            ).strip()
        else:
            label = str(raw or "").strip()
            value = label
            option_id = chr(96 + min(index, 26))
        if not label or label in seen:
            continue
        seen.add(label)
        options.append({"optionId": option_id, "label": label, "value": value or label})
    return options[:5]


def _normalize_form_fields(raw_fields: Any) -> list[dict[str, Any]]:
    fields: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in raw_fields or []:
        if not isinstance(raw, dict):
            continue
        field_key = str(raw.get("field_key") or raw.get("fieldKey") or raw.get("key") or "").strip()
        label = str(raw.get("label") or raw.get("title") or field_key).strip()
        if not field_key or not label or field_key in seen:
            continue
        seen.add(field_key)
        input_type = str(raw.get("input_type") or raw.get("inputType") or "text").strip().lower()
        if input_type not in {"text", "textarea", "url", "number"}:
            input_type = "text"
        fields.append(
            {
                "fieldKey": field_key,
                "label": label,
                "required": raw.get("required", False) is True,
                "placeholder": str(raw.get("placeholder") or "").strip(),
                "inputType": input_type,
                "value": str(raw.get("value") or "").strip(),
            }
        )
    return fields[:8]


def _build_user_intake(context: dict[str, Any]) -> dict[str, Any]:
    intake_context = dict(context.get("intakeContext") or {})
    product_facts = dict(context.get("productFactSheet") or {})
    fixed_inputs = dict(intake_context.get("fixed_inputs") or {})
    return {
        "core_material": _first_text(
            product_facts.get("core_material"), fixed_inputs.get("core_material"), product_facts.get("one_line_intro")
        ),
        "shoot_planned": product_facts.get("shoot_planned")
            if product_facts.get("shoot_planned") is not None
            else fixed_inputs.get("shoot_planned"),
        "face_exposure_plan": _first_text(
            product_facts.get("face_exposure_plan"), fixed_inputs.get("face_exposure_plan")
        ),
        "target_duration_sec": product_facts.get("target_duration_sec") or fixed_inputs.get("target_duration_sec"),
        "shoot_environment": _first_text(product_facts.get("shoot_environment"), fixed_inputs.get("shoot_environment")),
        "raw_input_summary": _first_text(intake_context.get("raw_input_summary")),
    }


def _extract_pt1_slot_answers(messages: list[dict[str, Any]]) -> dict[str, Any]:
    answers: dict[str, Any] = {}
    for message in messages:
        payload = dict(message.get("payload") or {})
        if str(message.get("message_type") or message.get("messageType") or "").strip() != "slot_answer":
            continue
        if str(payload.get("answer_source") or "").strip() != "planning_pt1":
            continue
        slot = str(payload.get("slot_key") or payload.get("slotKey") or "").strip()
        axis = _normalize_question_axis(payload.get("question_axis") or payload.get("questionAxis"))
        field_values = payload.get("field_values") or payload.get("fieldValues")
        if slot == "core_subject" and isinstance(field_values, dict):
            core_summary = _summarize_core_subject_field_values(field_values)
            target_customer = _first_text(field_values.get("target_customer"))
            proof_material = _first_text(field_values.get("proof_material"))
            if core_summary:
                answers["core_subject"] = core_summary
            if target_customer and "target_audience" not in answers:
                answers["target_audience"] = target_customer
            if proof_material and "proof_source" not in answers:
                answers["proof_source"] = proof_material
            continue
        form_summary = _summarize_form_field_values(field_values)
        value = _first_text(
            form_summary,
            payload.get("custom_value"),
            payload.get("selected_option_value"),
            payload.get("selected_option_label"),
            message.get("content"),
        )
        if slot and value:
            canonical_slot = _canonical_product_promotion_slot(slot=slot, axis=axis)
            answers[canonical_slot] = value
    return answers


def _canonical_product_promotion_slot(*, slot: str, axis: str = "") -> str:
    normalized_slot = str(slot or "").strip()
    legacy_slot_map = {
        "viewer_problem": "hook_point",
        "benchmark_transfer_intent": "story_direction",
        "main_benefit": "core_message",
    }
    if normalized_slot in legacy_slot_map:
        return legacy_slot_map[normalized_slot]
    if normalized_slot in PRODUCT_PROMOTION_PT1_COLLECTION_SLOTS:
        return normalized_slot
    normalized_axis = _normalize_question_axis(axis)
    if normalized_axis:
        return PRODUCT_PROMOTION_AXIS_SLOT_MAP.get(normalized_axis, normalized_slot)
    if normalized_slot in PRODUCT_PROMOTION_REFERENCE_AXES:
        return PRODUCT_PROMOTION_AXIS_SLOT_MAP.get(normalized_slot, normalized_slot)
    if normalized_slot.startswith("reference_") and normalized_slot.endswith("_application"):
        candidate_axis = normalized_slot.removeprefix("reference_").removesuffix("_application")
        return PRODUCT_PROMOTION_AXIS_SLOT_MAP.get(candidate_axis, normalized_slot)
    return normalized_slot


def _summarize_form_field_values(field_values: Any) -> str:
    if not isinstance(field_values, dict):
        return ""
    labels = {
        "product_name": "홍보 대상",
        "product_url": "관련 URL",
        "price_point": "가격/혜택/조건",
        "target_customer": "주요 타겟",
        "key_features": "핵심 정보",
        "differentiator": "차별점",
        "proof_material": "보여줄 근거/장면",
    }
    parts = []
    for key, label in labels.items():
        value = _first_text(field_values.get(key))
        if value:
            parts.append(f"{label}: {value}")
    for key, value in field_values.items():
        if key in labels:
            continue
        text = _first_text(value)
        if text:
            parts.append(f"{key}: {text}")
    return " / ".join(parts)


def _summarize_core_subject_field_values(field_values: Any) -> str:
    if not isinstance(field_values, dict):
        return ""
    labels = {
        "product_name": "홍보 대상",
        "product_url": "관련 URL",
        "price_point": "가격/혜택/조건",
        "key_features": "핵심 정보",
        "differentiator": "차별점",
    }
    parts = []
    for key, label in labels.items():
        value = _first_text(field_values.get(key))
        if value:
            parts.append(f"{label}: {value}")
    for key, value in field_values.items():
        if key in labels or key in {"target_customer", "proof_material"}:
            continue
        text = _first_text(value)
        if text:
            parts.append(f"{key}: {text}")
    return " / ".join(parts)


def _production_constraints_value(
    intake: dict[str, Any], product_facts: dict[str, Any], slot_answers: dict[str, Any]
) -> str:
    parts = _normalize_string_list(
        [
            "direct_shoot" if intake.get("shoot_planned") is True else "asset_only" if intake.get("shoot_planned") is False else "",
            intake.get("face_exposure_plan"),
            str(intake.get("target_duration_sec") or ""),
            intake.get("shoot_environment"),
            product_facts.get("shoot_environment"),
            slot_answers.get("production_constraints"),
        ]
    )
    return " / ".join(parts)


def _readiness_level(filled_slots: dict[str, Any], blocking_slots: list[str]) -> str:
    if not _is_usable(filled_slots.get("core_subject")):
        return "BLOCKED"
    if len(blocking_slots) >= 2:
        return "INSUFFICIENT"
    filled_count = sum(1 for slot in PRODUCT_PROMOTION_REQUIRED_SLOTS if _is_usable(filled_slots.get(slot)))
    if filled_count >= 6:
        return "ACTIONABLE"
    if filled_count >= 4:
        return "DRAFTABLE"
    return "INSUFFICIENT"


def _slot_quality(value: Any, *, slot: str = "", text_classification: dict[str, Any] | None = None) -> str:
    if not _is_usable(value):
        return "missing"
    if slot == "core_subject" and _is_explicit_core_subject_form_answer(value):
        return "usable"
    if text_classification:
        concreteness = str(text_classification.get("concreteness") or "").strip().lower()
        text_kind = (
            str(text_classification.get("textKind") or text_classification.get("text_kind") or "").strip().lower()
        )
        needs_detail = (
            text_classification.get("needsDetailForm") is True or text_classification.get("needs_detail_form") is True
        )
        if needs_detail or concreteness == "generic" or text_kind == "generic_product_category":
            return "vague"
        if concreteness in {"concrete", "specific"}:
            return "usable"
    text = str(value).strip()
    if slot == "target_reaction" and text in {
        "구매 욕구",
        "신뢰",
        "공감",
        "저장/비교 욕구",
        "댓글 문의",
        "저장 욕구",
        "공유 욕구",
    }:
        return "usable"
    if len(text) < 8 or text in {"상품", "제품", "홍보", "대상", "모든 사람", "일반 고객"}:
        return "vague"
    return "usable"


def _is_explicit_core_subject_form_answer(value: Any) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    has_product = any(
        marker in text
        for marker in (
            "상품명:",
            "상품명 / 모델명:",
            "모델명:",
            "홍보 대상:",
            "홍보 대상 이름:",
            "레시피 이름:",
            "장소/매장 이름:",
            "강의/프로그램 이름:",
            "계정/콘텐츠 이름:",
        )
    )
    has_detail = any(
        marker in text
        for marker in (
            "핵심 기능:",
            "핵심 정보:",
            "핵심 재료 및 조리 방식:",
            "차별점:",
            "기존 대안 대비 차별점:",
            "가격대:",
            "가격/혜택/조건:",
            "상품 URL:",
            "관련 URL:",
            "근거/장면:",
            "보여줄 근거/장면:",
        )
    )
    return has_product and has_detail


def _extract_slots_from_text_classification(text_classification: dict[str, Any]) -> dict[str, Any]:
    slots: dict[str, Any] = {}
    for item in text_classification.get("fields") or []:
        if not isinstance(item, dict):
            continue
        for slot, value in dict(item.get("mappedSlots") or {}).items():
            text = _first_text(value)
            if slot and text and slot not in slots:
                slots[slot] = text
        product = dict(item.get("extractedProduct") or {})
        core_subject = _first_text(
            product.get("product_name"),
            _join_strings(product.get("key_features")),
            product.get("product_category"),
        )
        if core_subject and "core_subject" not in slots:
            slots["core_subject"] = core_subject
        if product.get("proof_material") and "proof_source" not in slots:
            slots["proof_source"] = _first_text(product.get("proof_material"))
        if product.get("differentiator") and "main_benefit" not in slots:
            slots["main_benefit"] = _first_text(product.get("differentiator"))
    return slots


def _extract_source_prefill(text_classification: dict[str, Any]) -> dict[str, Any]:
    canonical: dict[str, Any] = {
        "subject_card": {},
        "slot_prefill": {},
    }
    for item in text_classification.get("fields") or []:
        if not isinstance(item, dict):
            continue
        product = dict(item.get("extractedProduct") or {})
        if not canonical["subject_card"]:
            subject_card = {
                "promotion_subject_type": _normalize_promotion_subject_type(
                    item.get("promotionSubjectType")
                    or item.get("promotion_subject_type")
                    or product.get("promotion_subject_type")
                    or product.get("promotionSubjectType")
                ),
                "promotion_subject_reason": _first_text(
                    item.get("promotionSubjectReason")
                    or item.get("promotion_subject_reason")
                    or product.get("promotion_subject_reason")
                    or product.get("promotionSubjectReason")
                ),
                "product_category": _first_text(product.get("product_category")),
                "product_name": _first_text(product.get("product_name")),
                "product_url": _first_text(product.get("product_url")),
                "price_point": _first_text(product.get("price_point")),
                "differentiator": _first_text(product.get("differentiator")),
                "proof_material": _first_text(product.get("proof_material")),
                "key_features": _normalize_string_list(product.get("key_features") or []),
                "missing_detail_axes": _normalize_string_list(item.get("missingDetailAxes") or []),
            }
            canonical["subject_card"] = {key: value for key, value in subject_card.items() if value}
        for slot, value in dict(item.get("mappedSlots") or {}).items():
            text = _first_text(value)
            if slot and text and slot not in canonical["slot_prefill"]:
                canonical["slot_prefill"][slot] = text
    return canonical


def _classification_for_slot(text_classification: dict[str, Any], slot: str) -> dict[str, Any]:
    for item in text_classification.get("fields") or []:
        if not isinstance(item, dict):
            continue
        mapped_slots = dict(item.get("mappedSlots") or {})
        if slot in mapped_slots:
            return item
        if slot == "core_subject" and (
            str(item.get("fieldKey") or "") == "intake.core_material"
            or str(item.get("slotKey") or "") == "core_subject"
        ):
            return item
    return {}


def _clean_text_map(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(key): str(raw or "").strip() for key, raw in value.items() if str(raw or "").strip()}


def _clean_product_extraction(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    cleaned: dict[str, Any] = {}
    for key in (
        "product_category",
        "product_name",
        "product_url",
        "price_point",
        "differentiator",
        "proof_material",
        "promotion_subject_type",
        "promotion_subject_reason",
    ):
        text = _first_text(value.get(key))
        if text:
            cleaned[key] = text
    features = _normalize_string_list(value.get("key_features") or [])
    if features:
        cleaned["key_features"] = features[:6]
    return cleaned


def _compact_text_classification_for_prompt(text_classification: dict[str, Any]) -> dict[str, Any]:
    fields: list[dict[str, Any]] = []
    for item in text_classification.get("fields") or []:
        if not isinstance(item, dict):
            continue
        compact = {
            "fieldKey": _first_text(item.get("fieldKey")),
            "rawText": _first_text(item.get("rawText")),
            "textKind": _first_text(item.get("textKind")),
            "concreteness": _first_text(item.get("concreteness")),
            "mappedSlots": dict(item.get("mappedSlots") or {}),
            "promotionSubjectType": _normalize_promotion_subject_type(item.get("promotionSubjectType")),
            "promotionSubjectReason": _first_text(item.get("promotionSubjectReason")),
            "missingDetailAxes": _normalize_string_list(item.get("missingDetailAxes") or []),
            "needsDetailForm": item.get("needsDetailForm") is True,
        }
        fields.append({key: value for key, value in compact.items() if value not in ("", [], {})})
    return {
        "source": _first_text(text_classification.get("source")),
        "fields": fields[:8],
    }


def _normalize_promotion_subject_type(value: Any) -> str:
    normalized = _first_text(value).lower().replace("-", "_").replace(" ", "_")
    allowed = {
        "product",
        "service",
        "recipe",
        "place",
        "event",
        "course",
        "content",
        "campaign",
        "other",
    }
    return normalized if normalized in allowed else ""


def _join_strings(value: Any) -> str:
    return " / ".join(_normalize_string_list(value if isinstance(value, list) else [value]))


def _safe_float(value: Any, *, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _first_list_item(value: Any) -> str:
    if isinstance(value, list):
        for item in value:
            text = str(item or "").strip()
            if text:
                return text
    return ""


def _first_text(*values: Any) -> str:
    for value in values:
        if isinstance(value, list):
            value = _first_list_item(value)
        text = str(value or "").strip()
        if text:
            return text
    return ""


def _is_usable(value: Any) -> bool:
    return bool(str(value or "").strip())


def _normalize_string_list(values: Any) -> list[str]:
    if not isinstance(values, list):
        values = [values]
    result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _json_dump(payload: Any) -> str:
    return json.dumps(sanitize_for_llm(payload), ensure_ascii=False)
