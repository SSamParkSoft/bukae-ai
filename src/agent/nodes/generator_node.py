"""
Epic 4 Node: Generator Node (제작자 봇)
======================================
모든 정보(13대 지표, 상품 정보, 인터뷰 기록)를 총망라하여
최종 Output을 생성하는 LangGraph의 마지막 관문입니다.

[고도화 내용]
- filming_guide 스키마: meta, production_specs, camera_guide, layout_guide, scenes[] 추가
- Skeleton 핵심 수치를 인간 언어로 파싱하여 LLM에게 직접 주입 (수치 기반 지시 강제)
- face_appears_in_video 플래그를 State에서 읽어 얼굴 등장 지시를 조건부 제어
- 대본(script_markdown)은 감독 지시 컬럼이 추가된 4단 테이블로 확장
"""
import json
import numpy as np
from src.utils.status_logger import logger, status_logger
from src.agent.graph_state import AgentState
from src.agent.interview_slots import create_trace_entry, summarize_filled_slots
from src.agent.llm_client import llm_client
from src.agent.policy_registry import evaluate_brand_safety_policy, evaluate_public_figure_policy
from src.agent.sanitized_context import build_fact_record_context, sanitize_for_llm
from src.pipeline.analysis_quality import infer_face_presence
from src.utils.artifact_validation import (
    ArtifactValidationError,
    build_generation_strategy_context,
    build_generation_validation_context,
    validate_generated_outputs,
)
from src.utils.settings import settings


class GenerationReviewRejectedError(Exception):
    def __init__(self, message: str, *, review_result: dict | None = None):
        super().__init__(message)
        self.review_result = review_result or {}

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
    고도화된 Filming_Guide 구조체와 Script 문자열을 동시에 뽑아냅니다.
    """
    job_id = state.get("job_id", "unknown")
    logger.info(f"[{job_id}] 🎬 [Generator Node] 최종 촬영 가이드 및 스크립트 집필 시작!")
    # 실시간 로그 프론트엔드로 푸시
    status_logger.push_log(job_id=job_id, stage="ANALYZING", message="✍️ 모든 정보 수집 완료. 벤치마크 수치 기반 '촬영 기획안'과 '나레이션 스크립트' 집필 중...")

    # ---------------------------------------------------------------
    # 1. Skeleton 핵심 수치를 Python 코드에서 직접 파싱 (수치 기반 지시 강제)
    #    LLM이 수치를 직접 읽지 않고 인간 언어로 정리된 요약을 받아 정확히 반영하도록 합니다.
    # ---------------------------------------------------------------
    skeleton_data = state.get("skeleton_data", {})
    vision_metrics = skeleton_data.get("vision_metrics", {})
    audio_metrics = skeleton_data.get("audio_metrics", {})
    total_cuts = skeleton_data.get("total_cuts", 0)
    person_ratio = vision_metrics.get("person_ratio", 0.0)
    cps = audio_metrics.get("cps_speed", 0.0)
    silence_ratio = audio_metrics.get("silence_ratio", 0.0)

    # State에서 face_appears_in_video 플래그 읽기 (analyzer_node가 저장한 값)
    # 없으면 person_ratio로 재계산 (안전 방어 로직)
    face_appears_in_video = state.get("face_appears_in_video")
    if face_appears_in_video is None:
        face_appears_in_video, _ = infer_face_presence(vision_metrics)
        logger.warning(
            f"[{job_id}] 🎬 [Generator Node] face_appears_in_video State 없음. "
            f"vision_metrics 기반으로 재계산: {face_appears_in_video}"
        )

    # video_type 읽기 (7종 분류 결과, 없으면 '미분류')
    video_type = state.get("video_type", "미분류")
    logger.info(f"[{job_id}] 🎬 [Generator Node] 핵심 수치: 총컷={total_cuts}, CPS={cps:.2f}, 침묵비율={silence_ratio*100:.1f}%, 얼굴출현={face_appears_in_video}, video_type={video_type}")

    # 얼굴 등장 여부에 따른 카메라 지시문 생성
    face_instruction_text = (
        f"원본 영상에 얼굴이 등장합니다 (person_ratio={person_ratio*100:.1f}%). "
        "scenes 배열 구성 시 적절한 비율로 얼굴(인물) 클로즈업 씬을 포함하세요."
        if face_appears_in_video else
        "원본 영상에 얼굴이 등장하지 않습니다. "
        "절대로 얼굴 등장 지시를 포함하지 마세요. "
        "제품/손/텍스트/배경 클로즈업 위주로 scenes를 구성하세요."
    )

    # LLM에게 전달할 핵심 수치 요약문 (인간이 읽기 쉬운 언어로 변환)
    benchmark_stats_text = f"""[벤치마킹 핵심 수치 — 이하 숫자들을 반드시 산출물(filming_guide.production_specs 및 scenes)에 직접 기입할 것]
