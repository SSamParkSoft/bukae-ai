"""
Epic 4 Node: Analyzer Node (분석가 봇)
=====================================
유저가 던져준 '상품 요약서'와 Epic 3가 뱉어낸 '13대 지표'를 비교하여 
영상 기획의도에 모자란 부분(Gap)을 짚어내는 랭그래프의 첫 번째 관문입니다.

[Prompt Engineering Target]
- 150만 유튜버의 메인 PD 페르소나 부여
"""
import json
import numpy as np
from src.utils.status_logger import logger
from src.agent.graph_state import AgentState
from src.agent.sanitized_context import build_fact_record_context
from src.agent.interview_slots import (
    analyze_brief_review_feedback,
    build_decision_cards,
    build_creative_brief,
    create_trace_entry,
    extract_product_name_from_info,
    normalize_open_decisions,
    normalize_required_slots,
    slot_label,
)
from src.agent.llm_client import llm_client
from src.agent.planning_schema import build_planning_state_payload
from src.pipeline.analysis_quality import (
    build_benchmark_dna_from_analysis,
    infer_face_presence,
    summarize_analysis_evidence,
)

_ALLOWED_VIDEO_TYPES = {
    "상품홍보",
    "개인브랜딩",
    "일상브이로그",
    "정보튜토리얼",
    "후기리뷰",
    "엔터테인먼트",
    "이벤트장소홍보",
    "미분류",
}
_MAX_MISSING_GAPS = 4

class NumpyEncoder(json.JSONEncoder):
    """Numpy 타입 직렬화 지원을 위한 커스텀 인코더"""
    def default(self, obj):
        if isinstance(obj, np.integer):
            return int(obj)
        elif isinstance(obj, np.floating):
            return float(obj)
        elif isinstance(obj, np.ndarray):
            return obj.tolist()
        return super(NumpyEncoder, self).default(obj)

