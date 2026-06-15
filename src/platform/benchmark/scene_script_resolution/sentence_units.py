from __future__ import annotations

from typing import Any

_SENTENCE_ENDINGS = (".", "?", "!", "。", "！", "？", "…", "다.", "요.", "니다.", "습니다.")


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
        sentences.append(
            {
                "sentence_id": f"ss_{len(sentences) + 1:03d}",
                "unit_ids": [unit_id],
                "text": text,
                "start_time_sec": _number(unit.get("start_time_sec")),
                "end_time_sec": _number(unit.get("end_time_sec")),
            }
        )
    return sentences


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
