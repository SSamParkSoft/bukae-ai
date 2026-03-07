"""
Epic 4: Agent Workflow (LangGraph StateMachine Compile)
=======================================================
지금까지 만들어둔 노드들(Analyzer, Interviewer, Generator)을
연결하고 분기 조건(Conditional Edge)을 설정하는 중앙 캔버스입니다.
"""
import os
import json
import sqlite3
import requests
import asyncio
from typing import Literal

from langgraph.graph import StateGraph, START, END
# SqliteSaver 동기 모델 제거, aio 비동기 모듈 가져오기
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from src.utils.status_logger import logger
from src.utils.settings import settings
from src.pipeline.storage import upload_to_supabase

from src.agent.graph_state import AgentState
from src.agent.nodes.analyzer_node import analyze_gap_node
from src.agent.nodes.interviewer_node import interview_gap_node
from src.agent.nodes.generator_node import generate_guide_node

# -------------------------------------------------------------
# 1. 분기 로직 (Conditional Edge Router)
# -------------------------------------------------------------
def route_after_analysis(state: AgentState) -> Literal["interviewer", "generator"]:
    """
    Analyzer가 기획의도 갭(Gaps)을 찾았다면 유저에게 질문을 던지러(interviewer) 가고,
    만약 모든 게 완벽하거나 더 물어볼 게 없다면 최종 생성(generator)으로 곧바로 직진합니다.
    """
    gaps = state.get("missing_gaps", [])
    chat_history = state.get("chat_history", [])
    is_final_confirm_done = state.get("is_final_confirm_done", False)
    is_batch_done = state.get("is_batch_done", False)
    video_type = state.get("video_type", "미분류")
    is_content_batch_done = state.get("is_content_batch_done", False)
    
    # Gap이 존재하고 인터뷰 상한(10 엔트리) 미만이며, 아직 최종 확인을 완료하지 않았다면 인터뷰 진행
    # 설계 최대: 미분류(1) + 타겟배치(1) + 콘텐츠배치(1) + 최종확인(1) = 최대 4턴 = 8 엔트리 / 안전마진 10
    if gaps and len(chat_history) < 10 and not is_final_confirm_done:
        return "interviewer"
    
    # 그 외에는 모두 바로 스크립트 도출
    return "generator"

# -------------------------------------------------------------
# 2. StateGraph 컴파일 빌드
# -------------------------------------------------------------
workflow = StateGraph(AgentState)

# 노드 등록
workflow.add_node("analyzer", analyze_gap_node)
workflow.add_node("interviewer", interview_gap_node)
workflow.add_node("generator", generate_guide_node)

# 엣지 (실행 순서) 연결
workflow.add_edge(START, "analyzer")

# 조건부 분기 라우팅
workflow.add_conditional_edges(
    "analyzer",
    route_after_analysis,
    {
        "interviewer": "interviewer",
        "generator": "generator"
    }
)

# 인간 루프(인터뷰)에서 돌아온 뒤에는 항상 다시 analyzer에게 넘겨
# 새 답변이 들어간 상태로 Gap이 메워졌는지 재평가(루프 순회) 하도록 세팅합니다.
workflow.add_edge("interviewer", "analyzer")

workflow.add_edge("generator", END)

# -------------------------------------------------------------
# 3. Checkpointer (메모리 보존) 적용 준비
# -------------------------------------------------------------
# 전역 동기 DB 연결을 해제하고, 아래 async 함수들 내부에서 AsyncSqliteSaver를 사용합니다.
os.makedirs(settings.temp_dir, exist_ok=True)
db_path = os.path.join(settings.temp_dir, "langgraph_checkpoints.sqlite")

# 최초 1회 빈 SQLite DB 생성 및 WAL PRAGMA 활성화 (동기 방식으로 기반만 마련)
_init_conn = sqlite3.connect(db_path, check_same_thread=False, timeout=30.0)
_init_conn.execute("PRAGMA journal_mode=WAL;")
_init_conn.execute("PRAGMA synchronous=NORMAL;")
_init_conn.execute("PRAGMA busy_timeout=30000;")
_init_conn.commit()
_init_conn.close()

# 여기서는 컴파일만 준비해두고, 실행 시 context manager로 엮습니다.
# app = workflow.compile(...) -> 하단 함수들 내부로 편입

# -------------------------------------------------------------
# 4. 외부 API 통합 컨트롤러 함수
# -------------------------------------------------------------
def start_agent_workflow(job_id: str, skeleton_data: dict, product_info: dict):
    """
    Epic 3 분석이 끝난 직후 최초로 그래프 엔진에 시동을 거는 래퍼(Wrapper) 함수입니다.
    `analysis_orchestrator.py` 의 동기 스레드에서 비동기 워크플로우를 안전하게 구동합니다.
    """
    asyncio.run(_start_agent_workflow_async(job_id, skeleton_data, product_info))

