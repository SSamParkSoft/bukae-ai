"""
Epic 4 Node: Interviewer Node (면접관 봇)
=======================================
Analyzer가 찾아낸 기획의 빈틈(Missing Gaps)을 바탕으로, 유저에게 실제로 던질
친절하고 전문적인 '질문 텍스트'를 생성합니다.

이후 외부(Spring 백엔드)로 질문을 쏘아준 뒤, LangGraph의 `interrupt` 기능을 통해 
그래프 실행을 일시 정지(Pause)시키고 유저의 답변이 올 때까지 대기합니다.
"""
import requests
from src.utils.status_logger import logger, status_logger
from src.utils.settings import settings

from src.agent.graph_state import AgentState
from src.agent.llm_client import llm_client

# 최신 LangGraph의 인터럽트 패키지 대신 Command 사용
from langgraph.types import Command

async def interview_gap_node(state: AgentState) -> AgentState:
    """
    유저에게 질문을 생성하고 그래프를 일시정지(Interrupt) 하는 노드.
    만약 Analyzer가 찾은 Gap이 없거나, 이미 충분한 대화(인터뷰)를 나누어 Gap이 해소되었다면
    질문 생성 없이 바로 패스 스루 합니다.
    """
    job_id = state.get("job_id", "unknown")
    gaps = state.get("missing_gaps", [])
    chat_history = state.get("chat_history", [])
    product_info = state.get("product_info", {})
    skeleton_data = state.get("skeleton_data", {})
    
    # 1. 종료/스킵 조건: 채워야 할 Gap이 없거나, 이미 질문-답변 세트가 충분(예: 2회 이상)할 경우
    if not gaps or len(chat_history) >= 4: # 질문(assistant) + 답변(user) = 2쌍(4회) 제한
        logger.info(f"[{job_id}] 💬 [Interviewer Node] 물어볼 Gap이 없거나 인터뷰 횟수를 채워 질문을 생략합니다.")
        return {"current_question": None}

    logger.info(f"[{job_id}] 💬 [Interviewer Node] 유저에게 묻기 위한 인터뷰 질문 생성 중...")
    
    import json
    from src.agent.nodes.analyzer_node import NumpyEncoder
    
    product_dump = json.dumps(product_info, ensure_ascii=False, cls=NumpyEncoder)
    skeleton_dump = json.dumps(skeleton_data, ensure_ascii=False, cls=NumpyEncoder)
    
    # 2. 질문 생성 프롬프트 파일 파싱
    prompt_data = llm_client.load_prompt("interviewer_prompt")
    system_instruction = prompt_data.get("system_instruction", "")
    prompt = prompt_data.get("prompt_template", "").format(
        gaps=gaps,
        product_dump=product_dump,
        skeleton_dump=skeleton_dump
    )
    
    # 일반 텍스트 모드로 Gemini 호출
    try:
        question_text = await llm_client.generate_text_async(system_instruction, prompt)
        question_text = question_text.strip()
    except Exception as e:
        logger.error(f"[{job_id}] 질문 생성 실패: {e}")
        question_text = "기획 의도가 조금 모호합니다. 타겟층이나 강조하고 싶은 소구점을 하나만 더 자세히 알려주실 수 있을까요?"
        
    logger.info(f"[{job_id}] 💬 [Interviewer Node] 생성된 질문: {question_text}")
    
    # 3. 프론트엔드/백엔드에 질문 쏘기 (SSE 및 상태 업데이트 API)
    # AMQP 마이그레이션: send_sse_status 함수가 status_queue를 통해 메세지를 보내면 
    # Spring 백엔드의 AgentLogListener가 INTERVIEW 단계를 감지하여 DB 상태를 WAITING_USER_INTERVIEW로 고정합니다.
    status_logger.push_log(job_id=job_id, stage="INTERVIEW_PENDING", message=f"💡 띵크봇의 질문: {question_text}")

    # 5. Resume 재개 시 동작 (이 부분은 실제로 Command로 멈추면 다음 턴에 다시 호출될 때 실행됨)
    # 하지만 Command(interrupt) 방식은 노드 실행을 완전히 종료하고 제어권을 넘기므로, 상태 갱신을 같이 던져줍니다.
    new_chat_history = list(chat_history)
    new_chat_history.append({"role": "assistant", "content": question_text})
    
    # 상태 갱신과 함께 인터럽트(중단) Signal을 보냅니다.
    # 추후 resume_agent_workflow가 Command(resume=answer)를 주입하면 바로 이 다음 노드로 넘어가거나
    # 현재 노드가 재실행되며 answer를 받을 수 있습니다 (버전마다 동작이 다름).
    # 가장 안전한 방법은 state를 업데이트하고 인터럽트 값을 Command에 실어보내는 것입니다.
    
    logger.info(f"[{job_id}] ⏸️ [Interviewer Node] 유저 답변을 대기하며 파이프라인 정지 (Command Interrupt).")
    
    return Command(
        update={
            "current_question": question_text,
            "chat_history": new_chat_history
        },
        interrupt=f"질문 발송 완료. 프론트엔드의 응답 대기 중..."
    )
