"""
Epic 4 Node: Generator Node (제작자 봇)
======================================
모든 정보(13대 지표, 상품 정보, 인터뷰 기록)를 총망라하여
최종 Output을 생성하는 LangGraph의 마지막 관문입니다.
"""
import json
import numpy as np
from src.utils.status_logger import logger, status_logger
from src.agent.graph_state import AgentState
from src.agent.llm_client import llm_client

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

async def generate_guide_node(state: AgentState) -> AgentState:
    """
    모든 State를 긁어모아 Gemini API의 Structured Output 기능을 활용해 
    Filming_Guide 구조체와 Script 문자열을 동시에 뽑아냅니다.
    """
    job_id = state.get("job_id", "unknown")
    logger.info(f"[{job_id}] 🎬 [Generator Node] 최종 촬영 가이드 및 스크립트 도출 시작!")
    # 실시간 로그 프론트엔드로 푸시
    status_logger.push_log(job_id=job_id, stage="ANALYZING", message="✍️ 모든 정보를 수집했습니다. 벤치마크 기반 최종 '촬영 가이드라인'과 '나레이션 스크립트'를 집필 중입니다...")
    
    skeleton_dump = json.dumps(state.get("skeleton_data", {}), ensure_ascii=False, cls=NumpyEncoder)
    product_dump = json.dumps(state.get("product_info", {}), ensure_ascii=False, cls=NumpyEncoder)
    chat_dump = json.dumps(state.get("chat_history", []), ensure_ascii=False, cls=NumpyEncoder)
    
    # 1. 시스템 프롬프트 및 안내문 템플릿 로딩
    prompt_data = llm_client.load_prompt("generator_prompt")
    system_instruction = prompt_data.get("system_instruction", "")
    prompt = prompt_data.get("prompt_template", "").format(
        skeleton_dump=skeleton_dump,
        product_dump=product_dump,
        chat_dump=chat_dump
    )
    
    # 3. JSON 스키마 강제 세팅 (Gemini Structured Output 활용)
    schema = {
        "type": "object",
        "properties": {
            "filming_guide": {
                "type": "object",
                "description": "카메라 구도, 컷 전환 통계, 연출 전략을 담은 가이드라인 스켈레톤",
                "properties": {
                    "hook_strategy": {"type": "string", "description": "첫 3초 시선을 사로잡는 강력한 후킹 전략"},
                    "viral_point": {"type": "string", "description": "이 대본이 다른 숏폼들과 차별화되어 바이럴 될 수 있는 킬러 포인트 (유머, 정보, 공감 등)"},
                    "camera_angle": {"type": "string", "description": "전반적인 카메라 앵글 및 위치 (예: 항공샷 위주, 1인칭 시점 등)"},
                    "pacing_advice": {"type": "string", "description": "원작의 CPS 및 Silence Ratio를 모방한 대본 리딩 템포 조언"},
                    "layout_advice": {"type": "string", "description": "원작의 OCR 지표를 모방한 안전한 자막 배치(Top/Mid/Bot) 공간 조언"},
                    "benchmark_rationale": {"type": "string", "description": "이 촬영 가이드(템포, 구도 등)가 원본 영상의 어떤 수치(데이터)를 근거로 도출되었는지에 대한 논리적인 해설"}
                },
                "required": ["hook_strategy", "viral_point", "camera_angle", "pacing_advice", "layout_advice", "benchmark_rationale"]
            },
            "script_markdown": {
                "type": "string",
                "description": "초 단위 타임스탬프(00:00~00:03)가 적혀있는 마크다운 형식의 나레이션/자막/행동묘사 대본 전문"
            }
        },
        "required": ["filming_guide", "script_markdown"]
    }
    
    try:
        response_data = await llm_client.generate_json_structured_async(
            system_instruction=system_instruction,
            prompt=prompt,
            schema=schema
        )
        
        filming_guide = response_data.get("filming_guide", {})
        script = response_data.get("script_markdown", "")
        
        logger.info(f"[{job_id}] 🎬 [Generator Node] 최종 문서 생성 성공!")
        return {
            "final_filming_guide": filming_guide,
            "final_script": script
        }
        
    except Exception as e:
        logger.error(f"[{job_id}] 🎬 [Generator Node] 생성 오류 발생: {e}")
        return {
            "has_error": True,
            "error_message": f"Gemini API 텍스트 분석 중 치명적 오류 발생: {str(e)}",
            "final_filming_guide": {"error": "Failed to generate guide"},
            "final_script": "생성 중 오류가 발생했습니다."
        }