async def _start_agent_workflow_async(job_id: str, skeleton_data: dict, product_info: dict):
    logger.info(f"[{job_id}] 🌐 [Workflow] Epic 4 랭그래프 시동 온!")
    
    initial_state = {
        "job_id": job_id,
        "skeleton_data": skeleton_data,
        "product_info": product_info,
        "chat_history": [],
        "missing_gaps": [],
        "current_question": None,
        "final_filming_guide": None,
        "final_script": None
    }
    
    # LangGraph Config (스레드 관리)
    config = {"configurable": {"thread_id": job_id}}
    
    # 비동기 체크포인터 컨텍스트 매니저 실행
    async with AsyncSqliteSaver.from_conn_string(db_path) as checkpointer:
        app = workflow.compile(checkpointer=checkpointer, interrupt_after=["interviewer"])
        
        # astream을 통해 Node 단위 비동기 실행을 추적합니다.
        async for event in app.astream(initial_state, config):
            for node_name, node_state in event.items():
                logger.info(f"[{job_id}] 🔄 [Workflow] {node_name} 노드 처리 완료.")
                
        # 스트림이 모두 끝나고(End 도달) 최종 데이터가 있으면 완료 처리
        final_snapshot_obj = await app.aget_state(config)
        final_snapshot = final_snapshot_obj.values
        if final_snapshot.get("final_filming_guide"):
            _finalize_epic4_workflow(job_id, final_snapshot)

def resume_agent_workflow(job_id: str, user_answer: str):
    """
    유저가 인터뷰 응답을 제출했을 때 Spring Boot 채널에서 트리거하는 재개 래퍼 함수입니다.
    """
    asyncio.run(_resume_agent_workflow_async(job_id, user_answer))

async def _resume_agent_workflow_async(job_id: str, user_answer: str):
    logger.info(f"[{job_id}] ⏯️ [Workflow] 유저 답변 수신. LangGraph 재시동...")
    
    config = {"configurable": {"thread_id": job_id}}
    
    async with AsyncSqliteSaver.from_conn_string(db_path) as checkpointer:
        app = workflow.compile(checkpointer=checkpointer, interrupt_after=["interviewer"])
        
        # 멈춰있던 상태(Interrupt)를 불러와 유저의 답변을 chat_history에 추가합니다.
        state = await app.aget_state(config)
        chat_history = state.values.get("chat_history", [])
        new_chat_history = list(chat_history)
        new_chat_history.append({"role": "user", "content": str(user_answer)})
        
        # 상태를 강제로 업데이트 합니다. as_node="interviewer" 로 지정하여
        # 인터뷰 노드가 끝난 상태에서 상태가 갱신된 것으로 취급합니다.
        await app.aupdate_state(config, {"chat_history": new_chat_history}, as_node="interviewer")
        
        try:
            # None을 전달하여 다음 노드로 그래프 실행을 재개합니다.
            async for event in app.astream(None, config, stream_mode="values"):
                pass # 실행 이펙트 대기
        except Exception as e:
            logger.error(f"[{job_id}] ❌ astream(None) Resume 실패: {e}")
            
        final_snapshot = await app.aget_state(config)
        if final_snapshot.values.get("final_filming_guide"):
            _finalize_epic4_workflow(job_id, final_snapshot.values)
        
def _finalize_epic4_workflow(job_id: str, final_state: dict):
    """
    generator_node까지 무사히 통과하여 뽑혀나온 최종 문서들을 
    Supabase에 업로드하고 백엔드에 `COMPLETED` 종료 Webhook을 쏘아줍니다.
    """
    logger.info(f"[{job_id}] 🎉 [Workflow] 대장정 종료. 결과물 DB 업로드 및 최종 콜백 전송 시작")
    
    # 에러가 발생한 노드(Generator 등)가 있는지 검사하여 방어 로직 수행
    if final_state.get("has_error"):
        error_msg = final_state.get("error_message", "알 수 없는 AI 생성 에러가 발생했습니다.")
        logger.error(f"[{job_id}] ❌ [Workflow] 파이프라인 에러 감지. 작업을 FAILED 처리합니다: {error_msg}")
        try:
            from src.utils.status_logger import status_logger
            status_logger.push_log(job_id, "FAILED", f"❌ AI 생성 중 오류 발생: {error_msg}")
        except Exception:
            pass
        return
    
    filming_guide_json = final_state.get("final_filming_guide", {})
    script_markdown = final_state.get("final_script", "")
    
    # 1. 파일 임시 생성
    guide_path = os.path.join(settings.temp_dir, f"{job_id}_guide.json")
    script_path = os.path.join(settings.temp_dir, f"{job_id}_script.md")
    
    with open(guide_path, "w", encoding="utf-8") as f:
         json.dump(filming_guide_json, f, ensure_ascii=False, indent=2)
         
    with open(script_path, "w", encoding="utf-8") as f:
         f.write(script_markdown)
         
    # 2. Supabase Storage 적재
    guide_url = upload_to_supabase(guide_path, f"{job_id}_guide.json")
    script_url = upload_to_supabase(script_path, f"{job_id}_script.md")
    
    # 3. Spring Boot Webhook (COMPLETED via RabbitMQ)
    try:
        from src.utils.status_logger import status_logger
        status_logger.push_log(
            job_id, 
            "COMPLETED", 
            "🎊 AI 제작 에이전시의 모든 업무가 완료되었습니다! (결과물 다운로드 가능)", 
            extra_data={"guideUrl": guide_url, "scriptUrl": script_url}
        )
        logger.info(f"[{job_id}] ✅ 백엔드 최종 완료 콜백(RabbitMQ) 갱신 발송 성공!")
    except Exception as e:
        logger.error(f"[{job_id}] 백엔드 최종 갱신(RabbitMQ) 발송 실패: {e}")
