from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class FactRecord:
    source: str
    key: str
    value: str


_SUSPICIOUS_MARKERS = (
    "```",
    "<system>",
    "</system>",
    "BEGIN PROMPT",
    "END PROMPT",
)


def sanitize_text(value: str, *, max_length: int = 1200) -> str:
    normalized = " ".join(str(value).replace("\x00", " ").split())
    for marker in _SUSPICIOUS_MARKERS:
        normalized = normalized.replace(marker, " ")
    normalized = " ".join(normalized.split())
    if len(normalized) > max_length:
        return normalized[: max_length - 3] + "..."
    return normalized


def sanitize_for_llm(value: Any, *, max_length: int = 1200) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        return sanitize_text(value, max_length=max_length)
    if isinstance(value, dict):
        return {
            sanitize_text(str(key), max_length=80): sanitize_for_llm(item, max_length=max_length)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        return [sanitize_for_llm(item, max_length=max_length) for item in value]
    return value


def build_fact_record_context(source: str, payload: Any) -> dict[str, Any]:
    sanitized = sanitize_for_llm(payload)
    if isinstance(sanitized, dict):
        facts = [
            asdict(FactRecord(source=source, key=str(key), value=sanitize_text(str(value))))
            for key, value in sanitized.items()
            if value not in (None, "", [], {})
        ]
        return {"source": source, "facts": facts}
    return {
        "source": source,
        "facts": [asdict(FactRecord(source=source, key="value", value=sanitize_text(str(sanitized))))],
    }


__all__ = ["FactRecord", "sanitize_text", "sanitize_for_llm", "build_fact_record_context"]
