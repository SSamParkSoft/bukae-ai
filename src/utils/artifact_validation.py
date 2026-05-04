import os

from pydantic import AnyHttpUrl, TypeAdapter


class ArtifactValidationError(ValueError):
    pass


_HTTP_URL_ADAPTER = TypeAdapter(AnyHttpUrl)


def build_generation_validation_context(
    *,
    total_cuts: int,
    cps: float,
    silence_ratio: float,
    face_appears_in_video: bool,
    video_type: str | None = None,
) -> dict:
    return {
        "total_cuts": total_cuts,
        "cps": cps,
        "silence_ratio": silence_ratio,
        "face_appears_in_video": face_appears_in_video,
        "video_type": video_type or "미분류",
    }


def build_generation_strategy_context(
    *,
    video_type: str,
    benchmark_profile: dict | None,
    analysis_evidence_summary: dict | None,
    filled_slots: dict | None,
    creative_brief: dict | None = None,
    creative_brief_review: dict | None = None,
    benchmark_dna: dict | None = None,
    benchmark_breakdown: dict | None = None,
    candidate_angles: list[str] | None = None,
    product_facts: dict | None = None,
    claim_safety_report: dict | None = None,
    shot_strategy: dict | None = None,
    revision_hints: dict | None = None,
    brand_persona: dict | None = None,
    session_memory: dict | None = None,
    long_term_memory: dict | None = None,
    person_identity_hint: dict | None = None,
) -> dict:
    benchmark_profile = benchmark_profile or {}
    analysis_evidence_summary = analysis_evidence_summary or {}
    filled_slots = filled_slots or {}
    creative_brief = creative_brief or {}
    creative_brief_review = creative_brief_review or {}
    benchmark_dna = benchmark_dna or {}
    benchmark_breakdown = benchmark_breakdown or {}
    candidate_angles = candidate_angles or []
    product_facts = product_facts or {}
    claim_safety_report = claim_safety_report or {}
    shot_strategy = shot_strategy or {}
    revision_hints = revision_hints or {}
    brand_persona = brand_persona or {}
    session_memory = session_memory or {}
    long_term_memory = long_term_memory or {}
    person_identity_hint = person_identity_hint or {}
    benchmark_scene_focus = _compact_benchmark_scene_focus(benchmark_breakdown)

    tone_rules = {
        "상품홍보": "강한 CTA와 핵심 장점 압축이 중요합니다.",
        "개인브랜딩": "인물의 캐릭터와 말투, 전문성 표현이 중요합니다.",
        "일상브이로그": "공감과 분위기, 감정선 유지가 중요합니다.",
        "정보튜토리얼": "정보 전달 순서와 명확한 후킹 문장이 중요합니다.",
        "후기리뷰": "체험 기반 신뢰감과 총평 구조가 중요합니다.",
        "엔터테인먼트": "비주얼/편집 리듬 중심으로 재미 포인트가 중요합니다.",
        "이벤트장소홍보": "장소 분위기와 방문 유도 CTA가 중요합니다.",
    }

    return {
        "video_type": video_type,
        "tone_rule": tone_rules.get(video_type, "핵심 메시지와 시청자 이해를 우선하세요."),
        "copy_style_rule": "쉬운 말, 짧은 문장, 한 문장에 하나의 행동만 담기",
        "benchmark_cluster": benchmark_profile.get("benchmark_cluster", "unknown"),
        "profile_summary": benchmark_profile.get("profile_summary", ""),
        "focus_points": benchmark_profile.get("recommended_focus_points", []),
        "analysis_headline": analysis_evidence_summary.get("headline", ""),
        "filled_slot_keys": sorted(filled_slots.keys()),
        "target_audience_hint": filled_slots.get("target_audience", ""),
        "core_message_hint": filled_slots.get("core_message", ""),
        "style_preference_hint": filled_slots.get("style_preference", ""),
        "cta_hint": filled_slots.get("cta_intent", ""),
        "creative_brief": creative_brief,
        "creative_brief_review": creative_brief_review,
        "benchmark_dna": benchmark_dna,
        "benchmark_breakdown": benchmark_scene_focus,
        "benchmark_scene_focus": benchmark_scene_focus,
        "candidate_angles": candidate_angles,
        "product_facts": product_facts,
        "product_fact_focus": {
            "product_name": product_facts.get("product_name", ""),
            "primary_benefit": ((product_facts.get("primary_benefits") or [""])[0] if product_facts.get("primary_benefits") else ""),
            "problem_statement": product_facts.get("problem_statement", ""),
            "proof_point": ((product_facts.get("proof_points") or [""])[0] if product_facts.get("proof_points") else ""),
            "spec_point": ((product_facts.get("spec_points") or [""])[0] if product_facts.get("spec_points") else ""),
            "price_point": ((product_facts.get("price_points") or [""])[0] if product_facts.get("price_points") else ""),
            "review_signal": ((product_facts.get("review_signals") or [""])[0] if product_facts.get("review_signals") else ""),
        },
        "brand_persona": brand_persona,
        "session_memory": session_memory,
        "long_term_memory": long_term_memory,
        "person_identity_hint": person_identity_hint,
        "claim_safety_report": claim_safety_report,
        "shot_strategy": shot_strategy,
        "revision_hints": revision_hints,
    }