async def analyze_gap_node(state: AgentState) -> AgentState:
    """
    LangGraph 흐름 속 첫 번째 단계.
    입력된 State에서 skeleton_data와 product_info를 꺼내 Gemini에게 분석을 맡깁니다.
    """
    job_id = state.get("job_id", "unknown")
    logger.info(f"[{job_id}] 🤖 [Analyzer Node] 기획 의도 갭(Gap) 분석 시작...")
    
    # 1. 프롬프트 구성을 위한 데이터 문자열화
    # 원본 skeleton_data를 변경하지 않도록 복사본을 사용합니다.
    skeleton_data_raw = state.get("skeleton_data", {})
    
    # [핵심] LLM 판단에 의존하지 않고 Python 코드에서 직접 인물 검출 persistence를 읽어
    # face_appears_in_video 플래그를 계산합니다. (얼굴 질문 조건부 로직 안정화)
    vision_metrics = skeleton_data_raw.get("vision_metrics", {})
    person_ratio = vision_metrics.get("person_ratio", 0.0)
    face_appears_in_video, face_presence_evidence = infer_face_presence(vision_metrics)
    skeleton_for_llm = dict(skeleton_data_raw)
    skeleton_for_llm["face_appears_in_video"] = face_appears_in_video
    skeleton_for_llm["face_presence_evidence"] = face_presence_evidence
    benchmark_profile = skeleton_data_raw.get("benchmark_profile", {})
    analysis_evidence_summary = summarize_analysis_evidence(skeleton_for_llm)
    logger.info(
        f"[{job_id}] 🤖 [Analyzer Node] 얼굴 출현 플래그: face_appears_in_video={face_appears_in_video} "
        f"(person_ratio={person_ratio:.3f}, evidence={face_presence_evidence})"
    )

    skeleton_dump = json.dumps(build_fact_record_context("benchmark_skeleton", skeleton_for_llm), ensure_ascii=False, indent=2, cls=NumpyEncoder)
    product_dump = json.dumps(build_fact_record_context("product_info", state.get("product_info", {})), ensure_ascii=False, indent=2, cls=NumpyEncoder)
    chat_dump = json.dumps(build_fact_record_context("chat_history", state.get("chat_history", [])), ensure_ascii=False, indent=2, cls=NumpyEncoder)
    filled_slots = dict(state.get("filled_slots", {}))
    slot_preferences = dict(state.get("slot_preferences", {}))
    
    # 2. 프롬프트 로딩 및 구성
    prompt_data = llm_client.load_prompt("analyzer_prompt")
    system_instruction = prompt_data.get("system_instruction", "")
    
    prompt = prompt_data.get("prompt_template", "").format(
        product_dump=product_dump,
        chat_dump=chat_dump,
        skeleton_dump=skeleton_dump
    )
    
    # 3. JSON-Schema 강제 (Gemini API의 response_schema 스펙에 맞춤)
    # reasoning 문자열을 강제하여 Chain-of-Thought 효과를 극대화합니다.
    schema = {
        "type": "object",
        "properties": {
            "reasoning": {
                "type": "string",
                "description": "클라이언트가 제공한 상품 정보와 원본 데이터를 비교했을 때, 어떤 부분이 부족하고 왔 저 질문들을 도출해야 하는지 3~4문장으로 심도 있게 독백하듯 분석해줘."
            },
            "video_analysis_summary": {
                "type": "string",
                "description": (
                    "벤치마킹 영상의 특성을 유저에게 쉽고 분명하게 설명하는 마크다운 리포트 텍스트.\n"
                    "토스식 UX writing처럼 짧은 문장과 쉬운 한국어를 쓰고, 과한 수식은 금지한다.\n"
                    "아래 구조(마크다운 헤딩)를 반드시 지켜서 작성해줘:\n\n"
                    "### 📝 핵심 요약\n(영상의 타겟과 목적, 전체적인 주제에 대해 gemini_vision_analysis의 core_summary를 기반으로 요약)\n\n"
                    "### ⏱️ 첫 3초 시선 강탈 전략 (Hook)\n(hook_strategy 내용 묘사)\n\n"
                    "### 📖 스토리 전개 구성 (Plot)\n(story_structure 내용 묘사)\n\n"
                    "### ✂️ 편집 및 연출 포인트 (Editing)\n(video_type, visual_style, 컷 속도, 자막 배치, detected_elements 등 시각 요소 분석.\n*주의*: 나레이션 방식을 묘사할 때는 Vision의 추측값이 아니라 반드시 content_classification.voice_type 값을 최우선으로 신뢰해. human_voice라면 '유튜버의 실제 목소리를 활용한 나레이션'이라고 묘사해)\n\n"
                    "### 🎯 핵심 타겟층 및 바이럴 포인트\n(estimated_audience, viral_elements, 영상 트렌드(grounding_insight)를 종합하여 왜 이 영상이 알고리즘에서 흥행했는지 분석)\n\n"
                    "🚨[중요 제약사항]🚨\n"
                    "- 텍스트를 강조할 때 마크다운 볼드체 기호(**)를 절대 사용하지 마. 글씨가 굵게 나오는 것을 금지해."
                )
            },
            "missing_gaps": {
                "type": "array",
                "description": "유저에게 물어봐야 할 구체적인 기획 누락 요소들의 목록",
                "items": {"type": "string"}
            },
            "is_final_confirm_done": {
                "type": "boolean",
                "description": "유저의 채팅 기록을 보았을 때, 유저가 '더 추가할 내용이나 강조할 요소가 없다'고 명시적으로 대답했거나 인터븷을 끝내길 원한다면 true, 아니면 false"
            },
            "video_type": {
                "type": "string",
                "description": (
                    "영상 콘텐츠 유형을 아래 7가지 중 정확히 하나로만 분류해. "
                    "product_info와 chat_history를 종합해 판단하되, 아직 파악이 불가능하면 '미분류'로 설정:\n"
                    "상품홍보: 제품/서비스를 판매 목적으로 소개\n"
                    "개인브랜딩: 본인 자신이 주제 (유튜버, 강사, 크리에이터 등)\n"
                    "일상브이로그: 일상 기록, 여행, 반려동물 등\n"
                    "정보튜토리얼: 지식 전달, 레시피, 운동 루틴, 교육\n"
                    "후기리뷰: 직접 사용 경험 기반 추천/비추천\n"
                    "엔터테인먼트: 개그, 밈, 챌린지, 트렌드, 댄스/퍼포먼스\n"
                    "이벤트장소홍보: 팝업, 카페, 전시회, 공연 등 오프라인 장소/행사"
                )
            },
            "required_slots": {
                "type": "array",
                "items": {"type": "string"},
                "description": "이 기획을 완성하기 위해 인터뷰에서 반드시 채워야 할 슬롯 이름 목록"
            },
            "interview_strategy": {
                "type": "string",
                "description": "인터뷰를 어떤 배치로 진행해야 하는지에 대한 짧은 전략 메모"
            }
        },
        "required": [
            "reasoning",
            "video_analysis_summary",
            "missing_gaps",
            "is_final_confirm_done",
            "video_type",
            "required_slots",
            "interview_strategy",
        ]
    }
    
    try:
        response_data = await llm_client.generate_json_structured_async(
            system_instruction=system_instruction,
            prompt=prompt,
            schema=schema,
            route="quality",
        )
        
        gaps = _normalize_missing_gaps(response_data.get("missing_gaps", []))
        reasoning = response_data.get("reasoning", "")
        is_final_confirm_done = bool(state.get("is_final_confirm_done")) or response_data.get("is_final_confirm_done", False)
        video_type = _normalize_video_type(response_data.get("video_type", "미분류"))
        voice_type = skeleton_data_raw.get("content_classification", {}).get("voice_type")
        benchmark_dna = dict(
            skeleton_data_raw.get("benchmark_dna", {})
            or build_benchmark_dna_from_analysis(
                benchmark_profile=benchmark_profile,
                content_classification=skeleton_data_raw.get("content_classification", {}),
                gemini_vision_analysis=skeleton_data_raw.get("gemini_vision_analysis", {}),
                face_appears_in_video=face_appears_in_video,
            )
        )
        inferred_slots = _infer_slots_from_context(
            video_type=video_type,
            filled_slots=filled_slots,
            slot_preferences=slot_preferences,
            product_info=state.get("product_info", {}),
            skeleton_data=skeleton_data_raw,
            benchmark_dna=benchmark_dna,
        )
        merged_filled_slots = dict(filled_slots)
        merged_filled_slots.update({k: v for k, v in inferred_slots.items() if v is not None and not merged_filled_slots.get(k)})
        required_slots = normalize_required_slots(
            response_data.get("required_slots", []),
            video_type=video_type,
            has_product_info=_has_structured_product_identity(state.get("product_info", {})),
            face_appears_in_video=face_appears_in_video,
            voice_type=voice_type,
        )
        required_slots = _relax_optional_product_slots(
            required_slots=required_slots,
            video_type=video_type,
            filled_slots=merged_filled_slots,
            product_info=state.get("product_info", {}),
        )
        candidate_angles = _build_candidate_angles(
            video_type=video_type,
            benchmark_dna=benchmark_dna,
            filled_slots=merged_filled_slots,
            product_info=state.get("product_info", {}),
        )
        creative_brief = build_creative_brief(
            video_type=video_type,
            filled_slots=merged_filled_slots,
            benchmark_dna=benchmark_dna,
            product_info=state.get("product_info", {}),
            candidate_angles=candidate_angles,
        )
        open_decisions = normalize_open_decisions(
            _build_open_decisions(
                required_slots=required_slots,
                filled_slots=merged_filled_slots,
                slot_preferences=slot_preferences,
                video_type=video_type,
            )
        )
        decision_cards = build_decision_cards(
            required_slots=required_slots,
            filled_slots=merged_filled_slots,
            open_decisions=open_decisions,
            slot_preferences=slot_preferences,
        )
        gaps = _normalize_missing_gaps(
            [decision.get("question") or decision.get("reason") or decision.get("slot", "") for decision in open_decisions]
        ) or gaps
        interview_strategy = response_data.get("interview_strategy", "").strip()
        # 벤치마킹 영상 분석 요약 (Gemini가 생성, 없으면 빈 문자열로 처리)
        video_analysis_summary = response_data.get("video_analysis_summary", "")
        planning_updates = build_planning_state_payload(
            {
                **state,
                "video_type": video_type,
                "analysis_evidence_summary": analysis_evidence_summary,
                "required_slots": required_slots,
                "filled_slots": merged_filled_slots,
                "benchmark_dna": benchmark_dna,
                "candidate_angles": candidate_angles,
                "creative_brief": creative_brief,
                "decision_cards": decision_cards,
                "open_decisions": open_decisions,
                "interview_plan": interview_strategy,
                "missing_gaps": gaps,
            }
        )

        logger.info(f"[{job_id}] 🤖 [Analyzer Node] 분석 추론(CoT): {reasoning}")
        logger.info(f"[{job_id}] 🤖 [Analyzer Node] 발견된 기획 Gap: {len(gaps)}건, video_type: {video_type}, 최종 확인 완료: {is_final_confirm_done}")

        # 인터뷰 시작 전에 벤치마킹 영상 분석 요약을 유저에게 먼저 SSE로 Push합니다.
        # 유저가 영상 분석 결과를 먼저 확인한 뒤 질문을 받을 수 있어 UX가 크게 개선됩니다.
        # 첫 번째 분석 턴(chat_history가 비어있을 때)에만 요약 표시 (루프 재진입 시 중복 방지)
        if video_analysis_summary and not state.get("chat_history"):
            from src.utils.status_logger import status_logger
            status_logger.push_log(
                job_id=job_id,
                stage="VIDEO_ANALYZED",
                message=f"🎬 벤치마킹 영상 분석 결과:\n\n{video_analysis_summary}",
                extra_data={
                    "state_snapshot": {
                        "skeletonData": state.get("skeleton_data", {}),
                        "productInfo": state.get("product_info", {}),
                        "chatHistory": state.get("chat_history", []),
                        "videoAnalysisSummary": video_analysis_summary,
                        "videoType": video_type,
                        "benchmarkProfile": benchmark_profile,
                        "analysisEvidenceSummary": analysis_evidence_summary,
                        "missingGaps": gaps,
                        "faceAppearsInVideo": skeleton_for_llm["face_appears_in_video"],
                        "isFinalConfirmDone": is_final_confirm_done,
                        "requiredSlots": required_slots,
                        "filledSlots": merged_filled_slots,
                        "slotPreferences": slot_preferences,
                        "benchmarkDna": benchmark_dna,
                        "candidateAngles": candidate_angles,
                        "creativeBrief": creative_brief,
                        "runMetadata": state.get("run_metadata", {}),
                        "factGraph": state.get("fact_graph", {}),
                        "nodeReports": state.get("node_reports", []),
                        "reviewReports": state.get("review_reports", []),
                        "productFacts": state.get("product_facts", {}),
                        "sessionMemory": state.get("session_memory", {}),
                        "longTermMemory": state.get("long_term_memory", {}),
                        "brandPersona": state.get("brand_persona", {}),
                        "planningMode": state.get("planning_mode"),
                        "promptBundleVersion": state.get("prompt_bundle_version"),
                        "modelRouteVersion": state.get("model_route_version"),
                        "decisionCards": decision_cards,
                        "openDecisions": open_decisions,
                        "interviewPlan": interview_strategy,
                        "planningInput": planning_updates["planning_input_payload"],
                        "planningOutput": planning_updates["planning_output_payload"],
                        "planningStatus": planning_updates["planning_status"],
                        "clarifyingQuestions": planning_updates["clarifying_questions"],
                        "updatedAdaptationRules": planning_updates["updated_adaptation_rules"],
                        "updatedRiskReport": planning_updates["updated_risk_report"],
                        "planningSummary": planning_updates["planning_summary"],
                        "readyForApproval": planning_updates["ready_for_approval"],
                        "briefReviewDone": state.get("brief_review_done", False),
                        "traceLog": list(state.get("trace_log", []))
                        + [
                            create_trace_entry(
                                "ANALYZER_RESULT",
                                video_type=video_type,
                                required_slots=required_slots,
                                missing_gaps=gaps,
                                candidate_angles=candidate_angles,
                            )
                        ],
                    }
                },
            )
            logger.info(f"[{job_id}] 🎬 [Analyzer Node] 벤치마킹 영상 분석 요약 SSE Push 완료")

        # State 업데이트 반환: face, video_type, 분석 요약 모두 저장하여 generator_node까지 전파
        return {
            "missing_gaps": gaps,
            "is_final_confirm_done": is_final_confirm_done,
            "face_appears_in_video": skeleton_for_llm["face_appears_in_video"],
            "video_type": video_type,
            "video_analysis_summary": video_analysis_summary,
            "analysis_evidence_summary": analysis_evidence_summary,
            "required_slots": required_slots,
            "filled_slots": merged_filled_slots,
            "benchmark_dna": benchmark_dna,
            "candidate_angles": candidate_angles,
            "creative_brief": creative_brief,
            "decision_cards": decision_cards,
            "open_decisions": open_decisions,
            "interview_plan": interview_strategy,
            **planning_updates,
            "trace_log": [
                create_trace_entry(
                    "ANALYZER_RESULT",
                    video_type=video_type,
                    required_slots=required_slots,
                    missing_gaps=gaps,
                    candidate_angles=candidate_angles,
                    evidence_headline=analysis_evidence_summary.get("headline"),
                )
            ],
        }
        
    except Exception as e:
        logger.error(f"[{job_id}] 🤖 [Analyzer Node] 분석 과정 에러: {e}")
        # 오류 발생 시 빈 배열 반환하여 다음 노드(제작자)로 패스 스루 되도록 함
        return {
            "missing_gaps": [],
            "is_final_confirm_done": False,
            "face_appears_in_video": False,
            "video_type": "미분류",
            "analysis_evidence_summary": None,
            "required_slots": [],
            "benchmark_dna": {},
            "candidate_angles": [],
            "creative_brief": {},
            "decision_cards": [],
            "open_decisions": [],
            "interview_plan": "",
        }


