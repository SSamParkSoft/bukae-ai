#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.pipeline.benchmark_source_paths import build_local_source_video_path
from src.pipeline.downloader import download_video
from src.utils.settings import settings


DEFAULT_PROMPT = """
이 영상을 BUKAE 상품홍보 레퍼런스 분석 기준으로 분석해 주세요.

반드시 실제 영상에서 관찰한 내용만 쓰고, 확인하지 못한 내용은 빈 배열 또는 "none_detected"로 표시하세요.
추측성 fallback 문장을 만들지 마세요.

분석 기준:
1. hook: 초반 3초의 시선 고정 방식
2. story_segments: 영상 전체 전개를 3~6개 의미 단위로 압축
3. cta_analysis: 명시적 CTA, 암시적 마무리, CTA 없음 중 하나
4. viral_mechanisms: 왜 이 영상이 끝까지 보이게 설계됐는지
5. production_notes: 자막, 컷 리듬, 카메라/피사체, 소리/내레이션 특징
6. planning_transfer: 같은 구조를 다른 상품홍보에 옮길 때 써야 할 질문 축

JSON으로만 답하세요.
"""


SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "video_type": {"type": "string"},
        "hook": {
            "type": "object",
            "properties": {
                "start_sec": {"type": "number"},
                "end_sec": {"type": "number"},
                "observed_text": {"type": "array", "items": {"type": "string"}},
                "visual": {"type": "string"},
                "why_it_holds_attention": {"type": "string"},
            },
            "required": ["start_sec", "end_sec", "observed_text", "visual", "why_it_holds_attention"],
        },
        "story_segments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "role": {"type": "string"},
                    "start_sec": {"type": "number"},
                    "end_sec": {"type": "number"},
                    "what_happens": {"type": "string"},
                    "observed_evidence": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["role", "start_sec", "end_sec", "what_happens", "observed_evidence"],
            },
        },
        "cta_analysis": {
            "type": "object",
            "properties": {
                "type": {"type": "string"},
                "explicit": {"type": "boolean"},
                "observed_text": {"type": "array", "items": {"type": "string"}},
                "summary": {"type": "string"},
            },
            "required": ["type", "explicit", "observed_text", "summary"],
        },
        "viral_mechanisms": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "mechanism": {"type": "string"},
                    "evidence": {"type": "string"},
                    "transfer_rule": {"type": "string"},
                },
                "required": ["mechanism", "evidence", "transfer_rule"],
            },
        },
        "production_notes": {
            "type": "object",
            "properties": {
                "subtitle_style": {"type": "string"},
                "cut_rhythm": {"type": "string"},
                "camera_and_subject": {"type": "string"},
                "audio_or_voiceover": {"type": "string"},
            },
            "required": ["subtitle_style", "cut_rhythm", "camera_and_subject", "audio_or_voiceover"],
        },
        "planning_transfer": {
            "type": "array",
            "items": {"type": "string"},
        },
        "confidence_notes": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": [
        "summary",
        "video_type",
        "hook",
        "story_segments",
        "cta_analysis",
        "viral_mechanisms",
        "production_notes",
        "planning_transfer",
        "confidence_notes",
    ],
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a direct Gemini video-understanding benchmark probe.")
    parser.add_argument("--url", default="", help="Source URL. YouTube URLs can be sent directly or downloaded for upload mode.")
    parser.add_argument("--video-path", default="", help="Local video path for upload mode.")
    parser.add_argument("--mode", choices=["youtube-url", "upload"], default="youtube-url")
    parser.add_argument("--model", default="gemini-3.1-flash-lite-preview")
    parser.add_argument("--fps", type=float, default=1.0)
    parser.add_argument("--output", default="", help="Output JSON path. Defaults to temp/gemini_direct_video_probe_<timestamp>.json")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    args = parser.parse_args()

    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is required")
    if args.mode == "youtube-url" and not args.url:
        raise RuntimeError("--url is required for youtube-url mode")
    if args.mode == "upload" and not args.video_path and not args.url:
        raise RuntimeError("--video-path or --url is required for upload mode")

    started_at = time.perf_counter()
    client = genai.Client(api_key=settings.gemini_api_key)

    local_video_path = args.video_path
    with tempfile.TemporaryDirectory(prefix="gemini-direct-video-") as temp_dir:
        if args.mode == "upload" and not local_video_path:
            local_video_path = build_local_source_video_path(f"gemini-direct-{int(time.time())}")
            Path(local_video_path).parent.mkdir(parents=True, exist_ok=True)
            local_video_path = download_video(args.url, local_video_path)

        contents = _build_contents(
            client=client,
            mode=args.mode,
            url=args.url,
            video_path=local_video_path,
            prompt=args.prompt,
            fps=args.fps,
        )
        config = types.GenerateContentConfig(
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=SCHEMA,
        )
        response = client.models.generate_content(
            model=args.model,
            contents=contents,
            config=config,
        )

    elapsed_ms = round((time.perf_counter() - started_at) * 1000, 2)
    result = _parse_response_text(response.text)
    payload = {
        "meta": {
            "mode": args.mode,
            "model": args.model,
            "url": args.url,
            "video_path": local_video_path,
            "fps": args.fps,
            "elapsed_ms": elapsed_ms,
            "usage": _usage_payload(response),
        },
        "analysis": result,
    }

    output_path = Path(args.output) if args.output else ROOT / "temp" / f"gemini_direct_video_probe_{int(time.time())}.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({"output": str(output_path), "elapsed_ms": elapsed_ms}, ensure_ascii=False))
    return 0


