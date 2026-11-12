"""Provider transport classification, separate from user-requested re-execution.

Call only at provider boundaries: local disk/admission failures must stay INTERNAL.
Messages are deliberately ignored because they may contain sensitive source data.
"""
from __future__ import annotations

import httpx
import requests
from openai import APIConnectionError


def provider_failure_code(exc: BaseException) -> str:
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    try:
        status = int(status or 0)
    except (TypeError, ValueError):
        status = 0
    if status == 429:
        return "PROVIDER_RATE_LIMITED"
    if status == 408 or 500 <= status <= 599:
        return "PROVIDER_TEMPORARY_ERROR"
    if isinstance(exc, (TimeoutError, httpx.TransportError, requests.Timeout, requests.ConnectionError, APIConnectionError)):
        return "PROVIDER_TEMPORARY_ERROR"
    return "INTERNAL"
