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

async def analyze_gap_node(state: AgentState) -> AgentState:
    """
    LangGraph 흐름 속 첫 번째 단계.
    입력된 State에서 skeleton_data와 product_info를 꺼내 Gemini에게 분석을 맡깁니다.
    """
    job_id = state.get("job_id", "unknown")
    logger.info(f"[{job_id}] 🤖 [Analyzer Node] 기획 의도 갭(Gap) 분석 시작...")
    
    # 1. 프롬프트 구성을 위한 데이터 문자열화
    skeleton_dump = json.dumps(state.get("skeleton_data", {}), ensure_ascii=False, indent=2, cls=NumpyEncoder)
    product_dump = json.dumps(state.get("product_info", {}), ensure_ascii=False, indent=2, cls=NumpyEncoder)
    chat_dump = json.dumps(state.get("chat_history", []), ensure_ascii=False, indent=2, cls=NumpyEncoder)
    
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
                "description": "클라이언트가 제공한 상품 정보와 원본 데이터를 비교했을 때, 어떤 부분이 부족하고 왜 저 질문들을 도출해야 하는지 3~4문장으로 심도 있게 독백하듯 분석해줘."
            },
            "missing_gaps": {
                "type": "array",
                "description": "유저에게 물어봐야 할 구체적인 기획 누락 요소들의 목록",
                "items": {"type": "string"}
            },
            "is_final_confirm_done": {
                "type": "boolean",
                "description": "유저의 채팅 기록을 보았을 때, 유저가 '더 추가할 내용이나 강조할 요소가 없다'고 명시적으로 대답했거나 인터뷰를 끝내길 원한다면 true, 아니면 false"
            }
        },
        "required": ["reasoning", "missing_gaps", "is_final_confirm_done"]
    }
    
    try:
        response_data = await llm_client.generate_json_structured_async(
            system_instruction=system_instruction,
            prompt=prompt,
            schema=schema
        )
        
        gaps = response_data.get("missing_gaps", [])
        reasoning = response_data.get("reasoning", "")
        is_final_confirm_done = response_data.get("is_final_confirm_done", False)
        logger.info(f"[{job_id}] 🤖 [Analyzer Node] 분석 추론(CoT): {reasoning}")
        logger.info(f"[{job_id}] 🤖 [Analyzer Node] 발견된 기획 Gap: {len(gaps)}건, 최종 확인 완료 여부: {is_final_confirm_done}")
        
        # 6. 불변성 유지 State 업데이트 반환
        return {"missing_gaps": gaps, "is_final_confirm_done": is_final_confirm_done}
        
    except Exception as e:
        logger.error(f"[{job_id}] 🤖 [Analyzer Node] 분석 과정 에러: {e}")
        # 오류 발생 시 빈 배열 반환하여 다음 노드(제작자)로 패스 스루 되도록 함
        return {"missing_gaps": [], "is_final_confirm_done": False}
