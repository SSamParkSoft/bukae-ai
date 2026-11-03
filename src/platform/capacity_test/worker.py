"""Test-only provider seams. Run explicitly with python -m src.platform.capacity_test.worker.

Provider waits are synthetic/unmeasured. Internal Temporal execution is unchanged.
Only the test-prefixed social sources and closed analysis/ideation fixtures are supported.
"""
from __future__ import annotations

import json
import asyncio
import re
import math
import os
import socket
import subprocess
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import patch

import httpx
import requests
from google.genai import models, types
from openai.resources.responses import AsyncResponses
from openai.types.responses import Response

SOURCE_URL = "https://www.tiktok.com/@capacity_fixture/video/7410000000000000000"
VIDEO_URI = "https://api.apify.com/v2/key-value-stores/CAPACITYFIXTURE/records/video.mp4"
DURATION_SEC = 84.5
FIXTURE_DIR = Path(__file__).parent


class UnsupportedCapacityCall(RuntimeError):
    """An unmatched call must never escape to a real provider."""


def _deny(*args, **kwargs):
    raise UnsupportedCapacityCall("capacity fixture rejected unsupported outbound call")


async def _deny_async(*args, **kwargs):
    _deny()


def _delay(name: str) -> float:
    seconds = float(os.environ.get(name, "0"))
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError(f"{name} must be finite and nonnegative")
    return seconds


def _emit(event: str, **values) -> None:
    # No request headers, API keys or raw source URLs in fixture telemetry.
    print(json.dumps({"event": event, "capacity_test_mode": True, **values}), flush=True)


def _wait(provider: str, seconds: float, started: float) -> None:
    if seconds:
        time.sleep(seconds)
    _emit("capacity_mock_call", provider=provider, synthetic_delay_seconds=seconds,
          delay_basis="unmeasured_synthetic", elapsed_seconds=round(time.monotonic() - started, 6))


