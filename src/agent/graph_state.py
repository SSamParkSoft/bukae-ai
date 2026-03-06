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
    
    # 1. 입력 컨텍스트 (Input Context)
    skeleton_data: Dict[str, Any]    # Epic 3 결과물 (13대 지표)
    product_info: Dict[str, Any]      # 프론트엔드 유저 입력본 (상품 URL, 타겟층 등)
    
    # 2. 에이전트 분석 결과 (Analysis)
    missing_gaps: List[str]          # 기획 의도와 지표 간 불일치/부족한 부분
    
    # 3. Human-in-the-Loop 커뮤니케이션
    current_question: Optional[str]  # 유저에게 지금 당장 물어봐야 할 질문
    chat_history: List[Dict[str, str]] # [{'role': 'user'|'assistant', 'content': '...'}]
    is_final_confirm_done: Optional[bool] # 유저에게 최종 추가/강조할 내용이 없는지 물어보고 넘어갔는지 여부
    
    # 4. 최종 결과물 (Output Artifacts)
    final_filming_guide: Optional[Dict[str, Any]]
    final_script: Optional[str]
    
    # 5. 에러 상태 (System Fault Tolerance)
    has_error: Optional[bool]
    error_message: Optional[str]