def delta_plan_node(state: AgentState) -> AgentState:
    job_id = state.get("job_id", "unknown")
    logger.info(f"[{job_id}] 🧭 [Delta Planner] 기존 benchmark 분석을 재사용해 다음 decision만 재계산합니다.")

    skeleton_data_raw = state.get("skeleton_data", {})
    filled_slots = dict(state.get("filled_slots", {}))
    slot_preferences = dict(state.get("slot_preferences", {}))
    face_appears_in_video = state.get("face_appears_in_video")
    if face_appears_in_video is None:
        face_appears_in_video, _ = infer_face_presence(skeleton_data_raw.get("vision_metrics", {}))

    raw_video_type = filled_slots.get("video_type") or state.get("video_type", "미분류")
    video_type = _normalize_video_type(str(raw_video_type))
    voice_type = skeleton_data_raw.get("content_classification", {}).get("voice_type")
    benchmark_dna = dict(
        state.get("benchmark_dna", {})
        or skeleton_data_raw.get("benchmark_dna", {})
        or build_benchmark_dna_from_analysis(
            benchmark_profile=skeleton_data_raw.get("benchmark_profile", {}),
            content_classification=skeleton_data_raw.get("content_classification", {}),
            gemini_vision_analysis=skeleton_data_raw.get("gemini_vision_analysis", {}),
            face_appears_in_video=face_appears_in_video,
        )
    )
    analysis_evidence_summary = state.get("analysis_evidence_summary") or summarize_analysis_evidence(skeleton_data_raw)
    brief_review_feedback = " ".join(str(state.get("brief_review_feedback") or "").strip().split())
    brief_review_feedback_analysis = state.get("brief_review_feedback_analysis")
    if brief_review_feedback_analysis is None and brief_review_feedback:
        brief_review_feedback_analysis = analyze_brief_review_feedback(brief_review_feedback)
    inferred_slots = _infer_slots_from_context(
        video_type=video_type,
        filled_slots=filled_slots,
        slot_preferences=slot_preferences,
        product_info=state.get("product_info", {}),
        skeleton_data=skeleton_data_raw,
        benchmark_dna=benchmark_dna,
    )
    merged_filled_slots = dict(filled_slots)
    merged_filled_slots.update({k: v for k, v in inferred_slots.items() if v is not None and not merged_filled_slots.get(k)})
    required_slots = normalize_required_slots(
        state.get("required_slots", []),
        video_type=video_type,
        has_product_info=_has_structured_product_identity(state.get("product_info", {})),
        face_appears_in_video=face_appears_in_video,
        voice_type=voice_type,
    )
    required_slots = _relax_optional_product_slots(
        required_slots=required_slots,
        video_type=video_type,
        filled_slots=merged_filled_slots,
        product_info=state.get("product_info", {}),
    )
    required_slots = _merge_feedback_reopened_slots(
        required_slots=required_slots,
        feedback_analysis=brief_review_feedback_analysis,
    )
    candidate_angles = _build_candidate_angles(
        video_type=video_type,
        benchmark_dna=benchmark_dna,
        filled_slots=merged_filled_slots,
        product_info=state.get("product_info", {}),
    )
    creative_brief = build_creative_brief(
        video_type=video_type,
        filled_slots=merged_filled_slots,
        benchmark_dna=benchmark_dna,
        product_info=state.get("product_info", {}),
        candidate_angles=candidate_angles,
    )
    open_decisions = normalize_open_decisions(
        _build_open_decisions(
            required_slots=required_slots,
            filled_slots=merged_filled_slots,
            slot_preferences=slot_preferences,
            video_type=video_type,
            brief_review_feedback=brief_review_feedback,
            feedback_analysis=brief_review_feedback_analysis,
        )
    )
    decision_cards = build_decision_cards(
        required_slots=required_slots,
        filled_slots=merged_filled_slots,
        open_decisions=open_decisions,
        slot_preferences=slot_preferences,
    )
    gaps = _normalize_missing_gaps(
        [decision.get("question") or decision.get("reason") or decision.get("slot", "") for decision in open_decisions]
    )
    planning_updates = build_planning_state_payload(
        {
            **state,
            "missing_gaps": gaps,
            "face_appears_in_video": face_appears_in_video,
            "video_type": video_type,
            "analysis_evidence_summary": analysis_evidence_summary,
            "required_slots": required_slots,
            "filled_slots": merged_filled_slots,
            "benchmark_dna": benchmark_dna,
            "candidate_angles": candidate_angles,
            "creative_brief": creative_brief,
            "decision_cards": decision_cards,
            "open_decisions": open_decisions,
            "brief_review_feedback": brief_review_feedback,
            "brief_review_feedback_analysis": brief_review_feedback_analysis,
        }
    )

    logger.info(
        f"[{job_id}] 🧭 [Delta Planner] video_type={video_type}, open_decisions={len(open_decisions)}, required_slots={len(required_slots)}"
    )
    return {
        "missing_gaps": gaps,
        "face_appears_in_video": face_appears_in_video,
        "video_type": video_type,
        "analysis_evidence_summary": analysis_evidence_summary,
        "required_slots": required_slots,
        "filled_slots": merged_filled_slots,
        "benchmark_dna": benchmark_dna,
        "candidate_angles": candidate_angles,
        "creative_brief": creative_brief,
        "decision_cards": decision_cards,
        "open_decisions": open_decisions,
        "brief_review_feedback": brief_review_feedback,
        "brief_review_feedback_analysis": brief_review_feedback_analysis,
        **planning_updates,
        "trace_log": [
            create_trace_entry(
                "DELTA_PLANNER_RESULT",
                video_type=video_type,
                open_decision_count=len(open_decisions),
                required_slots=required_slots,
            )
        ],
    }