def _compact_benchmark_scene_focus(benchmark_breakdown: dict) -> dict:
    scenes = []
    for scene in list(benchmark_breakdown.get("scenes") or [])[:4]:
        if not isinstance(scene, dict):
            continue
        scenes.append(
            {
                "scene_role": scene.get("scene_role") or scene.get("role") or "",
                "summary": _clip_text(
                    scene.get("summary")
                    or scene.get("description")
                    or scene.get("visual_summary")
                    or scene.get("narrative_summary")
                    or "",
                    220,
                ),
                "hook_or_turn": _clip_text(
                    scene.get("hook")
                    or scene.get("turning_point")
                    or scene.get("retention_device")
                    or "",
                    160,
                ),
                "cta_or_proof": _clip_text(
                    scene.get("cta")
                    or scene.get("proof")
                    or scene.get("evidence")
                    or "",
                    160,
                ),
            }
        )
    return {
        "overview": _compact_mapping(benchmark_breakdown.get("overview") or {}, max_items=6, max_chars=220),
        "scenes": scenes,
    }


def _compact_mapping(value: dict, *, max_items: int, max_chars: int) -> dict:
    if not isinstance(value, dict):
        return {}
    compact: dict = {}
    for key, item in list(value.items())[:max_items]:
        if isinstance(item, (str, int, float, bool)) or item is None:
            compact[key] = _clip_text(item, max_chars)
    return compact


def _clip_text(value: object, max_chars: int) -> str:
    text = str(value or "").strip()
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."


