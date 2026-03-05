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

def generate_guide_node(state: AgentState) -> AgentState:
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
    
    # 1. 시스템 프롬프트 (최고의 숏폼 디렉터 페르소나 설정)
    system_instruction = (
        "너는 세상에서 가장 숏폼(틱톡, 릴스, 쇼츠) 문법을 잘 아는 천재 CF 감독이야. "
        "너의 임무는 제공된 13대 지표(물리적 통계)와 상품 기획안, 유저의 인터뷰(답변)를 모두 융합하여 "
        "일반인도 카메라만 들면 똑같이 따라 찍고 폭발적인 조회수를 낼 수 있는 '완벽한 촬영 지시서(Filming Guide)'와 "
        "'나레이션 및 텍스트 대본(Script)'을 작성하는 거야. "
        "결과물은 반드시 제공된 JSON 스키마 규격을 엄격하게 지켜야 해."
    )
    
    # 2. 메인 프롬프트 구성
    prompt = (
        f"1. 벤치마크 원본 영상의 AI 13대 지표 분석 결과야:\\n{skeleton_dump}\\n\\n"
        f"2. 클라이언트가 제출한 기본 상품/서비스 메타데이터야:\\n{product_dump}\\n\\n"
        f"3. 부족한 기획 의도를 채우기 위해 유저와 나눈 추가 인터뷰 기록이야:\\n{chat_dump}\\n\\n"
        "이 3가지 정보를 완벽하게 결합해. 원본 영상이 가진 특유의 '초당 자막 변환 속도(CPS)', '침묵 비율', "
        "'인물/사물 등장 구도 비율'을 그대로 유지하면서, 클라이언트의 상품을 매력적으로 어필하는 "
        "한국어 대본과 컷 단위 지시서를 만들어줘. 반드시 촬영 가이드를 짤 때 원본의 어떤 지표 수치를 벤치마킹해서 "
        "그런 연출 템포나 구도가 도출되었는지 `benchmark_rationale`에 전문가적인 해설을 덧붙여야 해."
    )
    
    # 3. JSON 스키마 강제 세팅 (Gemini Structured Output 활용)
    schema = {
        "type": "object",
        "properties": {
            "filming_guide": {
                "type": "object",
                "description": "카메라 구도, 컷 전환 통계, 연출 전략을 담은 가이드라인 스켈레톤",
                "properties": {
                    "hook_strategy": {"type": "string", "description": "첫 3초 후킹 전략 지시"},
                    "camera_angle": {"type": "string", "description": "전반적인 카메라 앵글 및 위치 (예: 항공샷 위주, 1인칭 시점 등)"},
                    "pacing_advice": {"type": "string", "description": "원작의 CPS 및 Silence Ratio를 모방한 대본 리딩 템포 조언"},
                    "layout_advice": {"type": "string", "description": "원작의 OCR 지표를 모방한 안전한 자막 배치(Top/Mid/Bot) 공간 조언"},
                    "benchmark_rationale": {"type": "string", "description": "이 촬영 가이드(템포, 구도 등)가 원본 영상의 어떤 수치(데이터)를 근거로 도출되었는지에 대한 논리적인 해설"}
                },
                "required": ["hook_strategy", "camera_angle", "pacing_advice", "layout_advice", "benchmark_rationale"]
            },
            "script_markdown": {
                "type": "string",
                "description": "초 단위 타임스탬프(00:00~00:03)가 적혀있는 마크다운 형식의 나레이션/자막/행동묘사 대본 전문"
            }
        },
        "required": ["filming_guide", "script_markdown"]
    }
    
    try:
        response_data = llm_client.generate_json_structured(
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