def _build_contents(
    *,
    client,
    mode: str,
    url: str,
    video_path: str,
    prompt: str,
    fps: float,
):
    video_metadata = types.VideoMetadata(fps=fps)
    if mode == "youtube-url":
        return types.Content(
            parts=[
                types.Part(
                    file_data=types.FileData(file_uri=url, mime_type="video/*"),
                    video_metadata=video_metadata,
                ),
                types.Part(text=prompt),
            ]
        )

    path = Path(video_path)
    if not path.exists() or path.stat().st_size <= 0:
        raise RuntimeError(f"video file does not exist or is empty: {video_path}")

    uploaded = client.files.upload(file=str(path))
    uploaded = _wait_for_file_active(client, uploaded)
    mime_type = getattr(uploaded, "mime_type", "") or mimetypes.guess_type(str(path))[0] or "video/mp4"
    return types.Content(
        parts=[
            types.Part(
                file_data=types.FileData(file_uri=uploaded.uri, mime_type=mime_type),
                video_metadata=video_metadata,
            ),
            types.Part(text=prompt),
        ]
    )


def _wait_for_file_active(client, uploaded):
    name = getattr(uploaded, "name", "")
    if not name:
        return uploaded
    deadline = time.time() + 180
    current = uploaded
    while time.time() < deadline:
        state = getattr(getattr(current, "state", None), "name", str(getattr(current, "state", ""))).upper()
        if state in {"ACTIVE", "STATE_UNSPECIFIED", ""}:
            return current
        if state == "FAILED":
            raise RuntimeError(f"Gemini file processing failed: {name}")
        time.sleep(2)
        current = client.files.get(name=name)
    raise TimeoutError(f"Gemini file processing timed out: {name}")


def _parse_response_text(text: str) -> dict[str, Any]:
    normalized = str(text or "").strip()
    if not normalized:
        raise RuntimeError("Gemini returned an empty response")
    return json.loads(normalized)


def _usage_payload(response) -> dict[str, Any]:
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return {}
    return {
        "prompt_token_count": getattr(usage, "prompt_token_count", None),
        "candidates_token_count": getattr(usage, "candidates_token_count", None),
        "thoughts_token_count": getattr(usage, "thoughts_token_count", None),
        "total_token_count": getattr(usage, "total_token_count", None),
    }


if __name__ == "__main__":
    raise SystemExit(main())