def _normalize_video_type(raw_video_type: str | None) -> str:
    normalized = (raw_video_type or "미분류").strip()
    return normalized if normalized in _ALLOWED_VIDEO_TYPES else "미분류"


def _normalize_missing_gaps(raw_gaps: list[str] | None) -> list[str]:
    ordered = []
    seen = set()
    for gap in raw_gaps or []:
        normalized = str(gap).strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        ordered.append(normalized)
        if len(ordered) >= _MAX_MISSING_GAPS:
            break
    return ordered


def _build_benchmark_dna(skeleton_data: dict, face_appears_in_video: bool) -> dict:
    benchmark_profile = skeleton_data.get("benchmark_profile", {})
    content_classification = skeleton_data.get("content_classification", {})
    gemini_vision_analysis = skeleton_data.get("gemini_vision_analysis", {})
    voice_type = content_classification.get("voice_type", "unknown")
    pacing_cluster = benchmark_profile.get("pacing_cluster", "balanced_pacing")
    subtitle_cluster = benchmark_profile.get("subtitle_cluster", "visual_led")
    narration_cluster = benchmark_profile.get("narration_cluster", "music_or_visual_first")

    return {
        "hook_model": _compact_hook_model(gemini_vision_analysis.get("hook_strategy", "")),
        "story_arc": gemini_vision_analysis.get("story_structure", ""),
        "edit_rhythm": pacing_cluster,
        "subtitle_style": subtitle_cluster,
        "subtitle_density": "dense" if subtitle_cluster == "text_driven" else "balanced",
        "voice_style": voice_type,
        "visual_formula": gemini_vision_analysis.get("visual_style", ""),
        "face_presence_model": "face-led" if face_appears_in_video else "product-led",
        "reference_content_type": gemini_vision_analysis.get("detected_content_type", ""),
        "narration_cluster": narration_cluster,
        "proof_style": _infer_proof_style(gemini_vision_analysis, subtitle_cluster),
        "cta_style": _infer_cta_style(gemini_vision_analysis, content_classification),
        "reference_risk_level": _infer_reference_risk_level(gemini_vision_analysis, skeleton_data),
        "public_figure_context": _infer_public_figure_context(gemini_vision_analysis, skeleton_data),
    }


