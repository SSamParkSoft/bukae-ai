"""
Epic 4: Gemini API LLM Wrapper
==============================
Google Gemini API (`gemini-2.5-flash` 추천)와 통신하는 래퍼 클래스입니다.

[설계 의도]
- `google-genai` 최신 공식 SDK 활용
- 프롬프트 템플릿 로딩, JSON Structured Output 강제 기능 통합
- 초기 PoC 한정으로 로컬 LLM을 대체하여 안정적인 추론 컨텍스트 제공
"""
import os
import json
from typing import Dict, Any, Optional

# 최신 google-genai (>=1.0) SDK
from google import genai
from google.genai import types

from src.utils.settings import env_settings
from src.utils.status_logger import logger

class GeminiClient:
    def __init__(self, model_name: str = "gemini-2.5-flash"):
        """
        :param model_name: 기본 추천은 빠르고 저렴하며 1M 토큰을 지원하는 'gemini-2.5-flash'
        """
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            logger.warning("[GeminiClient] GEMINI_API_KEY가 환경 변수에 없습니다. 시스템 동작이 실패할 수 있습니다.")
            
        self.client = genai.Client(api_key=api_key)
        self.model_name = model_name
        
    def generate_text(self, system_instruction: str, prompt: str) -> str:
        """가장 기본적인 텍스트(Markdown) 기반의 응답 생성"""
        logger.info(f"[GeminiClient] {self.model_name} 추론 시작 (일반 텍스트 모드)")
        
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.7 # 약간의 창의성 허용
        )
        
        response = self.client.models.generate_content(
            model=self.model_name,
            contents=prompt,
            config=config
        )
        
        return response.text

    def generate_json_structured(self, system_instruction: str, prompt: str, schema: Dict[str, Any]) -> Dict[str, Any]:
        """
        API 자체 레벨에서 반환 포맷을 강제하는 JSON Structured Output 기능.
        응답 파싱 과정에서의 예외(JSONDecodeError)를 원천봉쇄합니다.
        
        :param schema: pydantic 모델을 활용할 수도 있으나, 여기서는 순수 Json Schema 명세 기반(오버헤드 감소)
        """
        logger.info(f"[GeminiClient] {self.model_name} 추론 시작 (Structured JSON 모드)")
        
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.2, # JSON 키-밸류의 구조적 안정성을 위해 낮은 온도 세팅
            response_mime_type="application/json",
            # Gemini-specific schema parsing (google.genai SDK)
            response_schema=schema
        )
        
        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=config
            )
            # JSON 텍스트 파싱하여 dict 반환
            return json.loads(response.text)
            
        except json.JSONDecodeError as je:
             logger.error(f"[GeminiClient] Gemini가 유효하지 않은 JSON을 반환했습니다: {response.text}")
             raise je
        except Exception as e:
             logger.error(f"[GeminiClient] API 통신 또는 알 수 없는 예외: {str(e)}")
             raise e

# 싱글톤 인스턴스: 각 노드에서 재활용
llm_client = GeminiClient(model_name="gemini-2.5-flash")
