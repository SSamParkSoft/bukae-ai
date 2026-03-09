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
from src.agent.interview_slots import create_trace_entry, normalize_required_slots
from src.agent.llm_client import llm_client
from src.pipeline.analysis_quality import infer_face_presence, summarize_analysis_evidence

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

    skeleton_dump = json.dumps(skeleton_for_llm, ensure_ascii=False, indent=2, cls=NumpyEncoder)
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
                "description": "클라이언트가 제공한 상품 정보와 원본 데이터를 비교했을 때, 어떤 부분이 부족하고 왔 저 질문들을 도출해야 하는지 3~4문장으로 심도 있게 독백하듯 분석해줘."
            },
            "video_analysis_summary": {
                "type": "string",
                "description": (
                    "벤치마킹 영상의 특성을 유저에게 친근하면서도 프로페셔널 마케터 수준으로 깊이 있게 안내하는 매우 상세한 딥다이브 리포트 마크다운 텍스트.\n"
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
            schema=schema
        )
        
        gaps = _normalize_missing_gaps(response_data.get("missing_gaps", []))
        reasoning = response_data.get("reasoning", "")
        is_final_confirm_done = bool(state.get("is_final_confirm_done")) or response_data.get("is_final_confirm_done", False)
        video_type = _normalize_video_type(response_data.get("video_type", "미분류"))
        voice_type = skeleton_data_raw.get("content_classification", {}).get("voice_type")
        required_slots = normalize_required_slots(
            response_data.get("required_slots", []),
            video_type=video_type,
            has_product_info=bool(state.get("product_info") and any(state.get("product_info", {}).values())),
            face_appears_in_video=face_appears_in_video,
            voice_type=voice_type,
        )
        interview_strategy = response_data.get("interview_strategy", "").strip()
        # 벤치마킹 영상 분석 요약 (Gemini가 생성, 없으면 빈 문자열로 처리)
        video_analysis_summary = response_data.get("video_analysis_summary", "")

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
                        "filledSlots": state.get("filled_slots", {}),
                        "interviewPlan": interview_strategy,
                        "traceLog": list(state.get("trace_log", []))
                        + [
                            create_trace_entry(
                                "ANALYZER_RESULT",
                                video_type=video_type,
                                required_slots=required_slots,
                                missing_gaps=gaps,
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
            "interview_plan": interview_strategy,
            "trace_log": [
                create_trace_entry(
                    "ANALYZER_RESULT",
                    video_type=video_type,
                    required_slots=required_slots,
                    missing_gaps=gaps,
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
            "interview_plan": "",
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
