import os

from pydantic import AnyHttpUrl, TypeAdapter


class ArtifactValidationError(ValueError):
    pass


_HTTP_URL_ADAPTER = TypeAdapter(AnyHttpUrl)
TRUSTED_REFERENCE_TIMELINE_FLAG = "_trusted_reference_timeline_preserved"


def build_generation_validation_context(
    *,
    total_cuts: int,
    cps: float,
    silence_ratio: float,
    face_appears_in_video: bool,
    video_type: str | None = None,
    face_exposure_plan: str | None = None,
    reference_transfer: dict | None = None,
) -> dict:
    payload = {
        "total_cuts": total_cuts,
        "cps": cps,
        "silence_ratio": silence_ratio,
        "face_appears_in_video": face_appears_in_video,
        "video_type": video_type or "미분류",
        "face_exposure_plan": face_exposure_plan or "",
    }
    if reference_transfer:
        payload["reference_transfer"] = reference_transfer
    return payload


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
    reference_transfer: dict | None = None,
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
    reference_transfer = reference_transfer or {}
    benchmark_scene_focus = _compact_benchmark_scene_focus(benchmark_breakdown)

    tone_rules = {
        "상품홍보": "강한 CTA와 핵심 장점 압축이 중요합니다.",
        "정보전달": "정보 전달 순서와 명확한 후킹 문장이 중요합니다.",
        "튜토리얼": "단계별 완성 경로와 실패 방지 포인트가 중요합니다.",
        "후기리뷰": "체험 기반 신뢰감과 총평 구조가 중요합니다.",
        "브이로그": "공감과 분위기, 감정선 유지가 중요합니다.",
        "자기서사": "인물의 경험, 전환점, 메시지 표현이 중요합니다.",
        "챌린지밈": "비주얼/편집 리듬 중심으로 재미 포인트가 중요합니다.",
        "인터뷰토크": "질문 흐름과 핵심 발언의 선명도가 중요합니다.",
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
        "reference_transfer": reference_transfer,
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
    preserves_reference_timeline = bool(
        validation_context
        and validation_context.get(TRUSTED_REFERENCE_TIMELINE_FLAG) is True
    )
    if duration is None or float(duration) <= 0:
        raise ArtifactValidationError("target_duration_sec must be positive")
    if not preserves_reference_timeline and (float(duration) < 15 or float(duration) > 60):
        raise ArtifactValidationError("target_duration_sec must be between 15 and 60")

    max_duration = float(duration)
    total_scene_duration = sum(float(scene.get("duration_sec", 0.0)) for scene in scenes)
    if total_scene_duration <= 0:
        raise ArtifactValidationError("sum of scene durations must be positive")
    if total_scene_duration > max_duration + 0.1:
        raise ArtifactValidationError("sum of scene durations must not exceed target_duration_sec")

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
        benchmark_cps = float(validation_context["cps"])
        benchmark_silence_ratio = float(validation_context["silence_ratio"])
        video_type = str(validation_context.get("video_type", "미분류"))

        recommended_cut_count = int(production_specs.get("recommended_cut_count", 0))
        target_cps = float(production_specs.get("target_cps", 0.0))
        target_silence_ratio = float(production_specs.get("target_silence_ratio", 0.0))

        product_promo_video = _is_product_promo_video_type(video_type)

        if abs(target_cps - benchmark_cps) > 1.0:
            raise ArtifactValidationError("target_cps is too far from benchmark cps")

        if abs(target_silence_ratio - benchmark_silence_ratio) > 0.08:
            raise ArtifactValidationError("target_silence_ratio is too far from benchmark silence_ratio")

        if abs(len(scenes) - recommended_cut_count) > 2:
            raise ArtifactValidationError("scene count diverges too much from recommended_cut_count")

        differentiation = filming_guide.get("differentiation", {})
        cta_text = str(differentiation.get("cta", "")).strip()
        core_message = str(differentiation.get("core_message", "")).strip()

        if product_promo_video and len(cta_text) < 3:
            raise ArtifactValidationError("product promo requires a concrete CTA")

        if product_promo_video:
            _validate_product_promo_scene_contract(scenes)

        _validate_structure_transfer_scene_contract(
            scenes,
            dict(validation_context.get("reference_transfer") or {}),
        )

        if video_type in {"정보전달", "튜토리얼", "후기리뷰", "자기서사", "인터뷰토크"} and len(core_message) < 3:
            raise ArtifactValidationError(f"{video_type} requires a concrete core_message")


def _validate_product_promo_scene_contract(scenes: list[dict]) -> None:
    if len(scenes) < 2:
        raise ArtifactValidationError("product promo scenes must include at least opening and closing scenes")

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


def _validate_structure_transfer_scene_contract(scenes: list[dict], reference_transfer: dict) -> None:
    if reference_transfer.get("reference_usage_mode") != "structure_transfer":
        return

    expected_beats = _expected_structure_transfer_beats(reference_transfer)
    if not expected_beats:
        return
    if len(scenes) != len(expected_beats):
        raise ArtifactValidationError(
            "structure_transfer scenes must exactly match reference scenes plus silent gaps"
        )

    silent_gap_strategy = str(reference_transfer.get("silent_gap_strategy") or "").strip()
    voiceover_allowed = _silent_gap_strategy_allows_voiceover(silent_gap_strategy)
    for index, (scene, expected) in enumerate(zip(scenes, expected_beats), start=1):
        reference_mapping = str(scene.get("reference_mapping", "")).lower()
        if expected["type"] == "reference_scene":
            scene_number = expected["scene_number"]
            if f"reference scene {scene_number}" not in reference_mapping and f"scene {scene_number}" not in reference_mapping:
                raise ArtifactValidationError(
                    f"structure_transfer scene {index} must map to reference scene {scene_number}"
                )
            continue

        gap = expected["gap"]
        beat_id = str(gap.get("beat_id") or "").lower()
        from_scene = str(gap.get("from_scene_number") or "").strip()
        to_scene = str(gap.get("to_scene_number") or "").strip()
        maps_gap = "silent gap" in reference_mapping or (beat_id and beat_id in reference_mapping)
        maps_span = not from_scene or not to_scene or (from_scene in reference_mapping and to_scene in reference_mapping)
        if not maps_gap or not maps_span:
            raise ArtifactValidationError(f"structure_transfer scene {index} must map to the ordered silent gap beat")
        narration = str(scene.get("narration", "")).strip()
        if narration and not voiceover_allowed:
            raise ArtifactValidationError("structure_transfer silent gap scenes must keep narration empty")


def _expected_structure_transfer_beats(reference_transfer: dict) -> list[dict]:
    timeline = [scene for scene in list(reference_transfer.get("reference_timeline") or []) if isinstance(scene, dict)]
    gaps = [gap for gap in list(reference_transfer.get("silent_gap_beats") or []) if isinstance(gap, dict)]
    if not timeline:
        scene_count = _positive_int(reference_transfer.get("reference_scene_count"))
        timeline = [{"scene_number": index} for index in range(1, scene_count + 1)]

    gaps_by_scene: dict[int, list[dict]] = {}
    for gap in gaps:
        scene_number = _positive_int(gap.get("from_scene_number"))
        if scene_number is not None:
            gaps_by_scene.setdefault(scene_number, []).append(gap)

    expected: list[dict] = []
    for index, scene in enumerate(timeline, start=1):
        scene_number = _positive_int(scene.get("scene_number")) or index
        expected.append({"type": "reference_scene", "scene_number": scene_number})
        for gap in gaps_by_scene.get(scene_number, []):
            expected.append({"type": "silent_gap", "gap": gap})
    return expected


def _positive_int(value) -> int | None:
    try:
        numeric = int(value)
    except (TypeError, ValueError):
        return None
    return numeric if numeric > 0 else None


def _silent_gap_strategy_allows_voiceover(strategy: str) -> bool:
    normalized = str(strategy or "").strip().lower()
    if not normalized:
        return False
    return any(token in normalized for token in ("voiceover", "narration", "내레이션", "나레이션", "멘트", "말", "음성"))


def _is_product_promo_video_type(video_type: str) -> bool:
    normalized = str(video_type or "").strip().upper()
    return normalized in {"상품홍보", "PRODUCT_PROMOTION"}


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
