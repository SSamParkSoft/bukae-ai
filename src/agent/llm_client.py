"""
Epic 4: Gemini API LLM Wrapper
==============================
Google Gemini API (`gemini-2.5-flash` 추천)와 통신하는 래퍼 클래스입니다.

[설계 의도]
- `google-genai` 최신 공식 SDK 활용 반영 (AsyncClient 지원)
- 프롬프트 템플릿 로딩, JSON Structured Output 강제 기능 통합
- 초기 PoC 한정으로 로컬 LLM을 대체하여 안정적인 추론 컨텍스트 제공
"""
import os
import json
import yaml
from typing import Dict, Any, Optional

# 최신 google-genai (>=1.0) SDK
from google import genai
from google.genai import types

from src.utils.settings import settings
from src.utils.status_logger import logger

class GeminiClient:
    def __init__(self, model_name: str = "gemini-2.5-flash-lite"):
        """
        :param model_name: 기본 추천은 빠르고 저렴하며 1M 토큰을 지원하는 'gemini-2.5-flash'
        """
        api_key = settings.gemini_api_key
        if not api_key:
            logger.warning("[GeminiClient] GEMINI_API_KEY가 환경 변수에 없습니다. 시스템 동작이 실패할 수 있습니다.")
            
        self.client = genai.Client(api_key=api_key)
        self.model_name = model_name
        self._prompt_cache = {}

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
        
        # genai>=1.0.0 SDK의 aio 클라이언트 사용
        response = await self.client.aio.models.generate_content(
            model=self.model_name,
            contents=prompt,
            config=config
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
            response = await self.client.aio.models.generate_content(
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