def _infer_slots_from_context(
    *,
    video_type: str,
    filled_slots: dict,
    slot_preferences: dict,
    product_info: dict,
    skeleton_data: dict,
    benchmark_dna: dict,
) -> dict:
    inferred: dict[str, object] = {}
    content_classification = skeleton_data.get("content_classification", {})
    benchmark_profile = skeleton_data.get("benchmark_profile", {})

    for slot, preference in slot_preferences.items():
        if slot in filled_slots:
            continue
        if preference.get("decision_mode") != "agent_suggested":
            continue

        if slot == "target_audience":
            inferred[slot] = (
                product_info.get("target_audience")
                or skeleton_data.get("gemini_vision_analysis", {}).get("estimated_audience")
                or _infer_target_audience(video_type, content_classification, benchmark_profile)
            )
        elif slot == "style_preference":
            inferred[slot] = _infer_style_preference(benchmark_dna)
        elif slot == "cta_intent":
            inferred[slot] = _infer_cta(video_type)
        elif slot == "core_message":
            core_message = _infer_core_message(video_type, product_info)
            if core_message:
                inferred[slot] = core_message

    return inferred


def _infer_target_audience(video_type: str, content_classification: dict, benchmark_profile: dict) -> str:
    estimated = (content_classification.get("estimated_audience") or "").strip()
    if estimated:
        return estimated

    if video_type == "상품홍보":
        return "청소 편의성과 가성비에 민감한 20~40대 실사용자"
    if video_type == "정보튜토리얼":
        return "짧은 시간에 핵심 정보만 빠르게 얻고 싶은 실전형 시청자"
    if video_type == "개인브랜딩":
        return "전문성과 캐릭터를 동시에 보고 싶은 잠재 팔로워"
    return benchmark_profile.get("profile_summary", "") or "레퍼런스 영상 문법에 익숙한 숏폼 시청자"


