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

def analyze_gap_node(state: AgentState) -> AgentState:
    """
    LangGraph 흐름 속 첫 번째 단계.
    입력된 State에서 skeleton_data와 product_info를 꺼내 Gemini에게 분석을 맡깁니다.
    """
    job_id = state.get("job_id", "unknown")
    logger.info(f"[{job_id}] 🤖 [Analyzer Node] 기획 의도 갭(Gap) 분석 시작...")
    
    # 1. 프롬프트 구성을 위한 데이터 문자열화
    skeleton_dump = json.dumps(state.get("skeleton_data", {}), ensure_ascii=False, indent=2, cls=NumpyEncoder)
    product_dump = json.dumps(state.get("product_info", {}), ensure_ascii=False, indent=2, cls=NumpyEncoder)
    
    # 2. 시스템 프롬프트 (PD 페르소나 설정)
    system_instruction = (
        "너는 150만 구독자를 보유한 유튜브 채널의 수석 크리에이티브 디렉터(PD)야. "
        "너의 목표는 클라이언트가 의도한 [상품/서비스] 셀링 포인트를 '조회수가 폭발하는 숏폼' 포맷으로 "
        "완벽하게 벤치마킹 설계도를 그리는 거야. 분석력은 냉철하고, 말투는 매우 전문적이야 해."
    )
    
    # 3. 메인 태스크 프롬프트
    prompt = (
        f"다음은 클라이언트가 제공한 상품 설명서(타겟 등)야.\n{product_dump}\n\n"
        f"그리고 다음은 우리가 벤치마킹하려는 대박난 원본 숏폼 영상의 13대 지표(Skeleton)야.\n{skeleton_dump}\n\n"
        "이 원본 영상의 흥행 비결(컷 속도, 얼굴 등장 비율, 오디오 공백 등)을 클라이언트의 상품에 그대로 이식하려고 해. "
        "하지만 클라이언트가 준 상품 정보에 타겟 시청층의 구체적인 연령대나, 바이럴을 일으킬 원초적인 후킹 포인트가 "
        "모자랄 수 있어. 이 두 데이터 간의 간극(Gap)을 분석하고, 완벽한 숏폼을 찍기 위해 클라이언트에게 "
        "추가로 물어보거나 캐내야 할 기획 정보(Missing Gaps)를 배열로 도출해줘."
    )
    
    # 4. JSON-Schema 강제
    # Gemini API의 response_schema 스펙에 맞춤
    schema = {
        "type": "object",
        "properties": {
            "missing_gaps": {
                "type": "array",
                "description": "유저에게 물어봐야 할 구체적인 기획 누락 요소들의 목록",
                "items": {"type": "string"}
            }
        },
        "required": ["missing_gaps"]
    }
    
    # 5. Gemini 호출
    try:
        response_data = llm_client.generate_json_structured(
            system_instruction=system_instruction,
            prompt=prompt,
            schema=schema
        )
        
        gaps = response_data.get("missing_gaps", [])
        logger.info(f"[{job_id}] 🤖 [Analyzer Node] 발견된 기획 Gap: {len(gaps)}건")
        
        # 6. 불변성 유지 State 업데이트 반환
        return {"missing_gaps": gaps}
        
    except Exception as e:
        logger.error(f"[{job_id}] 🤖 [Analyzer Node] 분석 과정 에러: {e}")
        # 오류 발생 시 빈 배열 반환하여 다음 노드(제작자)로 패스 스루 되도록 함
        return {"missing_gaps": []}
