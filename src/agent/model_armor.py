from __future__ import annotations

from typing import Any

from src.agent.sanitized_context import sanitize_text
from src.utils.settings import settings


def protect_prompt(*, system_instruction: str, prompt: str, metadata: dict[str, Any] | None = None) -> tuple[str, str]:
    if not settings.model_armor_enabled:
        return system_instruction, prompt

    armored_system = sanitize_text(system_instruction, max_length=16000)
    armored_prompt = sanitize_text(prompt, max_length=120000)
    return armored_system, armored_prompt


__all__ = ["protect_prompt"]