def _infer_style_preference(benchmark_dna: dict) -> str:
    pace = benchmark_dna.get("edit_rhythm", "balanced_pacing")
    subtitle = benchmark_dna.get("subtitle_style", "visual_led")
    return f"{pace} 기반의 빠른 템포와 {subtitle} 자막 문법을 살린 숏폼 스타일"


def _infer_cta(video_type: str) -> str:
    if video_type == "상품홍보":
        return "구매 전환이 일어나도록 장점 직후에 행동 유도"
    if video_type == "이벤트장소홍보":
        return "방문 욕구를 만들고 일정/장소 확인 행동 유도"
    return "영상 말미에 저장/팔로우/댓글 같은 가벼운 반응 유도"


def _infer_core_message(video_type: str, product_info: dict) -> str:
    product_hint = extract_product_name_from_info(product_info) or _clean_product_hint(product_info.get("client_request"))
    if not product_hint and video_type == "미분류":
        return ""
    if not product_hint:
        return ""
    if video_type == "상품홍보":
        return f"{product_hint}가 해결해 주는 가장 큰 변화 한 가지를 강하게 전달"
    if video_type == "정보튜토리얼":
        return f"{product_hint}와 관련해 시청자가 바로 써먹을 수 있는 한 가지 핵심 팁"
    return f"{product_hint}만의 핵심 매력을 짧고 강하게 각인"


