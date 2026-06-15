from __future__ import annotations

import re
from typing import Any

_SENTENCE_ENDINGS = (".", "?", "!", "。", "！", "？", "…", "다.", "요.", "니다.", "습니다.")
_SPOKEN_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？…])\s+|\n+")


def build_sentence_units(
    *,
    speech_units: list[dict[str, Any]],
    display_units: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    return {
        "spoken": _spoken_sentence_units(speech_units),
        "display": _display_sentence_units(display_units),
    }


def _spoken_sentence_units(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sentences: list[dict[str, Any]] = []
    for unit in units:
        text = _text(unit.get("text"))
        unit_id = _text(unit.get("unit_id"))
        if not text or not unit_id:
            continue
        parts = _split_spoken_sentences(text)
        ranges = _split_time_ranges(
            start=_number(unit.get("start_time_sec")),
            end=_number(unit.get("end_time_sec")),
            parts=parts,
        )
        for part, time_range in zip(parts, ranges, strict=False):
            sentences.append(
                {
                    "sentence_id": f"ss_{len(sentences) + 1:03d}",
                    "unit_ids": [unit_id],
                    "text": part,
                    "start_time_sec": time_range[0],
                    "end_time_sec": time_range[1],
                }
            )
    return sentences


def _split_spoken_sentences(text: str) -> list[str]:
    parts = [
        part.strip()
        for part in _SPOKEN_SENTENCE_SPLIT_RE.split(text.strip())
        if part.strip()
    ]
    return parts or [text.strip()]


def _split_time_ranges(
    *,
    start: float | None,
    end: float | None,
    parts: list[str],
) -> list[tuple[float | None, float | None]]:
    if not parts:
        return []
    if start is None or end is None or end <= start or len(parts) == 1:
        return [(start, end) for _ in parts]

    total_weight = sum(max(len(part), 1) for part in parts)
    duration = end - start
    cursor = start
    ranges: list[tuple[float | None, float | None]] = []
    for index, part in enumerate(parts):
        if index == len(parts) - 1:
            part_end = end
        else:
            part_end = cursor + duration * (max(len(part), 1) / total_weight)
        ranges.append((round(cursor, 3), round(part_end, 3)))
        cursor = part_end
    return ranges


def _display_sentence_units(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sentences: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    for unit in units:
        text = _text(unit.get("text"))
        unit_id = _text(unit.get("unit_id"))
        if not text or not unit_id:
            continue
        current.append(unit)
        if _ends_sentence(text):
            sentences.append(_display_sentence(len(sentences) + 1, current))
            current = []
    if current:
        sentences.append(_display_sentence(len(sentences) + 1, current))
    return sentences


def _display_sentence(index: int, units: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "sentence_id": f"ds_{index:03d}",
        "unit_ids": [_text(unit.get("unit_id")) for unit in units if _text(unit.get("unit_id"))],
        "text": " ".join(_text(unit.get("text")) for unit in units if _text(unit.get("text"))),
        "start_time_sec": _number(units[0].get("start_time_sec")),
        "end_time_sec": _number(units[-1].get("end_time_sec")),
    }


def _ends_sentence(text: str) -> bool:
    stripped = text.strip()
    return any(stripped.endswith(ending) for ending in _SENTENCE_ENDINGS)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