def validate_generated_outputs(filming_guide: dict, script_markdown: str, validation_context: dict | None = None) -> None:
    if not filming_guide:
        raise ArtifactValidationError("final filming guide is empty")

    if not isinstance(script_markdown, str) or not script_markdown.strip():
        raise ArtifactValidationError("final script is empty")

    meta = filming_guide.get("meta", {})
    production_specs = filming_guide.get("production_specs", {})
    scenes = filming_guide.get("scenes", [])
    camera_guide = filming_guide.get("camera_guide", {})

    if not isinstance(scenes, list) or not scenes:
        raise ArtifactValidationError("filming guide scenes are empty")

    for index, scene in enumerate(scenes, start=1):
        if int(scene.get("scene_number", 0)) != index:
            raise ArtifactValidationError("scene_number must be sequential starting from 1")

        director_note = str(scene.get("director_note", "")).strip()
        camera_action = str(scene.get("camera_action", "")).strip()
        subject = str(scene.get("subject", "")).strip()
        if not director_note or not camera_action or not subject:
            raise ArtifactValidationError("each scene must include subject, camera_action, and director_note")

    duration = meta.get("target_duration_sec")
    if duration is None or float(duration) < 15 or float(duration) > 60:
        raise ArtifactValidationError("target_duration_sec must be between 15 and 60")

    target_duration = float(duration)
    total_scene_duration = sum(float(scene.get("duration_sec", 0.0)) for scene in scenes)
    if abs(total_scene_duration - target_duration) > max(3.0, target_duration * 0.15):
        raise ArtifactValidationError("sum of scene durations diverges too much from target_duration_sec")

    if "target_cps" not in production_specs or "target_silence_ratio" not in production_specs or "recommended_cut_count" not in production_specs:
        raise ArtifactValidationError("production_specs is missing required benchmark fields")

    if "| 타임라인 |" not in script_markdown or "| :--- |" not in script_markdown:
        raise ArtifactValidationError("script_markdown must contain the required table header")

    script_rows = [
        line for line in script_markdown.splitlines()
        if line.strip().startswith("|")
        and "타임라인" not in line
        and ":---" not in line
    ]
    if len(script_rows) < max(1, len(scenes) - 1):
        raise ArtifactValidationError("script_markdown must contain enough scene rows")

    if validation_context:
        benchmark_cut_count = int(validation_context["total_cuts"])
        benchmark_cps = float(validation_context["cps"])
        benchmark_silence_ratio = float(validation_context["silence_ratio"])
        face_appears_in_video = bool(validation_context["face_appears_in_video"])
        video_type = str(validation_context.get("video_type", "미분류"))

        recommended_cut_count = int(production_specs.get("recommended_cut_count", 0))
        target_cps = float(production_specs.get("target_cps", 0.0))
        target_silence_ratio = float(production_specs.get("target_silence_ratio", 0.0))

        product_promo_video = _is_product_promo_video_type(video_type)
        product_promo_four_scene_contract = product_promo_video and _uses_product_promo_four_scene_contract(scenes)

        if not product_promo_four_scene_contract and abs(recommended_cut_count - benchmark_cut_count) > 3:
            raise ArtifactValidationError("recommended_cut_count is too far from benchmark total_cuts")

        if abs(target_cps - benchmark_cps) > 1.0:
            raise ArtifactValidationError("target_cps is too far from benchmark cps")

        if abs(target_silence_ratio - benchmark_silence_ratio) > 0.08:
            raise ArtifactValidationError("target_silence_ratio is too far from benchmark silence_ratio")

        if abs(len(scenes) - recommended_cut_count) > 2:
            raise ArtifactValidationError("scene count diverges too much from recommended_cut_count")

        if not face_appears_in_video:
            forbidden_tokens = ("얼굴", "인물", "사람", "표정")
            for scene in scenes:
                subject = str(scene.get("subject", ""))
                if any(token in subject for token in forbidden_tokens):
                    raise ArtifactValidationError("face-free benchmark generated a face-oriented scene subject")

            face_instruction = str(camera_guide.get("face_instruction", ""))
            if "절대" not in face_instruction and "금지" not in face_instruction:
                raise ArtifactValidationError("face-free benchmark requires a restrictive face_instruction")

        differentiation = filming_guide.get("differentiation", {})
        cta_text = str(differentiation.get("cta", "")).strip()
        core_message = str(differentiation.get("core_message", "")).strip()

        if product_promo_video and len(cta_text) < 3:
            raise ArtifactValidationError("product promo requires a concrete CTA")

        if product_promo_video:
            _validate_product_promo_scene_contract(scenes)

        if video_type in {"정보튜토리얼", "후기리뷰", "개인브랜딩"} and len(core_message) < 3:
            raise ArtifactValidationError(f"{video_type} requires a concrete core_message")


