from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import date, datetime, time
from enum import Enum
from typing import Any

try:
    import numpy as np
except ModuleNotFoundError:  # pragma: no cover - numpy may be unavailable in some local environments
    np = None


def make_json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    if isinstance(value, Enum):
        return make_json_safe(value.value)

    if isinstance(value, (datetime, date, time)):
        return value.isoformat()

    if np is not None:
        if isinstance(value, np.generic):
            return make_json_safe(value.item())
        if isinstance(value, np.ndarray):
            return [make_json_safe(item) for item in value.tolist()]

    if hasattr(value, "model_dump") and callable(value.model_dump):
        return make_json_safe(value.model_dump())

    if is_dataclass(value) and not isinstance(value, type):
        return make_json_safe(asdict(value))

    if isinstance(value, dict):
        return {
            str(make_json_safe(key)): make_json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple, set)):
        return [make_json_safe(item) for item in value]

    if hasattr(value, "__dict__"):
        return make_json_safe(vars(value))

    return str(value)


__all__ = ["make_json_safe"]
