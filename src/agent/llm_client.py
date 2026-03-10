"""
Epic 4: Gemini API LLM Wrapper
==============================
Google Gemini API 래퍼 클래스입니다.

[설계 의도]
- `google-genai` 최신 공식 SDK 활용 반영 (AsyncClient 지원)
- 프롬프트 템플릿 로딩, JSON Structured Output 강제 기능 통합
- 초기 PoC 한정으로 로컬 LLM을 대체하여 안정적인 추론 컨텍스트 제공
"""
import os
import json
import yaml
import asyncio
from typing import Dict, Any, Optional

# 최신 google-genai (>=1.0) SDK
from google import genai
from google.genai import types

from src.utils.settings import settings
from src.utils.status_logger import logger

class GeminiClient:
    def __init__(self, model_name: str | None = None):
        """
        :param model_name: 미지정 시 settings.gemini_model_name 사용
        """
        api_key = settings.gemini_api_key
        if not api_key:
            logger.warning("[GeminiClient] GEMINI_API_KEY가 환경 변수에 없습니다. 시스템 동작이 실패할 수 있습니다.")

        self.api_key = api_key
        self.model_name = model_name or settings.gemini_model_name
        self._prompt_cache = {}

    def _create_client(self):
        return genai.Client(api_key=self.api_key)

    def _close_client(self, client) -> None:
        try:
            client.close()
        except Exception as close_error:
            logger.warning(f"[GeminiClient] client 종료 중 경고: {close_error}")

    def _generate_content_sync(self, *, contents, config):
        client = self._create_client()
        try:
            return client.models.generate_content(
                model=self.model_name,
                contents=contents,
                config=config,
            )
        finally:
            self._close_client(client)

    def load_prompt(self, prompt_name: str) -> Dict[str, str]:
        """
        주어진 prompt_name 의 yaml 파일을 읽어와 파싱합니다.
        메모리에 캐싱해두어 성능 손실을 방지합니다.
        """
        if prompt_name in self._prompt_cache:
            return self._prompt_cache[prompt_name]
            
        # bukae-ai/src/agent/prompts/ 폴더 안의 yaml 파일을 탐색
        base_dir = os.path.dirname(os.path.abspath(__file__))
        yaml_path = os.path.join(base_dir, "prompts", f"{prompt_name}.yaml")
        
        try:
            with open(yaml_path, "r", encoding="utf-8") as f:
                prompt_data = yaml.safe_load(f)
                self._prompt_cache[prompt_name] = prompt_data
                return prompt_data
        except FileNotFoundError:
            logger.error(f"[GeminiClient] 프롬프트 파일을 찾을 수 없습니다: {yaml_path}")
            return {"system_instruction": "", "prompt_template": ""}
        except Exception as e:
            logger.error(f"[GeminiClient] 프롬프트 파싱 중 오류 발생: {e}")
            return {"system_instruction": "", "prompt_template": ""}

    async def generate_text_async(self, system_instruction: str, prompt: str) -> str:
        """가장 기본적인 텍스트(Markdown) 기반의 응답 생성 (비동기)"""
        logger.info(f"[GeminiClient] {self.model_name} 추론 시작 (일반 텍스트 모드 Async)")
        
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.7 # 약간의 창의성 허용
        )
        
        response = await asyncio.to_thread(
            self._generate_content_sync,
            contents=prompt,
            config=config,
        )
        return response.text

    async def generate_json_structured_async(self, system_instruction: str, prompt: str, schema: Dict[str, Any]) -> Dict[str, Any]:
        """
        API 자체 레벨에서 반환 포맷을 강제하는 JSON Structured Output 기능. (비동기)
        응답 파싱 과정에서의 예외(JSONDecodeError)를 원천봉쇄합니다.
        
        :param schema: pydantic 모델을 활용할 수도 있으나, 여기서는 순수 Json Schema 명세 기반(오버헤드 감소)
        """
        logger.info(f"[GeminiClient] {self.model_name} 추론 시작 (Structured JSON 모드 Async)")
        
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.2, # JSON 키-밸류의 구조적 안정성을 위해 낮은 온도 세팅
            response_mime_type="application/json",
            # Gemini-specific schema parsing (google.genai SDK)
            response_schema=schema
        )
        
        try:
            response = await asyncio.to_thread(
                self._generate_content_sync,
                contents=prompt,
                config=config,
            )
            # JSON 텍스트 파싱하여 dict 반환
            return json.loads(response.text)
            
        except json.JSONDecodeError as je:
             logger.error(f"[GeminiClient] Gemini가 유효하지 않은 JSON을 반환했습니다: {response.text}")
             raise je
        except Exception as e:
             logger.error(f"[GeminiClient] API 통신 또는 알 수 없는 예외: {str(e)}")
             raise e

    async def generate_vision_analysis_async(
        self,
        frame_bytes_list: list,
        transcript_preview: str,
        clip_context: str = "",
    ) -> dict:
        """
        영상 대표 프레임(이미지 bytes 리스트)과 STT 대사를 멀티모달로 전달하여
        Gemini Vision이 영상 내용을 직접 이해하고 구조화된 분석 결과를 반환합니다.

        :param frame_bytes_list: 프레임 JPEG bytes 리스트 (최대 12장 권장)
        :param transcript_preview: STT 전사 대사 미리보기 (최대 500자)
        :param clip_context: CLIP 분류 결과 텍스트 (컨텍스트 보강용, 없어도 무관)
        :return: 영상 심층 분석 결과 딕셔너리
        """
        logger.info(
            f"[GeminiClient] {self.model_name} Vision 멀티모달 분석 시작 "
            f"(프레임 수: {len(frame_bytes_list)}장)"
        )

        # JSON 응답 스키마 정의 (Gemini Structured Output 강제)
        schema = {
            "type": "object",
            "properties": {
                "detected_content_type": {
                    "type": "string",
                    "description": "영상의 콘텐츠 유형 (예: 게임 플레이, 먹방, 운동 루틴, 여행 브이로그, 상품 홍보)"
                },
                "game_title_guess": {
                    "type": "string",
                    "description": "영상이 게임 관련이면 게임 제목 추정 (예: 리그 오브 레전드, 배틀그라운드). 아니면 빈 문자열."
                },
                "core_summary": {
                    "type": "string",
                    "description": "영상의 전체 흐름과 주제를 2~3문장으로 명확히 요약 (예: 30대 남성을 타겟으로 한 유머러스한 비타민 홍보 영상)"
                },
                "hook_strategy": {
                    "type": "string",
                    "description": "첫 3초 훅(Hook) 전략 상세 분석: 텍스트, 시각적 요소, 특정 타겟 호명 등 첫 시선을 어떻게 끌었는지 묘사"
                },
                "story_structure": {
                    "type": "string",
                    "description": "스토리/플롯 구성 단계 분해 (Hook -> Problem -> Resolve -> CTA 형태 등)"
                },
                "viral_elements": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "시청자의 공감/공유를 이끌어낸 핵심 바이럴 요소 (예: 보편적 문제점 나열, 타겟 콕 집어 명시 등)"
                },
                "editing_points": {
                    "type": "string",
                    "description": "자막 스타일, 컷 전환 속도, UI 배치, 시각 효과 등 구체적인 영상 편집 및 연출 포인트"
                },
                "visual_style": {
                    "type": "string",
                    "description": "전반적인 화면 촬영/분위기 묘사"
                },
                "detected_elements": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "화면에서 감지된 주요 오브젝트/텍스트 리스트"
                },
                "audio_style_guess": {
                    "type": "string",
                    "description": "대사음성/효과음 스타일 추정"
                },
                "estimated_audience": {
                    "type": "string",
                    "description": "정확하고 구체화된 예상 타겟 시청자층 묘사 (예: 30대 직장인 남성)"
                },
                "grounding_search_query": {
                    "type": "string",
                    "description": "이 영상 포맷/트렌드와 관련된 구글 알파벳 검색 쿼리 (알고리즘 연계 파악용)"
                }
            },
            "required": [
                "detected_content_type", "game_title_guess", "core_summary",
                "hook_strategy", "story_structure", "viral_elements",
                "editing_points", "visual_style", "detected_elements",
                "audio_style_guess", "estimated_audience", "grounding_search_query"
            ]
        }

        # 멀티모달 contents 구성 (텍스트 + 이미지 혼합)
        context_text = (
            f"[CLIP 사전 분류 결과]\n{clip_context}\n\n" if clip_context else ""
        )
        transcript_text = (
            f"[STT로 추출된 영상 대사 (최대 500자)]\n{transcript_preview}\n\n"
            if transcript_preview
            else "[음성 대사 없음]\n\n"
        )

        instruction_text = (
            "위의 영상 프레임들과 대사 텍스트를 보고 아래 항목을 숏츠 기획자(PD) 시점에서 아주 상세하게 딥다이브 분석해줘. "
            "단순 요약이 아니라, 첫 3초 훅(Hook) 기법, 장면 전개(스토리 라인), 시각적 편집/자막 스타일, "
            "타겟층의 공감을 이끌어낸 핵심 바이럴 요소들을 아주 정교하게 분해해서 설명해."
        )

        # 이미지 파트 구성 (google.genai의 Part 타입 사용)
        image_parts = [
            types.Part.from_bytes(data=frame_bytes, mime_type="image/jpeg")
            for frame_bytes in frame_bytes_list
        ]

        contents = [
            context_text + transcript_text + instruction_text,
            *image_parts
        ]

        config = types.GenerateContentConfig(
            system_instruction=(
                "너는 유튜브 숏츠 기획 전문 PD야. "
                "제공된 영상 프레임과 대사를 분석하여 반드시 지정된 JSON 형식으로만 응답해."
            ),
            temperature=0.2,
            response_mime_type="application/json",
            response_schema=schema,
        )

        try:
            response = await asyncio.to_thread(
                self._generate_content_sync,
                contents=contents,
                config=config,
            )
            result = json.loads(response.text)
            logger.info(
                f"[GeminiClient] Vision 분석 완료 → "
                f"콘텐츠: {result.get('detected_content_type', '미상')}, "
                f"게임: {result.get('game_title_guess', '없음')}"
            )
            return result
        except json.JSONDecodeError as je:
            logger.error(f"[GeminiClient] Vision 응답 JSON 파싱 실패: {je}")
            raise je
        except Exception as e:
            logger.error(f"[GeminiClient] Vision API 오류: {e}")
            raise e

    async def generate_grounded_content_async(self, prompt: str) -> str:
        """
        Google Search Grounding이 활성화된 텍스트 생성 메서드.
        실시간 Google 검색 결과를 참조하여 트렌드 정보를 포함한 응답을 생성합니다.

        :param prompt: 검색 기반으로 답변을 구성할 프롬프트
        :return: Grounding 검색 결과가 반영된 마크다운 텍스트
        """
        logger.info(f"[GeminiClient] {self.model_name} Google Grounding 검색 시작...")

        config = types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.1,  # Grounding 시 낮은 온도 → 사실 기반 응답 강화
        )

        try:
            response = await asyncio.to_thread(
                self._generate_content_sync,
                contents=prompt,
                config=config,
            )
            result_text = response.text
            logger.info(
                f"[GeminiClient] Grounding 검색 완료 "
                f"(응답 길이: {len(result_text)}자)"
            )
            return result_text
        except Exception as e:
            logger.error(f"[GeminiClient] Grounding API 오류: {e}")
            # Grounding 실패해도 파이프라인은 계속 진행 (선택적 기능)
            return ""


# 싱글톤 인스턴스: 각 노드에서 재활용
llm_client = GeminiClient()