def _build_candidate_angles(
    *,
    video_type: str,
    benchmark_dna: dict,
    filled_slots: dict,
    product_info: dict,
) -> list[str]:
    product_name = _clean_product_hint(filled_slots.get("product_name")) or extract_product_name_from_info(product_info)
    target_audience = _normalize_target_audience_hint(filled_slots.get("target_audience")) or "핵심 타겟 시청자"
    hook_model = benchmark_dna.get("hook_model") or "문제 제기형 훅"
    product_problem = _clean_product_hint(filled_slots.get("product_problem"))
    product_proof = _clean_product_hint(filled_slots.get("product_proof"))
    core_message = _clean_product_hint(filled_slots.get("core_message"))

    angles: list[str] = []
    if product_name and product_problem:
        angles.append(
            f"{hook_model}을 앞세워 {target_audience}이 겪는 '{product_problem}'를 먼저 꺼낸 뒤 {product_name} 해결책으로 수렴"
        )
    elif core_message:
        angles.append(
            f"{hook_model}을 앞세워 {target_audience}이 바로 멈춰 보게 만들고 '{core_message}' 메시지를 짧게 각인"
        )
    else:
        angles.append(
            f"{hook_model}을 앞세워 {target_audience}이 바로 멈춰 보게 만들고, 전하려는 메시지를 한 문장으로 압축"
        )

    if product_name:
        angles.append(f"벤치마크의 템포를 유지하되 {product_name}의 차별 포인트를 3컷 안에 압축 노출")
    elif core_message:
        angles.append(f"벤치마크의 템포를 유지하되 '{core_message}' 메시지를 3컷 안에 압축 노출")
    else:
        angles.append("벤치마크의 템포를 유지하되 창작자 고유 메시지를 3컷 안에 압축 노출")
    proof_style = benchmark_dna.get("proof_style", "")
    cta_style = benchmark_dna.get("cta_style", "")
    if proof_style:
        if product_name:
            angles.append(f"{proof_style} 방식으로 근거를 보여 주되 {product_name}의 핵심 장점을 한 컷에 바로 연결")
        elif core_message:
            angles.append(f"{proof_style} 방식으로 근거를 보여 주되 '{core_message}' 메시지를 한 컷에 바로 연결")

    if video_type == "상품홍보":
        if product_name:
            angles.append(f"{product_name} 사용 전/후 체감 변화를 짧은 비교 구조로 설계")
        if product_proof:
            subject = product_name or "핵심 장점"
            angles.append(f"{product_proof} 근거를 빠른 자막과 클로즈업 컷으로 먼저 각인해 {subject} 신뢰도를 끌어올림")
    elif video_type == "정보튜토리얼":
        if product_name:
            angles.append(f"{product_name} 관련 핵심 팁을 '몰랐죠?' 유형의 정보형 훅으로 전개")
        elif core_message:
            angles.append(f"'{core_message}'를 '몰랐죠?' 유형의 정보형 훅으로 전개")
    else:
        if product_name:
            angles.append(f"{product_name}의 매력을 벤치마크 리듬에 맞춘 인물/제품 교차 컷으로 전달")
        elif core_message:
            angles.append(f"'{core_message}' 메시지를 벤치마크 리듬에 맞춘 인물/텍스트 교차 컷으로 전달")
        else:
            angles.append("벤치마크 리듬에 맞춘 인물/텍스트 교차 컷으로 메시지를 전달")

    if cta_style:
        angles.append(f"{cta_style} 흐름을 참고하되 유저 콘텐츠에 맞는 CTA로 순화")
    return angles[:3]


def _build_open_decisions(
    *,
    required_slots: list[str],
    filled_slots: dict,
    slot_preferences: dict,
    video_type: str,
    brief_review_feedback: str = "",
    feedback_analysis: dict | None = None,
) -> list[dict]:
    question_map = {
        "face_plan": "얼굴 노출 방식은 벤치마킹처럼 직접 등장할지, 제품/손 위주로 갈지 정해야 합니다.",
        "narration_type": "나레이션을 직접 녹음할지 AI TTS로 갈지 확정이 필요합니다.",
        "target_duration_sec": "몇 초 길이로 설계할지 정해야 씬 수와 대사 밀도를 맞출 수 있습니다.",
        "target_audience": "누구에게 꽂히는 영상인지 정해야 훅과 소구점을 더 날카롭게 잡을 수 있습니다.",
        "core_message": "시청자가 영상 끝에 기억해야 할 핵심 메시지가 필요합니다.",
        "product_problem": "상품이 해결하는 핵심 불편이 있어야 훅을 공감형으로 설계할 수 있습니다.",
        "product_proof": "시청자가 믿을 만한 숫자, 기능, 가격, 후기 같은 근거가 필요합니다.",
        "style_preference": "레퍼런스에서 어떤 스타일을 살리고 무엇을 바꿀지 방향을 정해야 합니다.",
        "cta_intent": "영상 마지막에 어떤 행동을 유도할지 정해야 CTA가 선명해집니다.",
        "product_name": "상품명을 알아야 레퍼런스 문법을 실제 제품에 맞춰 이식할 수 있습니다.",
        "product_url": "상세페이지나 참고 URL이 있으면 제품 소구점을 훨씬 정확히 반영할 수 있습니다.",
    }
    priority_map = {
        "product_name": 10,
        "style_preference": 15,
        "core_message": 20,
        "product_url": 25,
        "product_problem": 30,
        "product_proof": 35,
        "face_plan": 40,
        "narration_type": 45,
        "target_duration_sec": 50,
        "target_audience": 55,
        "cta_intent": 60,
    }

    reopened_slots = {
        slot for slot in list((feedback_analysis or {}).get("reopened_slots", []) or []) if slot
    }
    requested_values = dict((feedback_analysis or {}).get("requested_values", {}) or {})

    decisions: list[dict] = []
    for slot in required_slots:
        is_reopened = slot in reopened_slots
        if filled_slots.get(slot) and not is_reopened:
            continue
        preference = slot_preferences.get(slot, {})
        reason = question_map.get(slot, f"{slot} 결정을 내려야 합니다.")
        if is_reopened:
            requested_value = str(requested_values.get(slot, "")).strip()
            if requested_value:
                reason = (
                    f"브리프 리뷰에서 {slot_label(slot)} 방향을 '{requested_value}' 쪽으로 바꾸고 싶다고 했어요. "
                    f"현재 값 대신 어떤 방향으로 확정할지 다시 확인해야 합니다."
                )
            elif brief_review_feedback:
                reason = (
                    f"브리프 리뷰에서 {slot_label(slot)} 수정 요청이 있었어요. "
                    f"현재 방향 대신 무엇으로 갈지 다시 확인해야 합니다."
                )
        if preference.get("decision_mode") == "agent_suggested":
            reason = f"유저가 {slot} 결정을 에이전트에게 위임했습니다. 제안안을 확인받아야 합니다."
        decisions.append(
            {
                "slot": slot,
                "question": reason,
                "reason": reason,
                "priority": 1 if is_reopened else priority_map.get(slot, 50),
                "reopened": is_reopened,
                "requested_value": requested_value if is_reopened else "",
            }
        )

    decisions.sort(key=lambda item: item["priority"])
    if video_type == "미분류":
        return decisions[:1]
    return decisions[:4]


