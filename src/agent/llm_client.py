"""
Epic 4: Gemini API LLM Wrapper
==============================
운영 환경에서는 노드 역할별 모델 라우팅과 Vertex AI 모드를 지원합니다.
"""
import os
import json
import yaml
import asyncio
import time
import re
from pathlib import Path
from typing import Any, Dict, Optional, Literal

# 최신 google-genai (>=1.0) SDK
from google import genai
from google.genai import types

from src.agent.gemini_costing import format_gemini_cost_summary
from src.agent.model_armor import protect_prompt
from src.platform.observability.ai_events import emit_gemini_observability_event
from src.utils.concurrency import async_concurrency_limit
from src.utils.settings import settings
from src.utils.runtime_logger import logger

class GeminiClient:
    def __init__(self, model_name: str | None = None):
        """
        :param model_name: 미지정 시 settings.gemini_model_name 사용
        """
        api_key = settings.gemini_api_key
        self.api_key = api_key
        self.model_name = model_name or settings.gemini_model_name
        self._prompt_cache = {}
        self._prompt_path_cache: dict[str, Path] | None = None

    def _create_client(self):
        if settings.vertex_ai_enabled:
            return genai.Client(
                vertexai=True,
                project=settings.google_cloud_project,
                location=settings.google_cloud_location,
            )
        if not self.api_key:
            logger.warning("[GeminiClient] GEMINI_API_KEY가 없어 Gemini 호출을 시작할 수 없습니다.")
            raise RuntimeError("Gemini API key is not configured")
        return genai.Client(api_key=self.api_key)

    def _close_client(self, client) -> None:
        try:
            client.close()
        except Exception as close_error:
            logger.warning(f"[GeminiClient] client 종료 중 경고: {close_error}")

    def _resolve_model_name(
        self,
        *,
        route: Literal["fast", "quality", "review"] | None = None,
        model_name: str | None = None,
    ) -> str:
        if model_name:
            return model_name
        if route == "fast":
            return settings.gemini_fast_model_name
        if route == "review":
            return settings.gemini_review_model_name
        if route == "quality":
            return settings.gemini_quality_model_name
        return self.model_name

    @staticmethod
    def _route_concurrency_limit(route: Literal["fast", "quality", "review"] | None) -> tuple[str, int]:
        if route == "fast":
            return "gemini.fast", int(settings.gemini_fast_concurrency or 0)
        if route == "quality":
            return "gemini.quality", int(settings.gemini_quality_concurrency or 0)
        if route == "review":
            return "gemini.review", int(settings.gemini_review_concurrency or 0)
        return "gemini.default", int(settings.gemini_default_concurrency or 0)

    @staticmethod
    def _extract_json_payload(text: str) -> str | None:
        raw_text = str(text or "").strip()
        if not raw_text:
            return None

        fence_markers = ("```json", "```JSON", "```")
        normalized = raw_text
        for marker in fence_markers:
            normalized = normalized.replace(marker, "")
        normalized = normalized.strip()

        candidate_ranges: list[tuple[int, int]] = []
        first_object = normalized.find("{")
        last_object = normalized.rfind("}")
        if first_object != -1 and last_object != -1 and first_object < last_object:
            candidate_ranges.append((first_object, last_object + 1))

        first_array = normalized.find("[")
        last_array = normalized.rfind("]")
        if first_array != -1 and last_array != -1 and first_array < last_array:
            candidate_ranges.append((first_array, last_array + 1))

        for start, end in candidate_ranges:
            candidate = normalized[start:end].strip()
            if candidate:
                return candidate
        return None

    @staticmethod
    def _repair_json_candidate(text: str) -> str | None:
        candidate = str(text or "").strip()
        if not candidate:
            return None

        for marker in ("```json", "```JSON", "```"):
            candidate = candidate.replace(marker, "")
        candidate = candidate.strip()

        first_object = candidate.find("{")
        first_array = candidate.find("[")
        start_candidates = [index for index in (first_object, first_array) if index != -1]
        if start_candidates:
            candidate = candidate[min(start_candidates):].strip()

        candidate = re.sub(r",(\s*[}\]])", r"\1", candidate)

        stack: list[str] = []
        for char in candidate:
            if char == "{":
                stack.append("}")
            elif char == "[":
                stack.append("]")
            elif char in ("}", "]"):
                if stack and stack[-1] == char:
                    stack.pop()
                else:
                    return None

        if stack:
            candidate = candidate + "".join(reversed(stack))
        candidate = re.sub(r",(\s*[}\]])", r"\1", candidate)
        return candidate

    @classmethod
    def _candidate_json_variants(cls, text: str) -> list[str]:
        variants: list[str] = []

        def add(value: str | None) -> None:
            normalized = str(value or "").strip()
            if normalized and normalized not in variants:
                variants.append(normalized)

        raw_text = str(text or "").strip()
        extracted = cls._extract_json_payload(raw_text)

        add(raw_text)
        add(extracted)
        add(cls._repair_json_candidate(raw_text))
        add(cls._repair_json_candidate(extracted or ""))

        return variants

    @classmethod
    def _parse_json_response_text(cls, text: str) -> Dict[str, Any]:
        raw_text = str(text or "").strip()
        if not raw_text:
            raise json.JSONDecodeError("Empty JSON response", raw_text, 0)

        last_error: json.JSONDecodeError | None = None
        for candidate in cls._candidate_json_variants(raw_text):
            try:
                parsed = json.loads(candidate)
            except json.JSONDecodeError as exc:
                last_error = exc
                continue

            if not isinstance(parsed, dict):
                raise json.JSONDecodeError("Structured JSON response must be an object", raw_text, 0)
            return parsed

        if last_error is not None:
            raise last_error
        raise json.JSONDecodeError("Structured JSON response must be an object", raw_text, 0)

    @staticmethod
    def _preview_text(text: str, *, max_length: int = 600) -> str:
        normalized = " ".join(str(text or "").split())
        if len(normalized) <= max_length:
            return normalized
        return normalized[: max_length - 3] + "..."

    @staticmethod
    def _nearby_text(text: str, *, center: int, radius: int = 160) -> str:
        if not text:
            return ""
        start = max(0, center - radius)
        end = min(len(text), center + radius)
        snippet = text[start:end]
        return snippet.replace("\n", "\\n")

    @classmethod
    def _json_error_diagnostics(
        cls,
        text: str,
        error: json.JSONDecodeError,
    ) -> dict[str, Any]:
        raw_text = str(text or "")
        return {
            "line": error.lineno,
            "column": error.colno,
            "position": error.pos,
            "response_length": len(raw_text),
            "open_braces": raw_text.count("{"),
            "close_braces": raw_text.count("}"),
            "open_brackets": raw_text.count("["),
            "close_brackets": raw_text.count("]"),
            "near_error": cls._nearby_text(raw_text, center=error.pos),
        }

    @staticmethod
    def _schema_summary(schema: Dict[str, Any]) -> str:
        properties = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if not isinstance(properties, dict):
            return "no-properties"
        keys = [str(key) for key in properties.keys()][:8]
        return ",".join(keys) if keys else "no-properties"

    @staticmethod
    def _usage_summary(response: Any, *, model_name: str) -> str:
        usage = getattr(response, "usage_metadata", None)
        return format_gemini_cost_summary(model_name, usage)

    @staticmethod
    def _response_text(response: Any | None) -> str:
        return str(getattr(response, "text", "") or "")

    @staticmethod
    def _response_payload_dict(response: Any | None) -> dict[str, Any] | None:
        if response is None:
            return None
        if isinstance(response, dict):
            return response
        for method_name in ("to_json_dict", "model_dump"):
            dump_method = getattr(response, method_name, None)
            if not callable(dump_method):
                continue
            try:
                payload = dump_method()
            except Exception:
                continue
            if isinstance(payload, dict):
                return payload
        return None

    @staticmethod
    def _normalize_finish_reason(finish_reason: Any) -> str:
        if finish_reason is None:
            return ""
        if isinstance(finish_reason, dict):
            for key in ("name", "value", "reason"):
                normalized = str(finish_reason.get(key) or "").strip()
                if normalized:
                    return normalized
            return ""
        return str(getattr(finish_reason, "name", finish_reason) or "").strip()

    @classmethod
    def _candidate_finish_reason(cls, candidate: Any) -> str:
        if candidate is None:
            return ""
        if isinstance(candidate, dict):
            finish_reason = candidate.get("finish_reason") or candidate.get("finishReason")
        else:
            finish_reason = (
                getattr(candidate, "finish_reason", None)
                or getattr(candidate, "finishReason", None)
            )
        return cls._normalize_finish_reason(finish_reason)

    @classmethod
    def _extract_finish_reason(cls, response: Any | None) -> str:
        if response is None:
            return ""

        candidates = getattr(response, "candidates", None) or []
        if candidates:
            finish_reason = cls._candidate_finish_reason(candidates[0])
            if finish_reason:
                return finish_reason

        payload = cls._response_payload_dict(response)
        if isinstance(payload, dict):
            payload_candidates = payload.get("candidates")
            if isinstance(payload_candidates, list) and payload_candidates:
                finish_reason = cls._candidate_finish_reason(payload_candidates[0])
                if finish_reason:
                    return finish_reason
        return ""

    def _generate_content_sync(self, *, contents, config, model_name: str):
        client = self._create_client()
        try:
            return client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )
        finally:
            self._close_client(client)

    async def _generate_content_async(
        self,
        *,
        contents,
        config,
        model_name: str,
        route: Literal["fast", "quality", "review"] | None = None,
        prompt_name: str | None = None,
        timeout_seconds: float | None = None,
    ):
        timeout_seconds = float(timeout_seconds or settings.gemini_request_timeout_seconds or 90.0)
        limiter_name, limiter_value = self._route_concurrency_limit(route)
        try:
            async with async_concurrency_limit(limiter_name, limiter_value, logger=logger):
                return await asyncio.wait_for(
                    asyncio.to_thread(
                        self._generate_content_sync,
                        contents=contents,
                        config=config,
                        model_name=model_name,
                    ),
                    timeout=timeout_seconds,
                )
        except asyncio.TimeoutError as exc:
            logger.error(
                f"[GeminiClient] Gemini 응답 시간 초과 "
                f"prompt={prompt_name or 'unknown'} model={model_name} timeout_seconds={timeout_seconds}"
            )
            raise TimeoutError(
                f"Gemini 응답이 {timeout_seconds:.1f}초 안에 도착하지 않았습니다."
            ) from exc

    @staticmethod
    def _log_slow_call(*, model_name: str, prompt_name: str | None, started_at: float) -> None:
        elapsed_ms = int((time.perf_counter() - started_at) * 1000)
        if elapsed_ms >= int(settings.gemini_slow_call_threshold_ms or 20000):
            logger.warning(
                f"[GeminiClient] 느린 Gemini 호출 감지 "
                f"prompt={prompt_name or 'unknown'} model={model_name} elapsed_ms={elapsed_ms} "
                f"threshold_ms={int(settings.gemini_slow_call_threshold_ms or 20000)}"
            )

    def load_prompt(self, prompt_name: str) -> Dict[str, str]:
        """
        주어진 prompt_name 의 yaml 파일을 읽어와 파싱합니다.
        메모리에 캐싱해두어 성능 손실을 방지합니다.
        """
        if prompt_name in self._prompt_cache:
            return self._prompt_cache[prompt_name]

        yaml_path = self._resolve_prompt_path(prompt_name)
        
        try:
            with open(yaml_path, "r", encoding="utf-8") as f:
                prompt_data = yaml.safe_load(f) or {}
                prompt_data.setdefault("prompt_version", f"{settings.prompt_bundle_version}:{prompt_name}")
                prompt_data.setdefault("system_instruction", "")
                prompt_data.setdefault("prompt_template", "")
                self._prompt_cache[prompt_name] = prompt_data
                return prompt_data
        except FileNotFoundError:
            logger.error(f"[GeminiClient] 프롬프트 파일을 찾을 수 없습니다: {yaml_path}")
            return {
                "system_instruction": "",
                "prompt_template": "",
                "prompt_version": f"{settings.prompt_bundle_version}:{prompt_name}",
            }
        except Exception as e:
            logger.error(f"[GeminiClient] 프롬프트 파싱 중 오류 발생: {e}")
            return {
                "system_instruction": "",
                "prompt_template": "",
                "prompt_version": f"{settings.prompt_bundle_version}:{prompt_name}",
            }

    def _resolve_prompt_path(self, prompt_name: str) -> Path:
        prompt_index = self._build_prompt_path_index()
        filename = f"{prompt_name}.yaml"
        if filename in prompt_index:
            return prompt_index[filename]

        base_dir = Path(__file__).resolve().parent
        return base_dir / "prompts" / filename

    def _build_prompt_path_index(self) -> dict[str, Path]:
        if self._prompt_path_cache is not None:
            return self._prompt_path_cache

        prompts_dir = Path(__file__).resolve().parent / "prompts"
        prompt_index: dict[str, Path] = {}
        duplicate_names: dict[str, list[str]] = {}
        for path in sorted(prompts_dir.rglob("*.yaml")):
            existing = prompt_index.get(path.name)
            if existing is not None:
                duplicate_names.setdefault(path.name, [str(existing)]).append(str(path))
                continue
            prompt_index[path.name] = path

        if duplicate_names:
            logger.error(f"[GeminiClient] 중복 프롬프트 파일명이 있습니다: {duplicate_names}")

        self._prompt_path_cache = prompt_index
        return prompt_index

    def resolve_prompt_version(self, prompt_name: str) -> str:
        return str(self.load_prompt(prompt_name).get("prompt_version") or f"{settings.prompt_bundle_version}:{prompt_name}")

    async def generate_text_async(
        self,
        system_instruction: str,
        prompt: str,
        *,
        route: Literal["fast", "quality", "review"] | None = None,
        model_name: str | None = None,
    ) -> str:
        """가장 기본적인 텍스트(Markdown) 기반의 응답 생성 (비동기)"""
        resolved_model_name = self._resolve_model_name(route=route, model_name=model_name)
        started_at = time.perf_counter()
        logger.info(f"[GeminiClient] {resolved_model_name} 추론 시작 (일반 텍스트 모드 Async)")
        system_instruction, prompt = protect_prompt(
            system_instruction=system_instruction,
            prompt=prompt,
            metadata={"route": route or "default", "model_name": resolved_model_name},
        )
        
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.7 # 약간의 창의성 허용
        )
        
        response = await self._generate_content_async(
            contents=prompt,
            config=config,
            model_name=resolved_model_name,
            route=route,
        )
        self._log_slow_call(model_name=resolved_model_name, prompt_name=None, started_at=started_at)
        return response.text

    async def generate_json_structured_async(
        self,
        system_instruction: str,
        prompt: str,
        schema: Dict[str, Any],
        *,
        route: Literal["fast", "quality", "review"] | None = None,
        model_name: str | None = None,
        temperature: float | None = None,
        prompt_name: str | None = None,
        max_output_tokens: int | None = None,
        timeout_seconds: float | None = None,
    ) -> Dict[str, Any]:
        """
        API 자체 레벨에서 반환 포맷을 강제하는 JSON Structured Output 기능. (비동기)
        응답 파싱 과정에서의 예외(JSONDecodeError)를 원천봉쇄합니다.
        
        :param schema: pydantic 모델을 활용할 수도 있으나, 여기서는 순수 Json Schema 명세 기반(오버헤드 감소)
        """
        resolved_model_name = self._resolve_model_name(route=route, model_name=model_name)
        started_at = time.perf_counter()
        logger.info(
            f"[GeminiClient] {resolved_model_name} 추론 시작 (Structured JSON 모드 Async) "
            f"prompt={prompt_name or 'unknown'} route={route or 'default'} "
            f"prompt_length={len(prompt)} system_instruction_length={len(system_instruction)} "
            f"schema_keys={self._schema_summary(schema)} "
            f"max_output_tokens={max_output_tokens} timeout_seconds={timeout_seconds}"
        )
        system_instruction, prompt = protect_prompt(
            system_instruction=system_instruction,
            prompt=prompt,
            metadata={"route": route or "default", "model_name": resolved_model_name},
        )
        
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.2 if temperature is None else temperature, # 구조 안정성은 유지하되 프롬프트별 탐색 여지는 허용
            response_mime_type="application/json",
            # Gemini-specific schema parsing (google.genai SDK)
            response_schema=schema,
            max_output_tokens=max_output_tokens,
        )
        
        try:
            response = await self._generate_content_async(
                contents=prompt,
                config=config,
                model_name=resolved_model_name,
                route=route,
                prompt_name=prompt_name,
                timeout_seconds=timeout_seconds,
            )
            response_text = self._response_text(response)
            finish_reason = self._extract_finish_reason(response) or "unknown"
            parsed = self._parse_json_response_text(response_text)
            elapsed_ms = int((time.perf_counter() - started_at) * 1000)
            self._log_slow_call(model_name=resolved_model_name, prompt_name=prompt_name, started_at=started_at)
            logger.info(
                f"[GeminiClient] {resolved_model_name} 추론 완료 "
                f"prompt={prompt_name or 'unknown'} elapsed_ms={elapsed_ms} "
                f"response_length={len(response_text)} finish_reason={finish_reason} "
                f"root_keys={','.join(list(parsed.keys())[:8]) or 'none'} "
                f"{self._usage_summary(response, model_name=resolved_model_name)}"
            )
            await emit_gemini_observability_event(
                event_name="llm:call_complete",
                model_name=resolved_model_name,
                model_route=route or "default",
                prompt_name=prompt_name,
                usage_metadata=getattr(response, "usage_metadata", None),
                latency_ms=elapsed_ms,
                finish_reason=finish_reason,
                validation_status="passed",
                payload_summary={
                    "mode": "structured_json",
                    "response_length": len(response_text),
                    "root_keys": list(parsed.keys())[:8],
                    "schema_keys": self._schema_summary(schema),
                    "prompt_length": len(prompt),
                    "system_instruction_length": len(system_instruction),
                    "max_output_tokens": max_output_tokens,
                    "timeout_seconds": timeout_seconds,
                },
            )
            return parsed
        except json.JSONDecodeError as je:
            response = locals().get("response")
            response_text = self._response_text(response)
            finish_reason = self._extract_finish_reason(response) or "unknown"
            diagnostics = self._json_error_diagnostics(response_text, je)
            logger.warning(
                f"[GeminiClient] Structured JSON 파싱 실패 - prompt={prompt_name or 'unknown'} "
                f"model={resolved_model_name} elapsed_ms={int((time.perf_counter() - started_at) * 1000)} "
                f"prompt_length={len(prompt)} response_length={len(response_text)} "
                f"finish_reason={finish_reason} "
                f"schema_keys={self._schema_summary(schema)} "
                f"line={diagnostics['line']} column={diagnostics['column']} pos={diagnostics['position']} "
                f"brace_balance={diagnostics['open_braces'] - diagnostics['close_braces']} "
                f"bracket_balance={diagnostics['open_brackets'] - diagnostics['close_brackets']} "
                f"near_error={diagnostics['near_error']} "
                f"preview={self._preview_text(response_text)}. 저온 재시도를 수행합니다."
            )
            retry_config = types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.0,
                response_mime_type="application/json",
                response_schema=schema,
                max_output_tokens=max_output_tokens,
            )
            try:
                retry_response = await self._generate_content_async(
                    contents=prompt,
                    config=retry_config,
                    model_name=resolved_model_name,
                    route=route,
                    prompt_name=prompt_name,
                    timeout_seconds=timeout_seconds,
                )
                retry_text = self._response_text(retry_response)
                retry_finish_reason = self._extract_finish_reason(retry_response) or "unknown"
                parsed = self._parse_json_response_text(retry_text)
                elapsed_ms = int((time.perf_counter() - started_at) * 1000)
                self._log_slow_call(model_name=resolved_model_name, prompt_name=prompt_name, started_at=started_at)
                logger.info(
                    f"[GeminiClient] {resolved_model_name} 저온 재시도 성공 "
                    f"prompt={prompt_name or 'unknown'} elapsed_ms={elapsed_ms} "
                    f"response_length={len(retry_text)} finish_reason={retry_finish_reason} "
                    f"root_keys={','.join(list(parsed.keys())[:8]) or 'none'} "
                    f"{self._usage_summary(retry_response, model_name=resolved_model_name)}"
                )
                await emit_gemini_observability_event(
                    event_name="llm:json_retry_success",
                    model_name=resolved_model_name,
                    model_route=route or "default",
                    prompt_name=prompt_name,
                    usage_metadata=getattr(retry_response, "usage_metadata", None),
                    latency_ms=elapsed_ms,
                    finish_reason=retry_finish_reason,
                    validation_status="repaired",
                    payload_summary={
                        "mode": "structured_json",
                        "response_length": len(retry_text),
                        "first_response_length": len(response_text),
                        "root_keys": list(parsed.keys())[:8],
                        "schema_keys": self._schema_summary(schema),
                        "prompt_length": len(prompt),
                        "system_instruction_length": len(system_instruction),
                        "max_output_tokens": max_output_tokens,
                        "timeout_seconds": timeout_seconds,
                    },
                )
                return parsed
            except json.JSONDecodeError as retry_error:
                retry_response = locals().get("retry_response")
                retry_text = self._response_text(retry_response)
                retry_finish_reason = self._extract_finish_reason(retry_response) or "unknown"
                retry_diagnostics = self._json_error_diagnostics(retry_text or response_text, retry_error)
                logger.error(
                    f"[GeminiClient] Gemini가 유효하지 않은 JSON을 반환했습니다: "
                    f"prompt={prompt_name or 'unknown'} model={resolved_model_name} "
                    f"elapsed_ms={int((time.perf_counter() - started_at) * 1000)} "
                    f"prompt_length={len(prompt)} first_response_length={len(response_text)} "
                    f"retry_response_length={len(retry_text)} "
                    f"first_finish_reason={finish_reason} retry_finish_reason={retry_finish_reason} "
                    f"schema_keys={self._schema_summary(schema)} "
                    f"retry_line={retry_diagnostics['line']} retry_column={retry_diagnostics['column']} "
                    f"retry_pos={retry_diagnostics['position']} "
                    f"retry_brace_balance={retry_diagnostics['open_braces'] - retry_diagnostics['close_braces']} "
                    f"retry_bracket_balance={retry_diagnostics['open_brackets'] - retry_diagnostics['close_brackets']} "
                    f"first_preview={self._preview_text(response_text)} "
                    f"retry_preview={self._preview_text(retry_text or response_text)} "
                    f"retry_near_error={retry_diagnostics['near_error']}"
                )
                await emit_gemini_observability_event(
                    event_name="llm:json_parse_failed",
                    model_name=resolved_model_name,
                    model_route=route or "default",
                    prompt_name=prompt_name,
                    usage_metadata=getattr(retry_response, "usage_metadata", None),
                    latency_ms=int((time.perf_counter() - started_at) * 1000),
                    finish_reason=retry_finish_reason,
                    validation_status="failed",
                    failure_category=type(retry_error).__name__,
                    failure_reason=str(retry_error),
                    payload_summary={
                        "mode": "structured_json",
                        "first_response_length": len(response_text),
                        "retry_response_length": len(retry_text),
                        "schema_keys": self._schema_summary(schema),
                        "prompt_length": len(prompt),
                        "system_instruction_length": len(system_instruction),
                        "max_output_tokens": max_output_tokens,
                        "timeout_seconds": timeout_seconds,
                    },
                )
                raise retry_error
        except Exception as e:
            logger.error(
                f"[GeminiClient] API 통신 또는 알 수 없는 예외: prompt={prompt_name or 'unknown'} "
                f"model={resolved_model_name} elapsed_ms={int((time.perf_counter() - started_at) * 1000)} "
                f"type={type(e).__name__} detail={str(e)}"
            )
            await emit_gemini_observability_event(
                event_name="llm:call_failed",
                model_name=resolved_model_name,
                model_route=route or "default",
                prompt_name=prompt_name,
                latency_ms=int((time.perf_counter() - started_at) * 1000),
                validation_status="failed",
                failure_category=type(e).__name__,
                failure_reason=str(e),
                payload_summary={
                    "mode": "structured_json",
                    "schema_keys": self._schema_summary(schema),
                    "prompt_length": len(prompt),
                    "system_instruction_length": len(system_instruction),
                    "max_output_tokens": max_output_tokens,
                    "timeout_seconds": timeout_seconds,
                },
            )
            raise e

    async def generate_grounded_json_structured_async(
        self,
        system_instruction: str,
        prompt: str,
        schema: Dict[str, Any],
        *,
        route: Literal["fast", "quality", "review"] | None = None,
        model_name: str | None = None,
        temperature: float | None = None,
        prompt_name: str | None = None,
        timeout_seconds: float | None = None,
    ) -> Dict[str, Any]:
        """
        Google Search Grounding + Structured JSON Output을 동시에 사용하는 모드.
        최신 웹 맥락이 필요한 분석 결과를 JSON schema로 고정해서 받는다.
        """
        resolved_model_name = self._resolve_model_name(route=route, model_name=model_name)
        resolved_prompt_name = prompt_name or "grounded_structured"
        started_at = time.perf_counter()
        logger.info(
            f"[GeminiClient] {resolved_model_name} 추론 시작 (Grounded Structured JSON 모드 Async) "
            f"prompt={resolved_prompt_name} route={route or 'default'} "
            f"prompt_length={len(prompt)} system_instruction_length={len(system_instruction)} "
            f"schema_keys={self._schema_summary(schema)} grounding=google_search"
        )
        system_instruction, prompt = protect_prompt(
            system_instruction=system_instruction,
            prompt=prompt,
            metadata={"route": route or "default", "model_name": resolved_model_name, "grounding": "google_search"},
        )

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.2 if temperature is None else temperature,
            response_mime_type="application/json",
            response_schema=schema,
            tools=[types.Tool(google_search=types.GoogleSearch())],
        )

        try:
            response = await self._generate_content_async(
                contents=prompt,
                config=config,
                model_name=resolved_model_name,
                prompt_name=resolved_prompt_name,
                timeout_seconds=timeout_seconds,
            )
            response_text = self._response_text(response)
            finish_reason = self._extract_finish_reason(response) or "unknown"
            parsed = self._parse_json_response_text(response_text)
            elapsed_ms = int((time.perf_counter() - started_at) * 1000)
            self._log_slow_call(model_name=resolved_model_name, prompt_name=resolved_prompt_name, started_at=started_at)
            logger.info(
                f"[GeminiClient] {resolved_model_name} 추론 완료 "
                f"prompt={resolved_prompt_name} elapsed_ms={elapsed_ms} "
                f"response_length={len(response_text)} finish_reason={finish_reason} "
                f"root_keys={','.join(list(parsed.keys())[:8]) or 'none'} "
                f"{self._usage_summary(response, model_name=resolved_model_name)}"
            )
            await emit_gemini_observability_event(
                event_name="llm:call_complete",
                model_name=resolved_model_name,
                model_route=route or "default",
                prompt_name=resolved_prompt_name,
                usage_metadata=getattr(response, "usage_metadata", None),
                latency_ms=elapsed_ms,
                finish_reason=finish_reason,
                validation_status="passed",
                payload_summary={
                    "mode": "grounded_structured_json",
                    "grounding": "google_search",
                    "response_length": len(response_text),
                    "root_keys": list(parsed.keys())[:8],
                    "schema_keys": self._schema_summary(schema),
                    "prompt_length": len(prompt),
                    "system_instruction_length": len(system_instruction),
                    "timeout_seconds": timeout_seconds,
                },
            )
            return parsed
        except json.JSONDecodeError as je:
            response = locals().get("response")
            response_text = self._response_text(response)
            finish_reason = self._extract_finish_reason(response) or "unknown"
            logger.error(
                f"[GeminiClient] Grounded JSON 응답 파싱 실패: prompt={resolved_prompt_name} "
                f"model={resolved_model_name} elapsed_ms={int((time.perf_counter() - started_at) * 1000)} "
                f"prompt_length={len(prompt)} response_length={len(response_text)} "
                f"finish_reason={finish_reason} "
                f"preview={self._preview_text(response_text)}"
            )
            await emit_gemini_observability_event(
                event_name="llm:json_parse_failed",
                model_name=resolved_model_name,
                model_route=route or "default",
                prompt_name=resolved_prompt_name,
                usage_metadata=getattr(response, "usage_metadata", None),
                latency_ms=int((time.perf_counter() - started_at) * 1000),
                finish_reason=finish_reason,
                validation_status="failed",
                failure_category=type(je).__name__,
                failure_reason=str(je),
                payload_summary={
                    "mode": "grounded_structured_json",
                    "grounding": "google_search",
                    "response_length": len(response_text),
                    "schema_keys": self._schema_summary(schema),
                    "prompt_length": len(prompt),
                    "system_instruction_length": len(system_instruction),
                    "timeout_seconds": timeout_seconds,
                },
            )
            raise je
        except Exception as e:
            logger.error(
                f"[GeminiClient] Grounded Structured API 오류: prompt={resolved_prompt_name} "
                f"model={resolved_model_name} elapsed_ms={int((time.perf_counter() - started_at) * 1000)} "
                f"type={type(e).__name__} detail={str(e)}"
            )
            await emit_gemini_observability_event(
                event_name="llm:call_failed",
                model_name=resolved_model_name,
                model_route=route or "default",
                prompt_name=resolved_prompt_name,
                latency_ms=int((time.perf_counter() - started_at) * 1000),
                validation_status="failed",
                failure_category=type(e).__name__,
                failure_reason=str(e),
                payload_summary={
                    "mode": "grounded_structured_json",
                    "grounding": "google_search",
                    "schema_keys": self._schema_summary(schema),
                    "prompt_length": len(prompt),
                    "system_instruction_length": len(system_instruction),
                    "timeout_seconds": timeout_seconds,
                },
            )
            raise e

    async def generate_vision_analysis_async(
        self,
        frame_bytes_list: list,
        transcript_preview: str,
        clip_context: str = "",
        *,
        route: Literal["fast", "quality", "review"] | None = "quality",
        model_name: str | None = None,
    ) -> dict:
        """
        영상 대표 프레임(이미지 bytes 리스트)과 STT 대사를 멀티모달로 전달하여
        Gemini Vision이 영상 내용을 직접 이해하고 구조화된 분석 결과를 반환합니다.

        :param frame_bytes_list: 프레임 JPEG bytes 리스트 (최대 12장 권장)
        :param transcript_preview: STT 전사 대사 미리보기 (최대 500자)
        :param clip_context: CLIP 분류 결과 텍스트 (컨텍스트 보강용, 없어도 무관)
        :return: 영상 심층 분석 결과 딕셔너리
        """
        resolved_model_name = self._resolve_model_name(route=route, model_name=model_name)
        logger.info(
            f"[GeminiClient] {resolved_model_name} Vision 멀티모달 분석 시작 "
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
            started_at = time.perf_counter()
            response = await self._generate_content_async(
                contents=contents,
                config=config,
                model_name=resolved_model_name,
                prompt_name="vision_deep_dive",
            )
            response_text = self._response_text(response)
            finish_reason = self._extract_finish_reason(response) or "unknown"
            result = self._parse_json_response_text(response_text)
            self._log_slow_call(
                model_name=resolved_model_name,
                prompt_name="vision_deep_dive",
                started_at=started_at,
            )
            logger.info(
                f"[GeminiClient] Vision 분석 완료 → "
                f"콘텐츠: {result.get('detected_content_type', '미상')}, "
                f"게임: {result.get('game_title_guess', '없음')} "
                f"finish_reason={finish_reason}"
            )
            return result
        except json.JSONDecodeError as je:
            response = locals().get("response")
            logger.error(
                f"[GeminiClient] Vision 응답 JSON 파싱 실패: {je} "
                f"response_length={len(self._response_text(response))} "
                f"finish_reason={self._extract_finish_reason(response) or 'unknown'}"
            )
            raise je
        except Exception as e:
            logger.error(f"[GeminiClient] Vision API 오류: {e}")
            raise e

    async def generate_thumbnail_analysis_async(
        self,
        *,
        image_bytes: bytes,
        source_url: str = "",
        platform_type: str = "",
        dominant_colors: list[str] | None = None,
        route: Literal["fast", "quality", "review"] | None = "fast",
        model_name: str | None = None,
    ) -> dict:
        """
        벤치마크 썸네일 이미지 1장을 직접 보고 프론트 분석 카드용 결과를 생성합니다.
        영상 OCR 추정치가 아니라 썸네일 JPEG 자체를 멀티모달 입력으로 사용합니다.
        """
        resolved_model_name = self._resolve_model_name(route=route, model_name=model_name)
        colors = list(dominant_colors or [])
        logger.info(f"[GeminiClient] {resolved_model_name} Thumbnail Vision 분석 시작")

        schema = {
            "type": "object",
            "properties": {
                "mainText": {
                    "type": "string",
                    "description": "썸네일 이미지 안에서 가장 강한 메인 문구. 없으면 빈 문자열.",
                },
                "textRatio": {
                    "type": "number",
                    "description": "썸네일 면적에서 텍스트가 차지하는 추정 비율. 0.0~1.0.",
                },
                "layoutComposition": {
                    "type": "string",
                    "description": "인물/상품/텍스트/배경의 배치 구조를 한 문장으로 설명.",
                },
                "ctrGrade": {
                    "type": "string",
                    "description": "클릭 유도력 추정 등급. A, B, C 중 하나.",
                },
                "facePresence": {
                    "type": "string",
                    "description": "얼굴 노출 상태. 있음, 부분, 없음, 불명 중 하나.",
                },
                "numberEmphasis": {
                    "type": "boolean",
                    "description": "숫자/가격/기간/순위가 시선 유도 요소로 강조되는지.",
                },
                "emotionTrigger": {
                    "type": "string",
                    "description": "호기심, 놀람, 불안, 성취감, 신뢰 등 썸네일이 유도하는 핵심 감정.",
                },
                "coreAnalysis": {
                    "type": "string",
                    "description": "썸네일이 왜 시선을 끄는지, 또는 약한지에 대한 핵심 분석.",
                },
                "evidence": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "이미지에서 직접 관찰한 근거 2~5개.",
                },
                "visualElements": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "눈에 띄는 시각 요소 목록.",
                },
            },
            "required": [
                "mainText",
                "textRatio",
                "layoutComposition",
                "ctrGrade",
                "facePresence",
                "numberEmphasis",
                "emotionTrigger",
                "coreAnalysis",
                "evidence",
                "visualElements",
            ],
        }

        context = (
            f"[source_url]\n{source_url or 'unknown'}\n\n"
            f"[platform]\n{platform_type or 'unknown'}\n\n"
            f"[precomputed_dominant_colors]\n{', '.join(colors) or 'none'}\n\n"
            "이 이미지는 숏폼/쇼츠/릴스 벤치마크의 썸네일 또는 첫 프레임 fallback입니다. "
            "반드시 이미지 자체에서 보이는 정보만 근거로 썸네일 분석 카드를 채워줘. "
            "실제 CTR 수치가 아니라 클릭 유도력 추정 등급만 산정하고, 모르는 값은 과장하지 마."
        )

        contents = [
            context,
            types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg"),
        ]
        config = types.GenerateContentConfig(
            system_instruction=(
                "너는 숏폼 썸네일/첫 화면을 분석하는 크리에이티브 디렉터야. "
                "반드시 지정된 JSON 형식으로만 응답해."
            ),
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=schema,
        )

        try:
            started_at = time.perf_counter()
            response = await self._generate_content_async(
                contents=contents,
                config=config,
                model_name=resolved_model_name,
                prompt_name="thumbnail_image_analysis",
            )
            response_text = self._response_text(response)
            finish_reason = self._extract_finish_reason(response) or "unknown"
            result = self._parse_json_response_text(response_text)
            self._log_slow_call(
                model_name=resolved_model_name,
                prompt_name="thumbnail_image_analysis",
                started_at=started_at,
            )
            logger.info(
                f"[GeminiClient] Thumbnail Vision 분석 완료 "
                f"response_length={len(response_text)} finish_reason={finish_reason} "
                f"root_keys={','.join(list(result.keys())[:8]) or 'none'}"
            )
            return result
        except json.JSONDecodeError as je:
            response = locals().get("response")
            logger.error(
                f"[GeminiClient] Thumbnail Vision 응답 JSON 파싱 실패: {je} "
                f"response_length={len(self._response_text(response))} "
                f"finish_reason={self._extract_finish_reason(response) or 'unknown'}"
            )
            raise je
        except Exception as e:
            logger.error(f"[GeminiClient] Thumbnail Vision API 오류: {e}")
            raise e

    async def generate_scene_visual_summary_async(
        self,
        *,
        scene_number: int,
        frame_bytes_list: list[bytes],
        scene_prompt: str,
        dominant_visual_label: str = "",
        time_range: dict[str, Any] | None = None,
        route: Literal["fast", "quality", "review"] | None = "fast",
        model_name: str | None = None,
    ) -> dict:
        resolved_model_name = self._resolve_model_name(route=route, model_name=model_name)
        logger.info(
            f"[GeminiClient] {resolved_model_name} Scene Vision 분석 시작 "
            f"scene={scene_number} frames={len(frame_bytes_list)} "
            f"prompt_length={len(scene_prompt)} dominant_visual_label={dominant_visual_label or 'none'}"
        )

        schema = {
            "type": "object",
            "properties": {
                "summary": {
                    "type": "string",
                    "description": "장면의 핵심 시각 요소와 맥락을 1~2문장으로 요약.",
                },
                "hookContribution": {
                    "type": "string",
                    "description": "이 장면이 훅, 문제 제기, 데모, 증거, CTA 중 어떤 역할을 하는지 짧게 설명.",
                },
                "dominantVisualLabel": {
                    "type": "string",
                    "description": "장면을 가장 잘 설명하는 시각 라벨. 불확실하면 입력 힌트를 유지.",
                },
                "evidence": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "이미지에서 직접 관찰한 핵심 근거 2~4개.",
                },
            },
            "required": ["summary", "hookContribution", "dominantVisualLabel", "evidence"],
        }

        time_range = dict(time_range or {})
        context = (
            f"[scene_number]\n{scene_number}\n\n"
            f"[time_range]\n{time_range.get('startSec', 0.0)} - {time_range.get('endSec', 0.0)} sec\n\n"
            f"[clip_dominant_label_hint]\n{dominant_visual_label or '미분류'}\n\n"
            f"[scene_prompt]\n{scene_prompt}\n\n"
            "이 장면은 벤치마크 분석용 scene summary를 만들기 위한 입력이다. "
            "이미지에서 직접 확인 가능한 정보만 사용하고, 과장 없이 숏폼 기획자 관점에서 짧고 명확하게 요약해."
        )

        image_parts = [
            types.Part.from_bytes(data=frame_bytes, mime_type="image/jpeg")
            for frame_bytes in frame_bytes_list
        ]
        contents = [context, *image_parts]
        config = types.GenerateContentConfig(
            system_instruction=(
                "너는 숏폼 벤치마크 분석가다. "
                "제공된 장면 프레임만 보고 scene summary를 만들며 반드시 지정된 JSON 형식으로만 응답해."
            ),
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=schema,
        )

        try:
            started_at = time.perf_counter()
            response = await self._generate_content_async(
                contents=contents,
                config=config,
                model_name=resolved_model_name,
                prompt_name="scene_visual_summary",
            )
            response_text = self._response_text(response)
            finish_reason = self._extract_finish_reason(response) or "unknown"
            result = self._parse_json_response_text(response_text)
            self._log_slow_call(
                model_name=resolved_model_name,
                prompt_name="scene_visual_summary",
                started_at=started_at,
            )
            logger.info(
                f"[GeminiClient] Scene Vision 분석 완료 "
                f"scene={scene_number} response_length={len(response_text)} "
                f"finish_reason={finish_reason} root_keys={','.join(list(result.keys())[:8]) or 'none'}"
            )
            return result
        except json.JSONDecodeError as je:
            response = locals().get("response")
            logger.error(
                f"[GeminiClient] Scene Vision 응답 JSON 파싱 실패: {je} "
                f"scene={scene_number} response_length={len(self._response_text(response))} "
                f"finish_reason={self._extract_finish_reason(response) or 'unknown'}"
            )
            raise je
        except Exception as e:
            logger.error(f"[GeminiClient] Scene Vision API 오류: {e}")
            raise e

    async def generate_grounded_content_async(
        self,
        prompt: str,
        *,
        route: Literal["fast", "quality", "review"] | None = "quality",
        model_name: str | None = None,
    ) -> str:
        """
        Google Search Grounding이 활성화된 텍스트 생성 메서드.
        실시간 Google 검색 결과를 참조하여 트렌드 정보를 포함한 응답을 생성합니다.

        :param prompt: 검색 기반으로 답변을 구성할 프롬프트
        :return: Grounding 검색 결과가 반영된 마크다운 텍스트
        """
        resolved_model_name = self._resolve_model_name(route=route, model_name=model_name)
        logger.info(f"[GeminiClient] {resolved_model_name} Google Grounding 검색 시작...")

        config = types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.1,  # Grounding 시 낮은 온도 → 사실 기반 응답 강화
        )

        try:
            started_at = time.perf_counter()
            response = await self._generate_content_async(
                contents=prompt,
                config=config,
                model_name=resolved_model_name,
                prompt_name="grounded_content",
            )
            result_text = response.text
            self._log_slow_call(
                model_name=resolved_model_name,
                prompt_name="grounded_content",
                started_at=started_at,
            )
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
