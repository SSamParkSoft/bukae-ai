"""Small Responses API adapter for reference ideation.

This is intentionally separate from the legacy Gemini client.  It disables the
SDK retry budget and exposes provider response states so the activity can apply
its own empty/repair policy without hidden retries.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

try:  # Keep fixture/unit-test imports useful before the image installs extras.
    from openai import AsyncOpenAI
except ImportError:  # pragma: no cover - exercised only in an unprovisioned runtime.
    AsyncOpenAI = None  # type: ignore[assignment,misc]

from src.utils.settings import settings


class OpenAIEmptyResponseError(RuntimeError):
    """The provider completed without a usable output message."""


class OpenAIRefusalError(RuntimeError):
    """The provider explicitly refused the requested output."""


class OpenAIIncompleteResponseError(RuntimeError):
    """The provider stopped before completing the response."""


class OpenAIMalformedResponseError(ValueError):
    """The provider returned text that is not valid JSON."""


class OpenAIReferenceIdeationClient:
    def _client(self):
        if AsyncOpenAI is None:
            raise RuntimeError("openai dependency is not installed")
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")
        # Explicitly disable SDK retries; retry accounting belongs to the activity.
        return AsyncOpenAI(api_key=settings.openai_api_key, max_retries=0)

    @staticmethod
    def _response_status(response: Any) -> str:
        if isinstance(response, dict):
            return str(response.get("status") or "").strip().lower()
        return str(getattr(response, "status", "") or "").strip().lower()

    @staticmethod
    def _has_refusal(response: Any) -> bool:
        output = response.get("output") if isinstance(response, dict) else getattr(response, "output", None)
        for item in output or []:
            contents = item.get("content") if isinstance(item, dict) else getattr(item, "content", None)
            for content in contents or []:
                content_type = content.get("type") if isinstance(content, dict) else getattr(content, "type", None)
                if str(content_type or "").lower() in {"refusal", "output_refusal"}:
                    return True
                refusal = content.get("refusal") if isinstance(content, dict) else getattr(content, "refusal", None)
                if refusal:
                    return True
        return False

    @staticmethod
    def _output_text(response: Any) -> str:
        if isinstance(response, dict):
            return str(response.get("output_text") or "").strip()
        return str(getattr(response, "output_text", "") or "").strip()

    async def generate_json_structured_async(
        self,
        *,
        system_instruction: str,
        prompt: str,
        schema: dict[str, Any],
        model_name: str | None = None,
        reasoning_effort: str | None = None,
        max_output_tokens: int | None = None,
        timeout_seconds: float | None = None,
        **_: Any,
    ) -> dict[str, Any]:
        client = self._client()
        try:
            response = await asyncio.wait_for(
                client.responses.create(
                    model=model_name or settings.reference_ideation_model,
                    input=prompt,
                    instructions=system_instruction,
                    reasoning={"effort": reasoning_effort or settings.reference_ideation_reasoning_effort},
                    text={
                        "format": {
                            "type": "json_schema",
                            "name": "reference_ideation",
                            "schema": schema,
                            "strict": True,
                        },
                    },
                    max_output_tokens=max_output_tokens or 16000,
                    tools=[],
                    store=False,
                ),
                timeout=float(timeout_seconds or 600.0),
            )
        finally:
            close = getattr(client, "close", None)
            if callable(close):
                await close()
        if self._has_refusal(response):
            raise OpenAIRefusalError("OpenAI refused the reference ideation response")
        status = self._response_status(response)
        if status and status != "completed":
            raise OpenAIIncompleteResponseError(f"OpenAI reference ideation response status: {status}")
        text = self._output_text(response)
        if not text:
            raise OpenAIEmptyResponseError("OpenAI returned an empty reference ideation response")
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise OpenAIMalformedResponseError("OpenAI returned malformed reference ideation JSON") from exc
        if not isinstance(parsed, dict):
            raise OpenAIMalformedResponseError("OpenAI reference ideation JSON must be an object")
        return parsed


openai_ideation_client = OpenAIReferenceIdeationClient()

__all__ = [
    "OpenAIEmptyResponseError", "OpenAIRefusalError", "OpenAIIncompleteResponseError",
    "OpenAIMalformedResponseError", "OpenAIReferenceIdeationClient", "openai_ideation_client",
]
