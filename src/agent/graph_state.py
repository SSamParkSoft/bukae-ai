"""
Epic 4: LangGraph State Definition
==================================
LangGraph 파이프라인(DAG) 내의 각 노드들이 공유하며 전달받을 전역 상태(State) 정의입니다.

[비즈니스 요구사항]
- 에이전트는 Epic 3에서 추출된 방대한 13대 지표(`skeleton_data`)를 기억해야 합니다.
- 유저와의 대화(인터뷰) 컨텍스트 유지.
- 기획의 빈틈(Missing Gap)과 최종 산출물 포맷을 저장해야 함.
"""
from typing import Dict, Any, List, Optional
from typing_extensions import TypedDict

class AgentState(TypedDict):
    """LangGraph의 핵심 메모리 버퍼.
    각 노드는 이 딕셔너리를 읽고(Read) 수정된 버전을 반환(Write)하며 상태를 이어갑니다.
    """
    job_id: str
    state_version: Optional[int]
    command_version: Optional[int]
    workflow_version: Optional[str]
    
    # 1. 입력 컨텍스트 (Input Context)
    skeleton_data: Dict[str, Any]    # Epic 3 결과물 (13대 지표)
    product_info: Dict[str, Any]      # 프론트엔드 유저 입력본 (상품 URL, 타겟층 등)
    
    # 2. 에이전트 분석 결과 (Analysis)
    missing_gaps: List[str]          # 기획 의도와 지표 간 불일치/부족한 부분
    face_appears_in_video: Optional[bool]  # 벤치마킹 영상의 얼굴 출현 여부 (analyzer_node가 계산하여 전체 파이프라인에서 공유)
    video_type: Optional[str]        # 영상 콘텐츠 유형 7종: 상품홍보/개인브랜딩/일상브이로그/정보튜토리얼/후기리뷰/엔터테인먼트/이벤트장소홍보 (미분류 포함)
    is_batch_done: Optional[bool]    # 배치 인터뷰(얼굴+나레이션+길이+타겟시청자 질문 묶음)가 이미 완료되었는지 여부
    is_content_batch_done: Optional[bool]  # Phase 2 배치(핵심소구점+레퍼런스 스타일 취향) 완료 여부 — True이면 최종 확인 단계로만 진입
    
    # 3. Human-in-the-Loop 커뮤니케이션
    current_question: Optional[str]  # 유저에게 지금 당장 물어봐야 할 질문
    current_question_id: Optional[str]
    current_target_slots: List[str]
    pending_confirmation: Optional[Dict[str, Any]]
    chat_history: List[Dict[str, str]] # [{'role': 'user'|'assistant', 'content': '...'}]
    is_final_confirm_done: Optional[bool] # 유저에게 최종 추가/강조할 내용이 없는지 물어보고 넘어갔는지 여부
    video_analysis_summary: Optional[str]  # 벤치마킹 영상 분석 요약 (analyzer_node가 생성, SSE로 유저에게 먼저 표시)
    analysis_evidence_summary: Optional[Dict[str, Any]]
    benchmark_dna: Optional[Dict[str, Any]]
    candidate_angles: List[str]
    creative_brief: Optional[Dict[str, Any]]
    creative_brief_review: Optional[Dict[str, Any]]
    planning_input_payload: Optional[Dict[str, Any]]
    planning_output_payload: Optional[Dict[str, Any]]
    planning_status: Optional[str]
    clarifying_questions: List[Dict[str, Any]]
    updated_adaptation_rules: Optional[Dict[str, Any]]
    updated_risk_report: Optional[Dict[str, Any]]
    planning_summary: Optional[str]
    ready_for_approval: Optional[bool]
    run_metadata: Optional[Dict[str, Any]]
    fact_graph: Optional[Dict[str, Any]]
    node_reports: List[Dict[str, Any]]
    review_reports: List[Dict[str, Any]]
    product_facts: Optional[Dict[str, Any]]
    session_memory: Optional[Dict[str, Any]]
    long_term_memory: Optional[Dict[str, Any]]
    brand_persona: Optional[Dict[str, Any]]
    planning_mode: Optional[str]
    prompt_bundle_version: Optional[str]
    model_route_version: Optional[str]
    claim_safety_report: Optional[Dict[str, Any]]
    person_identity_hint: Optional[Dict[str, Any]]
    shot_strategy: Optional[Dict[str, Any]]
    decision_cards: List[Dict[str, Any]]
    open_decisions: List[Dict[str, Any]]
    required_slots: List[str]
    filled_slots: Dict[str, Any]
    slot_preferences: Dict[str, Any]
    interview_plan: Optional[str]
    brief_review_done: Optional[bool]
    brief_reviewer_done: Optional[bool]
    brief_review_feedback: Optional[str]
    brief_review_feedback_analysis: Optional[Dict[str, Any]]
    final_confirm_note: Optional[str]
    current_interview_mode: Optional[str]
    trace_log: List[Dict[str, Any]]
    current_stage: Optional[str]
    job_status: Optional[str]
    guide_url: Optional[str]
    script_url: Optional[str]
    
    # 4. 최종 결과물 (Output Artifacts)
    final_filming_guide: Optional[Dict[str, Any]]
    final_script: Optional[str]
    final_output_review: Optional[Dict[str, Any]]
    generation_review_score: Optional[Dict[str, Any]]
    last_checkpoint_stage: Optional[str]
    
    # 5. 에러 상태 (System Fault Tolerance)
    has_error: Optional[bool]
    error_message: Optional[str]