@contextmanager
def fixture_seams():
    """Install process-local seams only for the explicit fixture worker lifetime."""
    from src.utils.settings import settings
    from src.platform.benchmark.prompts.reference_analysis_prompt import REFERENCE_ANALYSIS_RESPONSE_SCHEMA

    apify_delay = _delay("CAPACITY_TEST_APIFY_DELAY_SECONDS")
    gemini_delay = _delay("CAPACITY_TEST_GEMINI_DELAY_SECONDS")
    openai_delay = _delay("CAPACITY_TEST_OPENAI_DELAY_SECONDS")
    ideation_text = (FIXTURE_DIR / "ideation-provider.json").read_text(encoding="utf-8")
    raw_text = (FIXTURE_DIR / "individual-v3-provider.json").read_text(encoding="utf-8")
    actor_url = "https://api.apify.com/v2/acts/%s/run-sync-get-dataset-items" % settings.apify_tiktok_actor_id.replace("/", "~")

    def request(session, method, url, **kwargs):
        started = time.monotonic()
        if (str(method).upper() == "GET" and url == VIDEO_URI
                and kwargs.get("headers") == {"Range": "bytes=0-255", "Accept-Encoding": "identity"}
                and kwargs.get("stream") is True and kwargs.get("allow_redirects") is False
                and not kwargs.get("params") and not kwargs.get("data") and not kwargs.get("json")):
            # Exercise the real size router without opening a full-download seam.
            response = requests.Response()
            response.status_code = 206
            response.headers.update({"Content-Range": "bytes 0-255/1000000", "Content-Length": "256"})
            response._content = b""
            response._content_consumed = True
            return response
        elif str(method).upper() == "POST" and url == actor_url:
            body = kwargs.get("json")
            urls = body.get("postURLs") if isinstance(body, dict) else None
            if (not isinstance(urls, list) or len(urls) != 1 or not isinstance(urls[0], str)
                    or re.fullmatch(r"https://www\.tiktok\.com/@capacity_fixture/video/741[0-9]{16}", urls[0]) is None):
                _deny()
            expected = {"postURLs": urls, "resultsPerPage": 1,
                        "scrapeRelatedVideos": False, "shouldDownloadVideos": True,
                        "shouldDownloadCovers": False, "shouldDownloadSlideshowImages": False,
                        "shouldDownloadAvatars": False, "shouldDownloadMusicCovers": False,
                        "downloadSubtitlesOptions": "NEVER_DOWNLOAD_SUBTITLES", "commentsPerPost": 0,
                        "topLevelCommentsPerPost": 0, "maxRepliesPerComment": 0}
            if body != expected:
                _deny()
            payload = [{"videoMeta": {"downloadAddr": VIDEO_URI, "duration": DURATION_SEC}}]
            _wait("apify_actor", apify_delay, started)
        elif (str(method).upper() == "DELETE" and url == VIDEO_URI
              and kwargs.get("headers") == {"Authorization": "Bearer capacity-fixture"}
              and not kwargs.get("params") and not kwargs.get("data") and not kwargs.get("json")):
            payload = {}
            _wait("apify_cleanup", 0, started)
        else:
            _deny()
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(payload).encode("utf-8")
        response.headers["Content-Type"] = "application/json"
        return response

    def generate(self, *, model, contents, config):
        started = time.monotonic()
        parts = getattr(contents, "parts", None) or []
        uris = [part.file_data.file_uri for part in parts if getattr(part, "file_data", None)]
        if uris != [VIDEO_URI]:
            raise UnsupportedCapacityCall("capacity fixture rejected unmatched Gemini video")
        if config.response_json_schema != REFERENCE_ANALYSIS_RESPONSE_SCHEMA:
            raise UnsupportedCapacityCall("capacity fixture rejected unmatched Gemini schema")
        if config.response_mime_type != "application/json":
            _deny()
        _wait("gemini_generate_content", gemini_delay, started)
        # SDK response text only: real parser, timestamp normalization and validators still run.
        return types.GenerateContentResponse(candidates=[types.Candidate(
            content=types.Content(parts=[types.Part(text=raw_text)]), finish_reason="STOP")])

    async def openai_create(self, **kwargs):
        from src.platform.reference_ideation.runtime import (
            build_reference_ideation_prompt, reference_ideation_response_schema,
        )
        summary = json.loads((FIXTURE_DIR / "individual-v3-golden.json").read_text(encoding="utf-8"))["videoSummary"]
        source_ids = ["11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"]
        # IDs are deliberately absent from production provider prompts. Runtime binds real IDs.
        expected_prompt = build_reference_ideation_prompt({
            "schemaVersion": "reference-ideation-input.v1", "contractVersion": "reference-ideation.v1",
            "referenceIdeationId": "33333333-3333-4333-8333-333333333333", "sourceIds": source_ids,
            "sources": [{"sourceId": sid, "referenceAnalysisId": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                         "videoSummary": summary} for sid in source_ids],
            "workflowId": "capacity-fixture", "runId": "capacity-fixture",
        })
        expected_format = {"type": "json_schema", "name": "reference_ideation",
                           "schema": reference_ideation_response_schema(), "strict": True}
        if (kwargs.get("input") != expected_prompt or kwargs.get("text") != {"format": expected_format}
                or kwargs.get("tools") != [] or kwargs.get("store") is not False
                or kwargs.get("model") != settings.reference_ideation_model):
            _deny()
        started = time.monotonic()
        if openai_delay:
            await asyncio.sleep(openai_delay)
        _emit("capacity_mock_call", provider="openai_responses_create", synthetic_delay_seconds=openai_delay,
              delay_basis="unmeasured_synthetic", elapsed_seconds=round(time.monotonic() - started, 6))
        return Response.model_validate({
            "id": "resp_capacity_fixture", "created_at": 0.0, "model": kwargs["model"], "object": "response",
            "status": "completed", "parallel_tool_calls": False, "tool_choice": "none", "tools": [],
            "output": [{"id": "msg_capacity_fixture", "type": "message", "role": "assistant",
                        "status": "completed", "content": [{"type": "output_text", "text": ideation_text,
                                                              "annotations": []}]}],
        })

    with ExitStack() as stack:
        # Dummy credentials prevent real credentials from entering the client in test mode.
        for field, value in {"apify_token": "capacity-fixture", "apify_tiktok_token": "capacity-fixture",
                             "gemini_api_key": "capacity-fixture",
                             "openai_api_key": "capacity-fixture",
                             "vertex_ai_enabled": False, "social_external_uri_tiktok_enabled": True}.items():
            stack.enter_context(patch.object(settings, field, value))
        stack.enter_context(patch.object(requests.sessions.Session, "request", request))
        stack.enter_context(patch.object(httpx.Client, "send", _deny))
        stack.enter_context(patch.object(httpx.AsyncClient, "send", _deny_async))
        stack.enter_context(patch.object(models.Models, "generate_content", generate))
        stack.enter_context(patch.object(models.AsyncModels, "generate_content", _deny_async))
        stack.enter_context(patch.object(AsyncResponses, "create", openai_create))
        # Rust Temporal transport bypasses Python sockets. All Python fallback transports fail closed.
        stack.enter_context(patch.object(socket.socket, "connect", _deny))
        stack.enter_context(patch.object(socket.socket, "connect_ex", _deny))
        stack.enter_context(patch.object(subprocess, "Popen", _deny))
        _emit("capacity_test_worker_start", fixture="individual-v3-and-ideation-v1", source_platform="TIKTOK",
              duration_seconds=DURATION_SEC, apify_delay_seconds=apify_delay,
              gemini_delay_seconds=gemini_delay, openai_delay_seconds=openai_delay, delay_basis="unmeasured_synthetic",
              python_egress="deny_except_closed_provider_fixtures", temporal_transport="unchanged_rust_sdk")
        yield


def main() -> None:
    with fixture_seams():
        from src.platform.temporal_worker import main as normal_worker_main
        normal_worker_main()


if __name__ == "__main__":
    main()
