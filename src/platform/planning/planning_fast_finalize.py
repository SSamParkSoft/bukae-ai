from __future__ import annotations

from typing import Any

from src.platform.planning.planning_llm_normalization import (
    budget_display_text,
    dedupe,
    first_display_text,
    first_list_text,
    first_non_empty_payload,
    first_product_name_text,
    first_text,
    llm_context,
    state_filled_slots,
)


class FastProductPromotionFinalizeComposer:
    def compose(self, state: dict[str, Any]) -> dict[str, Any]:
        filled_slots = state_filled_slots(state)
        product_facts = dict(state.get("product_facts") or {})
        creative_brief = dict(state.get("creative_brief") or {})
        context = llm_context(state)
        benchmark_summary = dict(first_non_empty_payload(context.get("benchmark_summary"), {}))
        deep_dive_summary = dict(first_non_empty_payload(context.get("deep_dive_summary"), {}))
        benchmark_scene_summary = dict(first_non_empty_payload(context.get("benchmark_scene_summary"), {}))
        reference_transfer = dict(state.get("reference_transfer") or context.get("reference_transfer") or {})

        product_name = first_product_name_text(
            product_facts.get("product_name"),
            creative_brief.get("product_name"),
            filled_slots.get("core_subject"),
            "상품",
        )
        hook_point = first_display_text(
            filled_slots.get("hook_point"),
            product_facts.get("problem_statement"),
            product_facts.get("core_problem"),
            "초반에 바로 보여줄 문제/변화",
        )
        story_direction = first_display_text(filled_slots.get("story_direction"), "문제 제기 후 해결")
        core_message = first_display_text(
            filled_slots.get("core_message"),
            creative_brief.get("core_message"),
            product_facts.get("summary"),
            product_name,
        )
        target_reaction = first_display_text(
            filled_slots.get("target_reaction"),
            creative_brief.get("target_reaction"),
            "저장하고 따라 해보고 싶다는 반응",
        )
        cta_goal = first_display_text(
            filled_slots.get("cta_goal"),
            creative_brief.get("cta_intent"),
            product_facts.get("cta_goal"),
            "저장/공유 유도",
        )
        proof_source = first_display_text(
            filled_slots.get("proof_source"),
            first_list_text(product_facts.get("proof_points")),
            creative_brief.get("product_proof"),
            "실제 사용 장면",
        )
        reference_hook = first_text(
            benchmark_summary.get("hook_summary"),
            deep_dive_summary.get("hook_summary"),
            deep_dive_summary.get("headline"),
            "초반에 강한 문제/결과를 먼저 보여주는 구조",
        )
        reference_structure = first_text(
            benchmark_summary.get("structure_summary"),
            deep_dive_summary.get("structure_summary"),
            benchmark_scene_summary.get("summary"),
            "문제 제기, 해결 과정, 근거, 행동 유도로 이어지는 구조",
        )
        reference_cta = first_text(
            benchmark_summary.get("cta_summary"),
            deep_dive_summary.get("cta_summary"),
            "마지막에 행동을 분명히 닫는 구조",
        )

        reference_dimension_cards = [
            self._reference_card(
                "hook",
                "후킹",
                reference_hook,
                f"{product_name}에서는 '{hook_point}'를 첫 장면에 배치합니다.",
                1,
            ),
            self._reference_card(
                "story",
                "스토리 구조",
                reference_structure,
                f"사용자 선택 전개는 '{story_direction}'입니다.",
                2,
            ),
            self._reference_card(
                "message",
                "핵심 메시지",
                f"레퍼런스의 메시지 압축 방식을 '{core_message}'로 변환합니다.",
                "장점 나열보다 시청자에게 남길 한 문장을 우선합니다.",
                3,
            ),
            self._reference_card(
                "proof",
                "근거",
                f"주장을 화면 근거로 뒷받침하는 구조를 '{proof_source}'로 변환합니다.",
                "말보다 촬영 가능한 증거를 먼저 배치합니다.",
                4,
            ),
            self._reference_card(
                "cta",
                "CTA",
                reference_cta,
                f"마지막 행동은 '{cta_goal}'로 좁힙니다.",
                5,
            ),
        ]
        selection_policy = {
            "priority_dimensions": ["hook", "story", "proof", "cta"],
            "preferred_dimensions": ["hook", "story", "proof", "cta"],
            "avoided_dimensions": ["copy", "fixed_category_form"],
            "dimension_priorities": {"hook": 1, "story": 2, "proof": 3, "cta": 4},
            "dimension_strengths": {"hook": "high", "story": "high", "proof": "high", "cta": "high"},
            "transfer_principle": "레퍼런스의 문구가 아니라 바이럴 구조만 사용자 상품 맥락으로 변환합니다.",
            "note_interpretation": "PT1/PT2 답변을 최종 장면, 자막, 촬영지시에 직접 반영합니다.",
            "borrow_rules": ["초반 후킹 방식", "문제-해결-근거-CTA 흐름", "행동을 닫는 마무리 구조"],
            "adapt_rules": ["상품명, 재료, 효익, CTA는 사용자 답변 기준으로 새로 작성"],
            "avoid_rules": ["레퍼런스 문구 복제 금지", "씬별 역할 중복 금지", "CTA 장면에 proof 행동 섞기 금지"],
            "originality_rule": "표현과 촬영 소재는 사용자 상품/레시피에 맞게 새로 만든다.",
        }
        winning_angle = {
            "angle_id": "fast_product_promotion_reference_transfer",
            "title": f"{product_name} 레퍼런스 구조 변환형",
            "summary": f"{hook_point}로 멈춰 세우고, {story_direction} 흐름으로 {core_message}를 설득한 뒤 {cta_goal}로 닫습니다.",
            "recommended": True,
            "overall": 0.9,
            "score_breakdown": {
                "selection_fidelity": 0.9,
                "production_feasibility": 0.9,
                "script_readiness": 0.9,
            },
        }
        angle_scorecard = [
            {
                "angle_id": winning_angle["angle_id"],
                "title": winning_angle["title"],
                "overall": 0.9,
                "scores": dict(winning_angle["score_breakdown"]),
                "recommended": True,
                "verdict": "사용자 답변과 레퍼런스 구조를 바로 4씬 제작 구조로 변환합니다.",
            }
        ]
        evidence_pack = [
            {
                "evidence_id": "reference-hook",
                "source": "benchmark_analysis",
                "insight": reference_hook,
                "usage_rule": "Scene 1 Hook의 정지 이유로 사용합니다.",
            },
            {
                "evidence_id": "user-hook",
                "source": "pt1_answer",
                "insight": hook_point,
                "usage_rule": "첫 자막과 첫 화면 소재에 직접 반영합니다.",
            },
            {
                "evidence_id": "user-proof",
                "source": "pt1_answer",
                "insight": proof_source,
                "usage_rule": "Scene 3 Proof의 실제 촬영 장면으로 사용합니다.",
            },
            {
                "evidence_id": "user-cta",
                "source": "pt1_answer",
                "insight": cta_goal,
                "usage_rule": "Scene 4 CTA의 행동 문장으로 사용합니다.",
            },
        ]
        storyboard = self._structure_transfer_storyboard(
            reference_transfer=reference_transfer,
            product_name=product_name,
            hook_point=hook_point,
            story_direction=story_direction,
            core_message=core_message,
            proof_source=proof_source,
            cta_goal=cta_goal,
            reference_structure=reference_structure,
            reference_cta=reference_cta,
            silent_gap_strategy=first_display_text(filled_slots.get("silent_gap_strategy")),
        ) or self._fallback_storyboard(
            product_name=product_name,
            hook_point=hook_point,
            story_direction=story_direction,
            core_message=core_message,
            proof_source=proof_source,
            cta_goal=cta_goal,
            reference_hook=reference_hook,
            reference_structure=reference_structure,
            reference_cta=reference_cta,
        )
        script_outline = [
            {
                "beat_id": beat["beat_id"],
                "spoken_intent": beat["spoken_intent"],
                "subtitle_intent": beat["subtitle_intent"],
            }
            for beat in storyboard
        ]
        primary_visuals = [
            str(beat.get("visual_intent", "")).strip()
            for beat in storyboard
            if isinstance(beat, dict) and str(beat.get("visual_intent", "")).strip()
        ]
        hook_line_candidates = [
            str(beat.get("spoken_intent", "")).strip()
            for beat in storyboard
            if isinstance(beat, dict) and str(beat.get("spoken_intent", "")).strip()
        ][:1]
        if not hook_line_candidates:
            hook_line_candidates = [f"{hook_point}, 바로 달라집니다."]

        filming_blueprint = self._filming_blueprint(
            filled_slots=filled_slots,
            product_facts=product_facts,
            reference_transfer=reference_transfer,
            primary_visuals=primary_visuals,
            hook_point=hook_point,
            story_direction=story_direction,
            proof_source=proof_source,
            cta_goal=cta_goal,
        )
        script_blueprint = self._script_blueprint(
            product_name=product_name,
            hook_point=hook_point,
            story_direction=story_direction,
            core_message=core_message,
            proof_source=proof_source,
            cta_goal=cta_goal,
            target_reaction=target_reaction,
            reference_transfer=reference_transfer,
            script_outline=script_outline,
            hook_line_candidates=hook_line_candidates,
        )
        brief_review = {
            "confirmed_summary": "PT1/PT2 입력이 충분해 추가 질문 없이 최종 기획안 생성이 가능합니다.",
            "proposed_summary": f"{product_name}을 {story_direction} 구조로 전개하고, {cta_goal}로 닫는 4씬 숏폼 기획입니다.",
            "pending_summary": "",
            "final_angle": str(winning_angle["title"]),
            "hook_line": hook_line_candidates[0],
            "tone_direction": target_reaction,
            "audience_frame": first_text(
                filled_slots.get("target_audience"),
                creative_brief.get("target_audience"),
                "핵심 타겟",
            ),
            "core_promise": core_message,
            "shot_focus": proof_source,
            "differentiation_note": "레퍼런스 구조만 차용하고 장면/문구는 사용자 상품 맥락으로 새로 작성합니다.",
            "must_keep_signals": [hook_point, story_direction, proof_source, cta_goal],
            "risk_checks": ["씬 중복 금지", "CTA 오염 금지", "근거 없는 과장 금지"],
        }
        planning_llm_artifacts = {
            "reference_dimension_cards": reference_dimension_cards,
            "selection_policy": selection_policy,
            "angle_scorecard": angle_scorecard,
            "winning_angle": winning_angle,
            "evidence_pack": evidence_pack,
            "storyboard_rewrite_plan": storyboard,
            "filming_guide_blueprint": filming_blueprint,
            "script_blueprint": script_blueprint,
            "quality_scores": {
                "selection_fidelity": 0.9,
                "evidence_coverage": 0.9,
                "persuasion_potential": 0.88,
                "production_feasibility": 0.92,
                "originality": 0.86,
                "script_readiness": 0.9,
                "hook_strength": 0.9,
                "proof_clarity": 0.9,
                "cta_force": 0.9,
                "brand_voice_fit": 0.86,
                "overall": 0.892,
            },
            "approval_blockers": [],
            "planning_trace": self._planning_trace(selection_policy, filming_blueprint, script_blueprint),
        }
        return {
            "candidate_angles": [],
            "creative_brief_review": brief_review,
            "planning_llm_artifacts": planning_llm_artifacts,
            "clarifying_question_overrides": [],
        }

    def _fallback_storyboard(
        self,
        *,
        product_name: str,
        hook_point: str,
        story_direction: str,
        core_message: str,
        proof_source: str,
        cta_goal: str,
        reference_hook: str,
        reference_structure: str,
        reference_cta: str,
    ) -> list[dict[str, Any]]:
        return [
            self._storyboard_beat(
                beat_id="scene_1_hook",
                role="hook",
                visual=f"{hook_point}가 바로 이해되는 완성/문제 장면 클로즈업",
                spoken=f"{hook_point}, 바로 달라집니다.",
                subtitle=hook_point,
                goal="초반 3초 안에 레퍼런스처럼 시청자를 멈춰 세웁니다.",
                rationale=f"레퍼런스 후킹 포인트 '{reference_hook}'를 사용자 훅 소재 '{hook_point}'로 변환했습니다.",
                reference_mapping=reference_hook,
                must_show=[hook_point, product_name],
                must_say=[hook_point],
                reference_dimensions=["hook"],
            ),
            self._storyboard_beat(
                beat_id="scene_2_problem",
                role="problem",
                visual=f"{product_name}을 기존 방식으로 소비할 때의 아쉬움과 문제 상황",
                spoken=f"매번 비슷하게 끝났다면, 이번에는 {story_direction} 흐름으로 보여줍니다.",
                subtitle="맨날 같은 조합이 지겹다면",
                goal="상황 설명과 문제 공감으로 시청자가 자기 상황을 떠올리게 합니다.",
                rationale=f"사용자가 선택한 스토리 방향 '{story_direction}'를 문제 맥락으로 배치했습니다.",
                reference_mapping=reference_structure,
                must_show=[product_name, "기존 방식의 아쉬움"],
                must_say=[story_direction],
                reference_dimensions=["story"],
            ),
            self._storyboard_beat(
                beat_id="scene_3_proof",
                role="proof",
                visual=f"{proof_source}를 한 컷씩 보여주는 실제 시연",
                spoken=f"핵심은 {core_message}. 화면으로 바로 확인되게 보여줍니다.",
                subtitle=core_message,
                goal="주장을 실제 촬영 가능한 장면으로 증명합니다.",
                rationale=f"사용자 근거 입력 '{proof_source}'를 proof scene의 핵심 촬영 지시로 반영했습니다.",
                reference_mapping=reference_structure,
                must_show=[proof_source],
                must_say=[core_message],
                reference_dimensions=["proof"],
                proof_insertion=proof_source,
            ),
            self._storyboard_beat(
                beat_id="scene_4_cta",
                role="cta",
                visual=f"{cta_goal} 행동이 보이는 마지막 화면과 저장/공유 유도 자막",
                spoken=f"따라 해보고 싶다면 {cta_goal}.",
                subtitle=cta_goal,
                goal="마지막 2초를 행동 유도에만 사용합니다.",
                rationale=f"사용자 CTA 입력 '{cta_goal}'를 마지막 행동으로 좁혀 전환을 분명히 합니다.",
                reference_mapping=reference_cta,
                must_show=[cta_goal],
                must_say=[cta_goal],
                reference_dimensions=["cta"],
            ),
        ]

    def _structure_transfer_storyboard(
        self,
        *,
        reference_transfer: dict[str, Any],
        product_name: str,
        hook_point: str,
        story_direction: str,
        core_message: str,
        proof_source: str,
        cta_goal: str,
        reference_structure: str,
        reference_cta: str,
        silent_gap_strategy: str,
    ) -> list[dict[str, Any]]:
        if reference_transfer.get("reference_usage_mode") != "structure_transfer":
            return []
        timeline = [
            scene for scene in list(reference_transfer.get("reference_timeline") or []) if isinstance(scene, dict)
        ]
        if not timeline:
            return []
        gaps = [gap for gap in list(reference_transfer.get("silent_gap_beats") or []) if isinstance(gap, dict)]
        gaps_by_scene: dict[int, list[dict[str, Any]]] = {}
        for gap in gaps:
            try:
                scene_number = int(gap.get("from_scene_number") or 0)
            except (TypeError, ValueError):
                scene_number = 0
            if scene_number > 0:
                gaps_by_scene.setdefault(scene_number, []).append(gap)

        beats: list[dict[str, Any]] = []
        for index, scene in enumerate(timeline, start=1):
            try:
                scene_number = int(scene.get("scene_number") or index)
            except (TypeError, ValueError):
                scene_number = index
            role = self._structure_role(scene=scene, index=index, total=len(timeline))
            beats.append(
                self._storyboard_beat(
                    beat_id=f"reference_scene_{scene_number}",
                    role=role,
                    visual=(
                        f"{product_name} 맥락으로 바꾼 reference scene {scene_number}: "
                        f"{first_text(scene.get('visual_summary'), scene.get('scene_function'), core_message)}"
                    ),
                    spoken=self._structure_spoken(
                        role=role,
                        hook_point=hook_point,
                        story_direction=story_direction,
                        core_message=core_message,
                        proof_source=proof_source,
                        cta_goal=cta_goal,
                    ),
                    subtitle=self._structure_subtitle(
                        role=role,
                        hook_point=hook_point,
                        core_message=core_message,
                        proof_source=proof_source,
                        cta_goal=cta_goal,
                    ),
                    goal=f"reference scene {scene_number}의 역할을 유지해 구조 전이를 수행합니다.",
                    rationale=(
                        f"reference scene {scene_number}의 '{scene.get('scene_function') or scene.get('role')}' 기능을 "
                        f"{product_name} 홍보 장면으로 바꿉니다."
                    ),
                    reference_mapping=(
                        f"reference scene {scene_number} ({scene.get('time_range')}) -> "
                        f"{product_name} {role} scene"
                    ),
                    must_show=[product_name, first_text(scene.get("scene_function"), scene.get("visual_summary"))],
                    must_say=[
                        core_message if role not in {"hook", "cta"} else hook_point if role == "hook" else cta_goal
                    ],
                    reference_dimensions=[role if role != "problem" else "story"],
                    proof_insertion=proof_source if role == "proof" else "",
                )
            )
            for gap in gaps_by_scene.get(scene_number, []):
                beats.append(
                    self._storyboard_beat(
                        beat_id=str(gap.get("beat_id") or f"silent_gap_after_scene_{scene_number}"),
                        role="silent_gap",
                        visual=f"{product_name} 화면만 남기는 {gap.get('duration_sec')}초 무음 전환",
                        spoken="",
                        subtitle="",
                        goal="레퍼런스의 말 없는 전환 호흡을 보존합니다.",
                        rationale=(
                            f"reference silent gap {gap.get('from')}~{gap.get('to')}를 "
                            "새 영상에서도 장면 사이 호흡으로 유지합니다."
                        ),
                        reference_mapping=(
                            f"reference silent gap {gap.get('from_scene_number')}->{gap.get('to_scene_number')} preserved"
                        ),
                        must_show=[product_name, "무음 전환 호흡"],
                        must_say=[] if "멘트" not in silent_gap_strategy else [silent_gap_strategy],
                        reference_dimensions=["silent_gap"],
                    )
                )
        if len(beats) > 16:
            return beats[:16]
        return beats

    def _filming_blueprint(
        self,
        *,
        filled_slots: dict[str, Any],
        product_facts: dict[str, Any],
        reference_transfer: dict[str, Any],
        primary_visuals: list[str],
        hook_point: str,
        story_direction: str,
        proof_source: str,
        cta_goal: str,
    ) -> dict[str, Any]:
        return {
            "camera_energy": "빠른 하드컷과 핵심 장면 클로즈업",
            "subtitle_system": "초반은 큰 문제/변화 자막, 중반은 재료/근거 키워드, 마지막은 CTA 한 줄",
            "face_exposure": first_text(
                filled_slots.get("face_plan"), product_facts.get("face_exposure_plan"), "제품/손 위주"
            ),
            "must_capture_shots": primary_visuals[: max(1, min(4, len(primary_visuals)))],
            "editing_rules": [
                "Scene 1은 1.5초 안에 핵심 훅을 보여줍니다.",
                "Scene 2는 문제만 설명하고 proof 행동을 섞지 않습니다.",
                "Scene 3은 실제 근거 장면만 보여줍니다.",
                "Scene 4는 CTA 문장과 행동 화면만 남깁니다.",
            ],
            "scene_emphasis": {
                "hook": hook_point,
                "problem": story_direction,
                "proof": proof_source,
                "cta": cta_goal,
            },
            "execution_guardrails": [
                "Scene 1~4의 역할을 합치지 않습니다.",
                "자막과 오디오는 같은 문장을 그대로 반복하지 않습니다.",
                "CTA scene에는 조리/시연/proof 행동을 넣지 않습니다.",
                *(
                    ["structure_transfer에서는 reference scene과 silent gap beat를 병합하지 않습니다."]
                    if reference_transfer.get("reference_usage_mode") == "structure_transfer"
                    else []
                ),
            ],
            "reference_transfer": reference_transfer,
        }

    def _script_blueprint(
        self,
        *,
        product_name: str,
        hook_point: str,
        story_direction: str,
        core_message: str,
        proof_source: str,
        cta_goal: str,
        target_reaction: str,
        reference_transfer: dict[str, Any],
        script_outline: list[dict[str, Any]],
        hook_line_candidates: list[str],
    ) -> dict[str, Any]:
        return {
            "hook_line_candidates": hook_line_candidates,
            "beat_script_outline": script_outline,
            "cta_variants": [cta_goal, f"{cta_goal}하고 나중에 따라 해보세요."],
            "message_ladder": {
                "hook": hook_point,
                "problem": story_direction,
                "proof": proof_source,
                "cta": cta_goal,
            },
            "subtitle_keywords": dedupe([product_name, hook_point, core_message, proof_source, cta_goal])[:6],
            "proof_bridge_lines": [f"{proof_source}를 화면으로 보여줘 '{core_message}'를 증명합니다."],
            "tone_anchors": [target_reaction, "레퍼런스 구조 기반", "사용자 답변 직접 반영"],
            "risk_watchouts": ["레퍼런스 문구 복제 금지", "씬별 역할 중복 금지"],
            "reference_transfer": reference_transfer,
        }

    def _planning_trace(
        self,
        selection_policy: dict[str, Any],
        filming_blueprint: dict[str, Any],
        script_blueprint: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "fast_finalize": True,
            "skipped_llm_stages": [
                "reference_forensics",
                "selection_policy",
                "angle_explorer",
                "angle_judge",
                "blueprint_builder",
                "quality_critic",
                "execution_polish",
                "clarifying_question_polish",
            ],
            "critic_bundle": {},
            "critic_arbitration": {
                "approval_blockers": [],
                "execution_must_haves": list(filming_blueprint["execution_guardrails"]),
                "risk_watchouts": list(script_blueprint["risk_watchouts"]),
                "summary": "fast finalize contract generated deterministic product promotion artifacts.",
            },
            "repair_summaries": [],
            "execution_polish_summary": "",
            "selection_profile": {
                "preferred_dimensions": selection_policy["preferred_dimensions"],
                "avoided_dimensions": selection_policy["avoided_dimensions"],
                "dimension_strengths": selection_policy["dimension_strengths"],
                "dimension_priorities": selection_policy["dimension_priorities"],
            },
        }

    def _reference_card(
        self,
        dimension_id: str,
        label: str,
        evidence: str,
        application_rule: str,
        priority: int,
    ) -> dict[str, Any]:
        return {
            "dimension_id": dimension_id,
            "label": label,
            "action": "adapt",
            "priority": priority,
            "rationale": evidence,
            "evidence": [evidence],
            "application_rule": application_rule,
            "copy_risk": "문구는 복제하지 않고 현재 상품/사용자 답변 기준으로 새로 작성합니다.",
        }

    def _storyboard_beat(
        self,
        *,
        beat_id: str,
        role: str,
        visual: str,
        spoken: str,
        subtitle: str,
        goal: str,
        rationale: str,
        reference_mapping: str,
        must_show: list[str],
        must_say: list[str],
        reference_dimensions: list[str],
        proof_insertion: str = "",
    ) -> dict[str, Any]:
        line_budget = {"hook": 34, "problem": 36, "proof": 34, "cta": 30}.get(role, 34)
        subtitle_budget = {"hook": 16, "problem": 18, "proof": 16, "cta": 16}.get(role, 16)
        safe_proof = proof_insertion if role == "proof" else ""
        return {
            "beat_id": beat_id,
            "beat_goal": goal,
            "visual_intent": visual,
            "spoken_intent": budget_display_text(spoken, line_budget),
            "subtitle_intent": budget_display_text(subtitle, subtitle_budget),
            "proof_insertion": safe_proof,
            "transition_rule": "hold" if role == "cta" else "hard_cut",
            "reference_dimensions": reference_dimensions,
            "must_show": must_show,
            "must_say": must_say,
            "emotion_target": {
                "hook": "호기심",
                "problem": "공감",
                "proof": "납득",
                "cta": "즉시 행동",
            }.get(role, "이해"),
            "retention_trigger": {
                "hook": "첫 장면 정지",
                "problem": "문제 공감",
                "proof": "화면 근거",
                "cta": "행동 문장",
            }.get(role, "흐름 유지"),
            "proof_requirement": safe_proof,
            "forbidden_moves": ["레퍼런스 문구 복제 금지", *self._role_forbidden_moves(role)],
            "line_budget_chars": line_budget,
            "subtitle_budget_chars": subtitle_budget,
        }

    def _structure_role(self, *, scene: dict[str, Any], index: int, total: int) -> str:
        raw = str(scene.get("role") or scene.get("scene_role") or "").strip().lower()
        if index == 1:
            return "hook"
        if index == total:
            return "cta"
        if "proof" in raw or "evidence" in raw or "근거" in raw:
            return "proof"
        if "demo" in raw or "시연" in raw:
            return "demo"
        if "problem" in raw or "문제" in raw:
            return "problem"
        return "demo" if index <= max(2, total // 2) else "proof"

    def _structure_spoken(
        self,
        *,
        role: str,
        hook_point: str,
        story_direction: str,
        core_message: str,
        proof_source: str,
        cta_goal: str,
    ) -> str:
        if role == "hook":
            return f"{hook_point}, 바로 보여드릴게요."
        if role == "problem":
            return f"흐름은 {story_direction}입니다."
        if role == "proof":
            return f"{proof_source}로 확인하세요."
        if role == "cta":
            return f"마지막은 {cta_goal}입니다."
        return core_message

    def _structure_subtitle(
        self,
        *,
        role: str,
        hook_point: str,
        core_message: str,
        proof_source: str,
        cta_goal: str,
    ) -> str:
        if role == "hook":
            return hook_point
        if role == "proof":
            return proof_source
        if role == "cta":
            return cta_goal
        return core_message

    def _role_forbidden_moves(self, role: str) -> list[str]:
        if role == "hook":
            return ["첫 장면에서 긴 설명 금지"]
        if role == "problem":
            return ["초반 문제 없이 근거만 제시 금지"]
        if role == "proof":
            return ["근거 없는 과장 금지"]
        if role == "cta":
            return ["모호한 행동 유도 금지"]
        return ["generic 문장 금지"]