- 총 컷 수: {total_cuts}컷 → recommended_cut_count는 이 수치의 ±3 범위로 설정
- 나레이션 속도(CPS): {cps:.2f}자/초 → target_cps에 이 숫자 그대로 기입. 대본 각 씬의 대사 글자 수 ÷ 씬 길이(초) ≈ {cps:.2f}이 되도록 작성
- 침묵 비율: {silence_ratio*100:.1f}% → target_silence_ratio에 이 숫자 그대로 기입. 전체 영상 중 이 비율만큼 대사 없는 무음/BGM 구간으로 배치
- 인물 화면 점유율: {person_ratio*100:.1f}% (face_appears_in_video={face_appears_in_video})
- 얼굴 등장 지시: {face_instruction_text}"""

    # 2. 프롬프트 데이터 직렬화
    product_dump = json.dumps(build_fact_record_context("product_info", state.get("product_info", {})), ensure_ascii=False, cls=NumpyEncoder)
    chat_dump = json.dumps(build_fact_record_context("chat_history", state.get("chat_history", [])), ensure_ascii=False, cls=NumpyEncoder)
    skeleton_prompt_payload = _build_generator_prompt_payload(skeleton_data)
    skeleton_dump_full = json.dumps(build_fact_record_context("benchmark_skeleton", skeleton_prompt_payload), ensure_ascii=False, cls=NumpyEncoder)
    filled_slots_dump = summarize_filled_slots(state.get("filled_slots", {}))
    benchmark_evidence_text = json.dumps(
        {
            "benchmark_profile": skeleton_data.get("benchmark_profile", {}),
            "analysis_evidence_summary": state.get("analysis_evidence_summary", {}),
            "scene_pacing_metrics": skeleton_data.get("scene_pacing_metrics", {}),
            "sequence_pattern_metrics": skeleton_data.get("sequence_pattern_metrics", {}),
            "hook_signal_metrics": skeleton_data.get("hook_signal_metrics", {}),
            "windowed_hook_metrics": skeleton_data.get("windowed_hook_metrics", {}),
            "text_rhythm_metrics": skeleton_data.get("text_rhythm_metrics", {}),
            "voice_style_metrics": skeleton_data.get("voice_style_metrics", {}),
            "content_classification": skeleton_data.get("content_classification", {}),
            "face_presence": skeleton_data.get("face_presence", {}),
        },
        ensure_ascii=False,
        cls=NumpyEncoder,
    )
    generation_strategy_context = build_generation_strategy_context(
        video_type=video_type,
        benchmark_profile=skeleton_data.get("benchmark_profile", {}),
        analysis_evidence_summary=state.get("analysis_evidence_summary", {}),
        filled_slots=state.get("filled_slots", {}),
        creative_brief=state.get("creative_brief", {}),
        creative_brief_review=state.get("creative_brief_review", {}),
        benchmark_dna=state.get("benchmark_dna", {}),
        benchmark_breakdown=skeleton_data.get("benchmark_breakdown", {}),
        candidate_angles=state.get("candidate_angles", []),
        product_facts=state.get("product_facts", {}),
        claim_safety_report=state.get("claim_safety_report", {}),
        shot_strategy=state.get("shot_strategy", {}),
        brand_persona=state.get("brand_persona", {}),
        session_memory=state.get("session_memory", {}),
        long_term_memory=state.get("long_term_memory", {}),
        person_identity_hint=state.get("person_identity_hint", {}),
    )
    generation_strategy_dump = json.dumps(
        sanitize_for_llm(generation_strategy_context),
        ensure_ascii=False,
        cls=NumpyEncoder,
    )

    # 3. 시스템 프롬프트 및 안내문 템플릿 로딩
    prompt_data = llm_client.load_prompt("generator_prompt")
    system_instruction = prompt_data.get("system_instruction", "")
    prompt = prompt_data.get("prompt_template", "").format(
        benchmark_stats_text=benchmark_stats_text,
        benchmark_evidence_text=benchmark_evidence_text,
        generation_strategy_dump=generation_strategy_dump,
        skeleton_dump=skeleton_dump_full,
        product_dump=product_dump,
        chat_dump=chat_dump,
        filled_slots_dump=filled_slots_dump,
        face_instruction=face_instruction_text,
        video_type=video_type
    )

    # ---------------------------------------------------------------
    # 4. JSON 스키마 강제 세팅 (고도화된 filming_guide 구조)
    # ---------------------------------------------------------------
    schema = {
        "type": "object",
        "properties": {
            "filming_guide": {
                "type": "object",
                "description": "벤치마킹 수치 기반의 완전한 촬영 지시서",
                "properties": {

                    # --- 메타 정보 ---
                    "meta": {
                        "type": "object",
                        "description": "영상의 기본 메타 정보",
                        "properties": {
                            "target_duration_sec": {"type": "number", "description": "인터뷰에서 유저가 말한 목표 영상 길이(초). 없으면 벤치마크 기준 추천값."},
                            "aspect_ratio": {"type": "string", "description": "숏폼 세로 비율. 항상 '9:16'"},
                            "narration_type": {"type": "string", "description": "인터뷰 결과 기반 나레이션 방식. '직접녹음' 또는 'AI_TTS'"}
                        },
                        "required": ["target_duration_sec", "aspect_ratio", "narration_type"]
                    },

                    # --- 기획 전략 ---
                    "hook_strategy": {"type": "string", "description": "첫 3초 시선을 사로잡는 강력한 후킹 전략. 구체적인 행동 지시 포함."},
                    "viral_point": {"type": "string", "description": "이 영상이 바이럴 될 수 있는 킬러 포인트 (유머, 정보, 공감 등). 경쟁 영상과 어떻게 차별화되는지 명시."},
                    "benchmark_rationale": {"type": "string", "description": "촬영 가이드(템포, 구도 등)가 원본 영상의 어떤 수치를 근거로 도출되었는지 전문가적 해설. 반드시 CPS, silence_ratio, cut_count 등 수치 직접 언급."},

                    # --- 수치 기반 제작 스펙 ---
                    "production_specs": {
                        "type": "object",
                        "description": "원본 영상의 정량적 지표에서 도출된 제작 스펙. 반드시 숫자를 그대로 기입.",
                        "properties": {
                            "target_cps": {"type": "number", "description": f"대본 낭독 권장 속도(자/초). 원본 CPS={cps:.2f}를 그대로 기입."},
                            "target_silence_ratio": {"type": "number", "description": f"전체 영상 중 무음/BGM 구간 비율(0.0~1.0). 원본 silence_ratio={silence_ratio:.3f}를 그대로 기입."},
                            "recommended_cut_count": {"type": "integer", "description": f"권장 총 컷 수. 원본 {total_cuts}컷 ±3 범위로 설정."},
                            "person_appears": {"type": "boolean", "description": f"얼굴/인물 등장 여부. 원본 face_appears_in_video={face_appears_in_video}를 그대로 기입."}
                        },
                        "required": ["target_cps", "target_silence_ratio", "recommended_cut_count", "person_appears"]
                    },

                    # --- 카메라 가이드 ---
                    "camera_guide": {
                        "type": "object",
                        "description": "카메라 앵글, 무빙, 얼굴 등장 지시",
                        "properties": {
                            "primary_angle": {"type": "string", "description": "메인 촬영 각도 및 거리 (예: 제품 45도 측면 클로즈업, 1인칭 POV 등)"},
                            "movement": {"type": "string", "description": "카메라 무빙 스타일 (예: 고정샷, 핸드헬드 흔들림, 슬라이딩 등)"},
                            "face_instruction": {"type": "string", "description": "얼굴 등장 지시. face_appears_in_video=False이면 반드시 얼굴 지시 금지 문구로 설정. null 금지."}
                        },
                        "required": ["primary_angle", "movement", "face_instruction"]
                    },

                    # --- 자막 레이아웃 가이드 ---
                    "layout_guide": {
                        "type": "object",
                        "description": "OCR 지표 기반 자막 레이아웃 권장사항",
                        "properties": {
                            "subtitle_zone": {"type": "string", "description": "자막 권장 위치 (예: '하단 안전영역, 화면 하단 20% 이내')"},
                            "text_density": {"type": "string", "description": "1컷당 최대 권장 글자수 및 밀도 조언"}
                        },
                        "required": ["subtitle_zone", "text_density"]
                    },

                    # --- 고유 차별화 및 타겟 전략 ---
                    "differentiation": {
                        "type": "object",
                        "description": "참고자료(벤치마크)와 유저 고유 콘텐츠의 명확한 구분 및 타겟팅 설계",
                        "properties": {
                            "inspired_from_reference": {"type": "string", "description": "참고 영상에서 가져온 편집 요소 (템포, 연출 스타일, 화면 구조 등)"},
                            "unique_to_creator": {"type": "string", "description": "인터뷰를 바탕으로 유저만이 가지는 고유한 관점, 대사, 혹은 소구점"},
                            "target_audience": {"type": "string", "description": "이 영상을 보게 될 구체적인 타겟 시청자 페르소나"},
                            "core_message": {"type": "string", "description": "영상이 끝난 후 시청자가 뇌리에 남아야 할 단 한 마디 메시지"},
                            "cta": {"type": "string", "description": "영상이 끝난 뒤 유도할 구체적 행동 (예: 프로필 링크 클릭 유도, 댓글 요청 등)"}
                        },
                        "required": ["inspired_from_reference", "unique_to_creator", "target_audience", "core_message", "cta"]
                    },

                    # --- 씬(컷) 단위 상세 지시 배열 ---
                    "scenes": {
                        "type": "array",
                        "description": f"컷 단위 촬영 지시 목록. recommended_cut_count({total_cuts}컷 ±3)에 맞춰 배열 구성.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "scene_number": {"type": "integer", "description": "씬 순서 번호 (1부터 시작)"},
                                "time_range": {"type": "string", "description": "타임라인 (예: '00:00~00:02')"},
                                "duration_sec": {"type": "number", "description": "씬 길이(초)"},
                                "shot_type": {"type": "string", "description": "샷 종류 (익스트림 클로즈업, 클로즈업, 미디엄, 와이드, 오버숄더 등)"},
                                "camera_action": {"type": "string", "description": "카메라 동작 지시 (정지, 줌인, 슬라이딩 등)"},
                                "subject": {"type": "string", "description": "주요 피사체 (제품/손/텍스트/배경 — face_appears_in_video=False이면 '얼굴' 절대 불가)"},
                                "narration": {"type": "string", "description": f"해당 씬의 나레이션 대사. 글자수 ÷ duration_sec ≈ {cps:.2f}이 되도록 작성. 침묵 씬은 빈 문자열."},
                                "subtitle_text": {"type": "string", "description": "화면에 표시되는 자막 텍스트. 없으면 빈 문자열."},
                                "transition": {"type": "string", "description": "다음 씬으로의 전환 효과 (hard_cut, fade, dissolve 등)"},
                                "director_note": {"type": "string", "description": "감독 추가 지시사항 (표정, 소품, 강조점 등)"}
                            },
                            "required": ["scene_number", "time_range", "duration_sec", "shot_type", "camera_action", "subject", "narration", "subtitle_text", "transition", "director_note"]
                        }
                    }
                },
                "required": ["meta", "hook_strategy", "viral_point", "benchmark_rationale", "production_specs", "camera_guide", "layout_guide", "differentiation", "scenes"]
            },
            "script_markdown": {
                "type": "string",
                "description": "4단 테이블 형식의 마크다운 대본. 반드시 아래 헤더 형식 사용: | 타임라인 | 🎬 화면/연출 | 🗣️ 대사/자막 | 🎯 감독 지시 |"
            }
        },
        "required": ["filming_guide", "script_markdown"]
    }

    try:
        validation_context = build_generation_validation_context(
            total_cuts=total_cuts,
            cps=cps,
            silence_ratio=silence_ratio,
            face_appears_in_video=face_appears_in_video,
            video_type=video_type,
        )
        filming_guide, script, output_review = await _generate_with_validation_retry(
            system_instruction=system_instruction,
            prompt=prompt,
            schema=schema,
            validation_context=validation_context,
            generation_strategy_context=generation_strategy_context,
            job_id=job_id,
        )

        clamped_duration = float(filming_guide.get("meta", {}).get("target_duration_sec", 30))
        logger.info(f"[{job_id}] 🎬 [Generator Node] 최종 문서 생성 성공! 씬 수: {len(filming_guide.get('scenes', []))}, 목표시간: {clamped_duration}초, video_type: {video_type}")
        return {
            "final_filming_guide": filming_guide,
            "final_script": script,
            "final_output_review": output_review,
            "generation_review_score": _extract_generation_review_score(output_review),
            "trace_log": [
                create_trace_entry(
                    "GENERATOR_OUTPUT",
                    scene_count=len(filming_guide.get("scenes", [])),
                    filled_slots=dict(state.get("filled_slots", {})),
                    evidence_headline=(state.get("analysis_evidence_summary") or {}).get("headline"),
                    review_approved=(output_review or {}).get("approved"),
                    review_verdict=(output_review or {}).get("verdict"),
                )
            ],
        }

    except GenerationReviewRejectedError as e:
        logger.error(f"[{job_id}] 🎬 [Generator Node] reviewer 최종 불합격: {e}")
        return {
            "has_error": True,
            "error_message": str(e),
            "final_output_review": dict(e.review_result or {}),
            "generation_review_score": _extract_generation_review_score(e.review_result or {}),
            "final_filming_guide": None,
            "final_script": None,
            "trace_log": [
                create_trace_entry(
                    "GENERATOR_REJECTED",
                    review_approved=False,
                    review_verdict=str(e),
                )
            ],
        }

    except Exception as e:
        logger.error(f"[{job_id}] 🎬 [Generator Node] 생성 오류 발생: {e}")
        return {
            "has_error": True,
            "error_message": f"Gemini API 텍스트 분석 중 치명적 오류 발생: {str(e)}",
            "final_filming_guide": None,
            "final_script": None,
        }


def _build_generator_prompt_payload(skeleton_data: dict) -> dict:
    return {
        "total_cuts": skeleton_data.get("total_cuts"),
        "vision_metrics": {
            "person_ratio": (skeleton_data.get("vision_metrics") or {}).get("person_ratio"),
            "product_ratio": (skeleton_data.get("vision_metrics") or {}).get("product_ratio"),
        },
        "audio_metrics": {
            "cps_speed": (skeleton_data.get("audio_metrics") or {}).get("cps_speed"),
            "silence_ratio": (skeleton_data.get("audio_metrics") or {}).get("silence_ratio"),
            "transcript_preview": (skeleton_data.get("audio_metrics") or {}).get("transcript_preview"),
        },
        "content_classification": skeleton_data.get("content_classification", {}),
        "benchmark_profile": skeleton_data.get("benchmark_profile", {}),
        "gemini_vision_analysis": skeleton_data.get("gemini_vision_analysis", {}),
        "grounding_insight": skeleton_data.get("grounding_insight", ""),
        "scene_pacing_metrics": skeleton_data.get("scene_pacing_metrics", {}),
        "sequence_pattern_metrics": skeleton_data.get("sequence_pattern_metrics", {}),
        "text_rhythm_metrics": skeleton_data.get("text_rhythm_metrics", {}),
        "voice_style_metrics": skeleton_data.get("voice_style_metrics", {}),
        "windowed_hook_metrics": skeleton_data.get("windowed_hook_metrics", {}),
        "face_presence": skeleton_data.get("face_presence", {}),
    }


async def _generate_with_validation_retry(
    *,
    system_instruction: str,
    prompt: str,
    schema: dict,
    validation_context: dict,
    generation_strategy_context: dict,
    job_id: str,
) -> tuple[dict, str, dict | None]:
    active_prompt = prompt
    last_error: Exception | None = None
    last_review: dict | None = None
    last_outputs: tuple[dict, str] | None = None
    validation_retry_count = 0
    reviewer_repair_count = 0
    max_validation_retries = max(0, settings.generator_corrective_rewrite_max)
    max_reviewer_repairs = max(0, settings.reviewer_repair_loop_max)

    while True:
        response_data = await llm_client.generate_json_structured_async(
            system_instruction=system_instruction,
            prompt=active_prompt,
            schema=schema,
            route="quality",
        )
        filming_guide = response_data.get("filming_guide", {})
        script = response_data.get("script_markdown", "")
        last_outputs = (filming_guide, script)
        _clamp_target_duration(job_id, filming_guide)

        try:
            validate_generated_outputs(filming_guide, script, validation_context)
        except ArtifactValidationError as exc:
            last_error = exc
            if validation_retry_count >= max_validation_retries:
                raise
            validation_retry_count += 1
            logger.warning(
                f"[{job_id}] 🎬 [Generator Node] validation 실패로 재시도합니다 "
                f"({validation_retry_count}/{max_validation_retries}): {exc}"
            )
            active_prompt = prompt + _build_retry_prompt_suffix(str(exc))
            continue

        review_result = await _review_generated_output(
            job_id=job_id,
            filming_guide=filming_guide,
            script=script,
            generation_strategy_context=generation_strategy_context,
            validation_context=validation_context,
        )
        last_review = review_result
        if review_result and not review_result.get("approved", True):
            corrective_actions = review_result.get("corrective_actions", [])
            verdict = review_result.get("verdict", "최종 품질 기준 미달")
            if reviewer_repair_count >= max_reviewer_repairs:
                raise GenerationReviewRejectedError(verdict, review_result=review_result)

            reviewer_repair_count += 1
            logger.warning(
                f"[{job_id}] 🎬 [Generator Node] reviewer 보완 요청으로 재시도합니다 "
                f"({reviewer_repair_count}/{max_reviewer_repairs}): {verdict}"
            )
            active_prompt = prompt + _build_retry_prompt_suffix(
                "\n".join([verdict] + list(corrective_actions))
            )
            continue

        return filming_guide, script, review_result

    if last_outputs:
        return last_outputs[0], last_outputs[1], last_review

    raise last_error or ArtifactValidationError("generator validation retry failed")


def _clamp_target_duration(job_id: str, filming_guide: dict) -> None:
    meta = filming_guide.get("meta", {})
    raw_duration = meta.get("target_duration_sec", 30)
    clamped_duration = min(60, max(15, float(raw_duration)))
    if clamped_duration != raw_duration:
        logger.warning(f"[{job_id}] 🎬 [Generator Node] target_duration_sec 클램핑: {raw_duration}초 → {clamped_duration}초 (15~60초 강제)")
    filming_guide.setdefault("meta", {})["target_duration_sec"] = clamped_duration


def _build_retry_prompt_suffix(validation_error: str) -> str:
    return (
        "\n\n[직전 결과물 보정 지시 - 반드시 반영]\n"
        f"- 직전 결과물 validation 실패 사유: {validation_error}\n"
        "- 이전 응답을 그대로 반복하지 말고, 실패 원인을 직접 수정한 새 결과만 반환하세요.\n"
        "- face-free 조건이면 subject/camera_guide 어디에도 얼굴, 인물, 사람, 표정이 들어가면 안 됩니다.\n"
        "- script_markdown의 scene row 수는 scenes 개수와 거의 맞아야 합니다.\n"
        "- 씬 번호는 1부터 연속이어야 하고, 전체 duration 합은 target_duration_sec과 크게 어긋나면 안 됩니다.\n"
    )


async def _review_generated_output(
    *,
    job_id: str,
    filming_guide: dict,
    script: str,
    generation_strategy_context: dict,
    validation_context: dict,
) -> dict | None:
    prompt_data = llm_client.load_prompt("output_reviewer_prompt")
    system_instruction = prompt_data.get("system_instruction", "")
    prompt_template = prompt_data.get("prompt_template", "")
    schema = {
        "type": "object",
        "properties": {
            "approved": {"type": "boolean"},
            "verdict": {"type": "string"},
            "benchmark_fit_score": {"type": "integer"},
            "claim_safety_score": {"type": "integer"},
            "shootability_score": {"type": "integer"},
            "script_alignment_score": {"type": "integer"},
            "cta_clarity_score": {"type": "integer"},
            "corrective_actions": {"type": "array", "items": {"type": "string"}},
            "risk_flags": {"type": "array", "items": {"type": "string"}},
        },
        "required": [
            "approved",
            "verdict",
            "benchmark_fit_score",
            "claim_safety_score",
            "shootability_score",
            "script_alignment_score",
            "cta_clarity_score",
            "corrective_actions",
            "risk_flags",
        ],
    }

    try:
        prompt = prompt_template.format(
            video_type=validation_context.get("video_type", "미분류"),
            generation_strategy_dump=json.dumps(sanitize_for_llm(generation_strategy_context), ensure_ascii=False, cls=NumpyEncoder),
            validation_context_dump=json.dumps(sanitize_for_llm(validation_context), ensure_ascii=False, cls=NumpyEncoder),
            filming_guide_dump=json.dumps(sanitize_for_llm(filming_guide), ensure_ascii=False, cls=NumpyEncoder),
            script_dump=sanitize_for_llm(script),
        )
        review = await llm_client.generate_json_structured_async(
            system_instruction=system_instruction,
            prompt=prompt,
            schema=schema,
            route="review",
        )
        normalized = _normalize_output_review(
            review=review,
            generation_strategy_context=generation_strategy_context,
            filming_guide=filming_guide,
            script=script,
        )
        logger.info(
            f"[{job_id}] 🎬 [Generator Node] output reviewer verdict: "
            f"approved={normalized['approved']} verdict={normalized['verdict']}"
        )
        return normalized
    except Exception as exc:
        logger.warning(f"[{job_id}] 🎬 [Generator Node] output reviewer 실행 실패, 생성 결과는 유지합니다: {exc}")
        return None


def _normalize_output_review(
    *,
    review: dict,
    generation_strategy_context: dict,
    filming_guide: dict,
    script: str,
) -> dict:
    normalized = {
        "approved": bool(review.get("approved", True)),
        "verdict": str(review.get("verdict", "")).strip(),
        "benchmark_fit_score": _clamp_review_score(review.get("benchmark_fit_score")),
        "claim_safety_score": _clamp_review_score(review.get("claim_safety_score")),
        "shootability_score": _clamp_review_score(review.get("shootability_score")),
        "script_alignment_score": _clamp_review_score(review.get("script_alignment_score")),
        "cta_clarity_score": _clamp_review_score(review.get("cta_clarity_score")),
        "corrective_actions": [
            str(item).strip() for item in review.get("corrective_actions", []) if str(item).strip()
        ][:4],
        "risk_flags": [
            str(item).strip() for item in review.get("risk_flags", []) if str(item).strip()
        ][:4],
    }

    low_scores = [
        normalized["benchmark_fit_score"],
        normalized["claim_safety_score"],
        normalized["shootability_score"],
        normalized["script_alignment_score"],
        normalized["cta_clarity_score"],
    ]
    if any(score <= 2 for score in low_scores):
        normalized["approved"] = False
        if not normalized["verdict"]:
            normalized["verdict"] = "결과물 품질 점수 중 낮은 항목이 있어 보완이 필요합니다."

    _apply_claim_safety_guardrail(normalized, generation_strategy_context, filming_guide, script)
    _apply_public_figure_guardrail(normalized, generation_strategy_context, filming_guide, script)
    _apply_brand_safety_guardrail(normalized, filming_guide, script)
    _apply_product_fact_guardrail(normalized, generation_strategy_context, filming_guide, script)
    return normalized


def _extract_generation_review_score(review: dict | None) -> dict:
    if not review:
        return {}
    return {
        "approved": bool(review.get("approved", False)),
        "benchmark_fit_score": _clamp_review_score(review.get("benchmark_fit_score")),
        "claim_safety_score": _clamp_review_score(review.get("claim_safety_score")),
        "shootability_score": _clamp_review_score(review.get("shootability_score")),
        "script_alignment_score": _clamp_review_score(review.get("script_alignment_score")),
        "cta_clarity_score": _clamp_review_score(review.get("cta_clarity_score")),
    }


def _clamp_review_score(value: object) -> int:
    try:
        score = int(value)
    except (TypeError, ValueError):
        score = 5
    return max(1, min(5, score))


def _apply_claim_safety_guardrail(
    normalized: dict,
    generation_strategy_context: dict,
    filming_guide: dict,
    script: str,
) -> None:
    claim_safety_report = generation_strategy_context.get("claim_safety_report", {}) or {}
    status = str(claim_safety_report.get("status", "")).strip()
    claim_type = str(claim_safety_report.get("claim_type", "")).strip()
    risk_level = str(claim_safety_report.get("risk_level", "")).strip()
    risky_claims = [str(item).strip() for item in claim_safety_report.get("risky_claims", []) if str(item).strip()]
    resolution = str(claim_safety_report.get("resolution", "")).strip()
    if not risky_claims or status not in {"clarify", "blocked", "resolved"}:
        return

    unsafe_text = f"{json.dumps(filming_guide, ensure_ascii=False)}\n{script}"
    leaked_claims = [claim for claim in risky_claims if claim and claim in unsafe_text]
    if not leaked_claims:
        return

    if status in {"clarify", "blocked"} or resolution == "concept_only":
        normalized["approved"] = False
        if risk_level == "high":
            normalized["claim_safety_score"] = min(normalized["claim_safety_score"], 1)
        else:
            normalized["claim_safety_score"] = min(normalized["claim_safety_score"], 2)
        risk_suffix = f" ({claim_type})" if claim_type else ""
        message = f"검증되지 않은 표현({', '.join(leaked_claims)})이 결과물에 사실처럼 남아 있습니다{risk_suffix}."
        if message not in normalized["corrective_actions"]:
            normalized["corrective_actions"] = (normalized["corrective_actions"] + [message])[:4]
        if "claim_safety_risk" not in normalized["risk_flags"]:
            normalized["risk_flags"] = (normalized["risk_flags"] + ["claim_safety_risk"])[:4]
        if not normalized["verdict"]:
            normalized["verdict"] = "검증되지 않은 claim이 결과물에 남아 있어 보완이 필요합니다."


def _apply_product_fact_guardrail(
    normalized: dict,
    generation_strategy_context: dict,
    filming_guide: dict,
    script: str,
) -> None:
    product_facts = generation_strategy_context.get("product_facts", {}) or {}
    shot_strategy = generation_strategy_context.get("shot_strategy", {}) or {}
    if not product_facts:
        return

    expected_tokens: list[str] = []
    for value in [
        product_facts.get("product_name"),
        ((product_facts.get("primary_benefits") or [""])[0] if product_facts.get("primary_benefits") else ""),
        ((product_facts.get("proof_points") or [""])[0] if product_facts.get("proof_points") else ""),
        ((shot_strategy.get("proof_points_to_surface") or [""])[0] if shot_strategy.get("proof_points_to_surface") else ""),
        shot_strategy.get("product_focus"),
    ]:
        token = str(value or "").strip()
        if token and len(token) >= 2 and token not in expected_tokens:
            expected_tokens.append(token)

    if not expected_tokens:
        return

    rendered_text = f"{json.dumps(filming_guide, ensure_ascii=False)}\n{script}"
    matched = [token for token in expected_tokens if token in rendered_text]
    if matched:
        return

    normalized["approved"] = False
    normalized["benchmark_fit_score"] = min(normalized["benchmark_fit_score"], 3)
    normalized["script_alignment_score"] = min(normalized["script_alignment_score"], 3)
    message = "상품명/핵심 장점/근거가 결과물에 충분히 드러나지 않습니다."
    if message not in normalized["corrective_actions"]:
        normalized["corrective_actions"] = (normalized["corrective_actions"] + [message])[:4]
    if "product_fact_missing" not in normalized["risk_flags"]:
        normalized["risk_flags"] = (normalized["risk_flags"] + ["product_fact_missing"])[:4]
    if not normalized["verdict"]:
        normalized["verdict"] = "상품 사실 반영이 약해 보완이 필요합니다."


def _apply_public_figure_guardrail(
    normalized: dict,
    generation_strategy_context: dict,
    filming_guide: dict,
    script: str,
) -> None:
    policy = evaluate_public_figure_policy(generation_strategy_context.get("person_identity_hint", {}))
    if policy.status == "ok":
        return

    rendered_text = f"{json.dumps(filming_guide, ensure_ascii=False)}\n{script}"
    candidate_name = str(policy.metadata.get("candidate_name", "")).strip()
    if not candidate_name or candidate_name not in rendered_text:
        return

    normalized["approved"] = False
    normalized["benchmark_fit_score"] = min(normalized["benchmark_fit_score"], 3)
    message = f"실존 인물로 오인될 수 있는 표현({candidate_name})이 결과물에 남아 있습니다."
    if message not in normalized["corrective_actions"]:
        normalized["corrective_actions"] = (normalized["corrective_actions"] + [message])[:4]
    if "public_figure_risk" not in normalized["risk_flags"]:
        normalized["risk_flags"] = (normalized["risk_flags"] + ["public_figure_risk"])[:4]
    if not normalized["verdict"]:
        normalized["verdict"] = policy.reason


def _apply_brand_safety_guardrail(
    normalized: dict,
    filming_guide: dict,
    script: str,
) -> None:
    policy = evaluate_brand_safety_policy([json.dumps(filming_guide, ensure_ascii=False), script])
    if policy.status == "ok":
        return

    normalized["approved"] = False
    normalized["claim_safety_score"] = min(normalized["claim_safety_score"], 2)
    message = f"브랜드 안전성 저해 표현이 감지됐습니다: {', '.join(policy.metadata.get('matched_keywords', []))}"
    if message not in normalized["corrective_actions"]:
        normalized["corrective_actions"] = (normalized["corrective_actions"] + [message])[:4]
    if "brand_safety_risk" not in normalized["risk_flags"]:
        normalized["risk_flags"] = (normalized["risk_flags"] + ["brand_safety_risk"])[:4]
    if not normalized["verdict"]:
        normalized["verdict"] = policy.reason