def _merge_feedback_reopened_slots(
    *,
    required_slots: list[str],
    feedback_analysis: dict | None,
) -> list[str]:
    merged = list(required_slots or [])
    for slot in list((feedback_analysis or {}).get("reopened_slots", []) or []):
        if slot and slot not in merged:
            merged.append(slot)
    return merged


def _infer_proof_style(gemini_vision_analysis: dict, subtitle_cluster: str) -> str:
    editing_points = " ".join(gemini_vision_analysis.get("editing_points", []) or [])
    text = f"{editing_points} {gemini_vision_analysis.get('visual_style', '')}"
    if "클로즈업" in text or "비교" in text:
        return "클로즈업과 비교 컷으로 근거를 빠르게 증명"
    if subtitle_cluster == "text_driven":
        return "숫자와 기능을 굵은 자막으로 바로 증명"
    return "장면 전환 중간에 짧은 근거 컷으로 신뢰 확보"


def _infer_cta_style(gemini_vision_analysis: dict, content_classification: dict) -> str:
    viral_elements = " ".join(gemini_vision_analysis.get("viral_elements", []) or [])
    if any(keyword in viral_elements for keyword in ("댓글", "토론", "논쟁")):
        return "반응 유도형 CTA"
    if content_classification.get("content_category") == "상품홍보":
        return "장점 직후 행동 유도형 CTA"
    return "가벼운 저장/팔로우 유도형 CTA"


def _infer_reference_risk_level(gemini_vision_analysis: dict, skeleton_data: dict) -> str:
    public_context = _infer_public_figure_context(gemini_vision_analysis, skeleton_data)
    if public_context:
        return "high"
    detected_type = str(gemini_vision_analysis.get("detected_content_type", "")).lower()
    if any(keyword in detected_type for keyword in ("정치", "연설", "뉴스")):
        return "high"
    return "low"


def _infer_public_figure_context(gemini_vision_analysis: dict, skeleton_data: dict) -> str:
    texts = [
        str(gemini_vision_analysis.get("core_summary", "")),
        str(gemini_vision_analysis.get("hook_strategy", "")),
        str(gemini_vision_analysis.get("story_structure", "")),
        str(skeleton_data.get("audio_metrics", {}).get("transcript_preview", "")),
        " ".join(str(item) for item in skeleton_data.get("text_metrics", {}).get("detected_texts", []) or []),
    ]
    merged = " ".join(texts)
    if any(keyword in merged for keyword in ("대통령", "후보", "대표", "의원", "장관", "총리", "연설", "정치")):
        return "public-figure-or-political"
    return ""


def _relax_optional_product_slots(
    *,
    required_slots: list[str],
    video_type: str,
    filled_slots: dict,
    product_info: dict,
) -> list[str]:
    if video_type != "상품홍보":
        return required_slots

    if filled_slots.get("product_name") or extract_product_name_from_info(product_info):
        return [slot for slot in required_slots if slot != "product_url"]

    return required_slots


def _compact_hook_model(hook_strategy: str) -> str:
    lowered = str(hook_strategy or "").lower()
    if any(keyword in lowered for keyword in ["문제", "불편", "단점"]):
        return "문제 제기형 훅"
    if any(keyword in lowered for keyword in ["반전", "의외", "필요 없다"]):
        return "반전형 훅"
    if any(keyword in lowered for keyword in ["비교", "전후"]):
        return "비교형 훅"
    compact = str(hook_strategy or "").strip()
    if not compact:
        return ""
    return compact.split(".")[0][:48].strip()


def _clean_product_hint(value: object) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        return ""
    if "아직 상품/서비스에 대한 구체적인 정보가 제공되지 않았습니다" in cleaned:
        return ""
    return cleaned


def _normalize_target_audience_hint(value: object) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        return ""
    cleaned = cleaned.replace("한 40초정도?", "").replace("한 40초 정도?", "")
    cleaned = cleaned.strip(" ,.?")
    return cleaned


def _has_structured_product_identity(product_info: dict) -> bool:
    if not product_info:
        return False
    identity_keys = ("product_name", "product_url", "reference_url", "service_name")
    return any(_clean_product_hint(product_info.get(key)) for key in identity_keys) or bool(extract_product_name_from_info(product_info))
