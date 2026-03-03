"""
Epic 4 Node: Interviewer Node (면접관 봇)
=======================================
Analyzer가 찾아낸 기획의 빈틈(Missing Gaps)을 바탕으로, 유저에게 실제로 던질
친절하고 전문적인 '질문 텍스트'를 생성합니다.

이후 외부(Spring 백엔드)로 질문을 쏘아준 뒤, LangGraph의 `interrupt` 기능을 통해 
그래프 실행을 일시 정지(Pause)시키고 유저의 답변이 올 때까지 대기합니다.
"""
import requests
from src.utils.status_logger import logger, send_sse_status
from src.utils.settings import env_settings

from src.agent.graph_state import AgentState
from src.agent.llm_client import llm_client

# 최신 LangGraph의 인터럽트 패키지
from langgraph.types import interrupt

def interview_gap_node(state: AgentState) -> AgentState:
    """
    유저에게 질문을 생성하고 그래프를 일시정지(Interrupt) 하는 노드.
    만약 Analyzer가 찾은 Gap이 없거나, 이미 충분한 대화(인터뷰)를 나누어 Gap이 해소되었다면
    질문 생성 없이 바로 패스 스루 합니다.
    """
    job_id = state.get("job_id", "unknown")
    gaps = state.get("missing_gaps", [])
    chat_history = state.get("chat_history", [])
    
    # 1. 종료/스킵 조건: 채워야 할 Gap이 없거나, 이미 질문-답변 세트가 충분(예: 2회 이상)할 경우
    if not gaps or len(chat_history) >= 4: # 질문(assistant) + 답변(user) = 2쌍(4회) 제한
        logger.info(f"[{job_id}] 💬 [Interviewer Node] 물어볼 Gap이 없거나 인터뷰 횟수를 채워 질문을 생략합니다.")
        return {"current_question": None}

    logger.info(f"[{job_id}] 💬 [Interviewer Node] 유저에게 묻기 위한 인터뷰 질문 생성 중...")
    
    # 2. 질문 생성 프롬프트
    system_instruction = (
        "너는 유저를 돕는 친절한 영상 기획 보조 AI 대행사 직원이야. "
        "딱딱하지 않고 부드러운 말투로 말해줘. 존댓말을 써야 해."
    )
    
    prompt = (
        f"현재 유저가 주고 간 상품 기획안에서 다음 요소들이 부족해(Missing Gaps): {gaps}\n\n"
        "이 요소들 중 가장 중요한 1개를 유저가 대답하기 쉽게 1개의 문장으로 물어보는 질문을 만들어줘. "
        "다른 서론이나 본론 없이 오직 '질문 텍스트'만 출력해야 해."
    )
    
    # 일반 텍스트 모드로 Gemini 호출
    try:
        question_text = llm_client.generate_text(system_instruction, prompt).strip()
    except Exception as e:
        logger.error(f"[{job_id}] 질문 생성 실패: {e}")
        question_text = "기획 의도가 조금 모호합니다. 타겟층이나 강조하고 싶은 소구점을 하나만 더 자세히 알려주실 수 있을까요?"
        
    logger.info(f"[{job_id}] 💬 [Interviewer Node] 생성된 질문: {question_text}")
    
    # 3. 프론트엔드/백엔드에 질문 쏘기 (SSE 및 상태 업데이트 API)
    send_sse_status(job_id, f"💡 띵크봇의 질문: {question_text}", "INTERVIEW")
    
    try:
        url = f"{env_settings.api_server_base_url}/api/v1/agent/jobs/{job_id}/status"
        patch_payload = {
            "status": "WAITING_USER_INTERVIEW",
            "question": question_text
        }
        requests.patch(url, json=patch_payload, timeout=5)
    except Exception as patch_e:
        logger.warning(f"[{job_id}] 백엔드 질문 업데이트 실패 (무시됨): {patch_e}")

    # 4. LangGraph 실행 일시정지 (Human-in-the-Loop)
    # 여기서 파이썬 프로세스 제어권이 워커 루프/RabbitMQ에게 반환됩니다.
    # 유저가 Spring API로 답변을 보내면 다시 resume 됩니다.
    logger.info(f"[{job_id}] ⏸️ [Interviewer Node] 유저 답변을 대기하며 파이프라인 정지 (Interrupt).")
    
    # interrupt 함수가 던져주는 값은 이후 resume 될 때 삽입되는 유저의 답변값입니다.
    user_answer = interrupt(f"질문 발송 완료. 프론트엔드의 응답 대기 중...")
    
    # 5. Resume 재개 시 동작
    logger.info(f"[{job_id}] ▶️ [Interviewer Node] 유저 답변 수신 완료. 그래프 재개!")
    
    new_chat_history = list(chat_history)
    new_chat_history.append({"role": "assistant", "content": question_text})
    if user_answer:
        new_chat_history.append({"role": "user", "content": str(user_answer)})
        
    # 상태 갱신
    return {
        "current_question": question_text,
        "chat_history": new_chat_history
    }