def _validate_product_promo_scene_contract(scenes: list[dict]) -> None:
    role_groups = [_product_promo_scene_role_group(scene) for scene in scenes]
    canonical_groups = ["hook", "context_problem", "proof_story", "cta_closing"]
    if len(scenes) == 4 and role_groups != canonical_groups:
        raise ArtifactValidationError(
            "product promo four-scene contract must use hook, context/problem, proof/story, and CTA/closing in order"
        )

    required_groups = {"hook", "context_problem", "proof_story", "cta_closing"}
    missing_groups = sorted(required_groups - set(role_groups))
    if missing_groups:
        raise ArtifactValidationError(
            "product promo scenes must cover hook, context/problem, proof/story, and CTA/closing roles"
        )

    normalized_subjects = [str(scene.get("subject", "")).strip() for scene in scenes]
    if len([subject for subject in normalized_subjects if subject]) != len(set(normalized_subjects)):
        raise ArtifactValidationError("product promo scenes must not reuse the same scene subject")

    for scene in scenes:
        role_purpose = str(scene.get("role_purpose", "")).strip()
        planning_rationale = str(scene.get("planning_rationale", "")).strip()
        reference_mapping = str(scene.get("reference_mapping", "")).strip()
        if not role_purpose or not planning_rationale or not reference_mapping:
            raise ArtifactValidationError(
            "product promo scenes must include role_purpose, planning_rationale, and reference_mapping"
            )


def _is_product_promo_video_type(video_type: str) -> bool:
    normalized = str(video_type or "").strip().upper()
    return normalized in {"상품홍보", "PRODUCT_PROMOTION"}


def _uses_product_promo_four_scene_contract(scenes: list[dict]) -> bool:
    if len(scenes) != 4:
        return False
    role_groups = [_product_promo_scene_role_group(scene) for scene in scenes]
    required_groups = {"hook", "context_problem", "proof_story", "cta_closing"}
    return required_groups.issubset(set(role_groups))


def _product_promo_scene_role_group(scene: dict) -> str:
    role = str(scene.get("scene_role") or scene.get("role") or scene.get("beat_role") or "").strip().lower()
    if role in {"cta", "closing", "close", "cta_closing"}:
        return "cta_closing"
    if role == "hook":
        return "hook"
    if role in {"problem", "context", "pain", "context_problem"}:
        return "context_problem"
    if role in {"proof", "story", "demo", "evidence", "proof_story"}:
        return "proof_story"

    beat_id = str(scene.get("beat_id") or "").strip().lower()
    role_text = " ".join(
        [
            role,
            beat_id,
            str(scene.get("role_purpose") or "").strip().lower(),
        ]
    )
    if any(token in role_text for token in ("cta", "closing", "close")):
        return "cta_closing"
    if "hook" in role_text:
        return "hook"
    if any(token in role_text for token in ("problem", "context", "pain")):
        return "context_problem"
    if any(token in role_text for token in ("proof", "story", "demo", "evidence")):
        return "proof_story"
    return role


def validate_uploaded_artifact(local_file_path: str, uploaded_url: str, artifact_label: str) -> None:
    if not os.path.isfile(local_file_path):
        raise ArtifactValidationError(f"{artifact_label} file does not exist: {local_file_path}")

    if os.path.getsize(local_file_path) <= 0:
        raise ArtifactValidationError(f"{artifact_label} file is empty: {local_file_path}")

    try:
        _HTTP_URL_ADAPTER.validate_python(uploaded_url)
    except Exception as exc:
        raise ArtifactValidationError(f"{artifact_label} upload returned invalid URL: {uploaded_url}") from exc


def validate_final_artifacts(
    guide_path: str,
    guide_url: str,
    script_path: str,
    script_url: str,
    manifest_path: str | None = None,
    manifest_url: str | None = None,
) -> None:
    validate_uploaded_artifact(guide_path, guide_url, "guide")
    validate_uploaded_artifact(script_path, script_url, "script")
    if manifest_path is not None and manifest_url is not None:
        validate_uploaded_artifact(manifest_path, manifest_url, "artifact manifest")
