#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import mimetypes
import subprocess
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
당신은 BUKAE의 숏폼 레퍼런스 분석 엔진입니다.
이 영상을 분석해서 프론트엔드 benchmark-analysis 화면에 바로 전달할 수 있는 JSON payload를 작성하세요.

중요 규칙:
- 모든 문장은 한국어로 작성합니다.
- 실제 영상에서 관찰한 내용만 씁니다.
- 관찰하지 못한 항목은 빈 문자열, 빈 배열, null 중 스키마에 맞는 값으로 둡니다.
- 규칙 기반 fallback 문장이나 그럴듯한 추측을 만들지 않습니다.
- CTA는 반드시 explicit / implicit_closing / none_detected 중 하나로 판정하고, 근거 문구가 보이면 observedText에 넣습니다.
- story scene은 3~6개 의미 단위로 압축합니다.
- scene_role은 hook, problem_setup, proof_or_demo, payoff, cta, resolution 중 하나를 사용합니다.
- thumbnail은 별도 이미지가 아니라 영상의 첫 인상/첫 프레임 기준으로 분석합니다.
- source.video.public_url은 알 수 없으면 빈 문자열로 둡니다.

프론트에서 필요한 핵심 정보:
1. normalized_analysis_tabs.thumbnail
   - mainText, ctrGrade, coreAnalysis, evidence, textRatio, layoutComposition, facePresence, emotionTrigger, visualElements
2. normalized_analysis_tabs.hook
   - coreCard, insightBox, coreAnalysis, evidence
3. normalized_analysis_tabs.structure
   - overview, storyStructure, scenes, targetAudience, targetAudienceKeywords, editingDirections, trendContext, ctaStrategy, ctaAnalysis
4. top-level summary fields
   - videoTypeGuess, hookSummary, editPace, subtitleStyleSummary, narrationStyleSummary, persuasionStructureSummary, targetAudienceGuess, adaptableElements, doNotCopyElements, benchmarkProfile

분석 품질 기준:
- "바이럴 요소가 있음" 같은 추상어만 쓰지 말고, 영상의 자막/화면/행동/구도 근거를 붙입니다.
- CTA가 직접 구매/댓글/팔로우를 요구하지 않아도, 마지막 말이 따라 하기/저장/공유를 유도하면 implicit_closing으로 분류합니다.
- 프론트가 그대로 렌더링해도 사용자에게 "왜 이 영상이 잘 되는지" 이해되어야 합니다.
JSON으로만 답하세요.
""".strip()


FRONTEND_PAYLOAD_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "analysisVersion": {"type": "string"},
        "videoTypeGuess": {"type": "string"},
        "hookSummary": {"type": "string"},
        "editPace": {"type": "string"},
        "subtitleStyleSummary": {"type": "string"},
        "narrationStyleSummary": {"type": "string"},
        "persuasionStructureSummary": {"type": "string"},
        "targetAudienceGuess": {"type": "string"},
        "adaptableElements": {"type": "array", "items": {"type": "string"}},
        "doNotCopyElements": {"type": "array", "items": {"type": "string"}},
        "benchmarkProfile": {
            "type": "object",
            "properties": {
                "profile_summary": {"type": "string"},
                "content_category": {"type": "string"},
                "edit_pace": {"type": "string"},
                "hook_summary": {"type": "string"},
                "persuasion_structure": {"type": "array", "items": {"type": "string"}},
                "target_audience_guess": {"type": "string"},
            },
            "required": [
                "profile_summary",
                "content_category",
                "edit_pace",
                "hook_summary",
                "persuasion_structure",
                "target_audience_guess",
            ],
        },
        "benchmarkDna": {
            "type": "object",
            "properties": {
                "hook_model": {"type": "string"},
                "cta_style": {"type": "string"},
                "story_arc": {"type": "array", "items": {"type": "string"}},
                "transfer_notes": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["hook_model", "cta_style", "story_arc", "transfer_notes"],
        },
        "riskReport": {
            "type": "object",
            "properties": {
                "do_not_copy": {"type": "array", "items": {"type": "string"}},
                "adaptation_risks": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["do_not_copy", "adaptation_risks"],
        },
        "normalized_analysis_tabs": {
            "type": "object",
            "properties": {
                "version": {"type": "string"},
                "source": {
                    "type": "object",
                    "properties": {
                        "video": {
                            "type": "object",
                            "properties": {
                                "status": {"type": "string"},
                                "public_url": {"type": "string"},
                            },
                            "required": ["status", "public_url"],
                        },
                        "metadata": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "uploader": {"type": "string"},
                                "source_url": {"type": "string"},
                                "duration_sec": {"type": "number"},
                                "platform_type": {"type": "string"},
                                "thumbnail_url": {"type": "string"},
                                "view_count": {"type": "number"},
                                "like_count": {"type": "number"},
                                "comment_count": {"type": "number"},
                            },
                            "required": [
                                "title",
                                "uploader",
                                "source_url",
                                "duration_sec",
                                "platform_type",
                                "thumbnail_url",
                                "view_count",
                                "like_count",
                                "comment_count",
                            ],
                        },
                    },
                    "required": ["video", "metadata"],
                },
                "thumbnail": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string"},
                        "imageUrl": {"type": "string"},
                        "source": {"type": "string"},
                        "mainText": {"type": "string"},
                        "textRatio": {"type": "number"},
                        "layoutComposition": {"type": "string"},
                        "ctrGrade": {"type": "string"},
                        "colors": {"type": "array", "items": {"type": "string"}},
                        "facePresence": {"type": "string"},
                        "numberEmphasis": {"type": "boolean"},
                        "emotionTrigger": {"type": "string"},
                        "coreAnalysis": {"type": "string"},
                        "evidence": {"type": "array", "items": {"type": "string"}},
                        "visualElements": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": [
                        "status",
                        "imageUrl",
                        "source",
                        "mainText",
                        "textRatio",
                        "layoutComposition",
                        "ctrGrade",
                        "colors",
                        "facePresence",
                        "numberEmphasis",
                        "emotionTrigger",
                        "coreAnalysis",
                        "evidence",
                        "visualElements",
                    ],
                },
                "hook": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string"},
                        "coreCard": {
                            "type": "object",
                            "properties": {
                                "hookRange": {"type": "string"},
                                "openingType": {"type": "string"},
                                "emotionTrigger": {"type": "string"},
                                "pacing": {"type": "string"},
                            },
                            "required": ["hookRange", "openingType", "emotionTrigger", "pacing"],
                        },
                        "insightBox": {
                            "type": "object",
                            "properties": {
                                "viewerPositioning": {"type": "string"},
                                "visualHook": {"type": "string"},
                                "firstSentence": {"type": "string"},
                            },
                            "required": ["viewerPositioning", "visualHook", "firstSentence"],
                        },
                        "coreAnalysis": {"type": "string"},
                        "evidence": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["status", "coreCard", "insightBox", "coreAnalysis", "evidence"],
                },
                "structure": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string"},
                        "overview": {"type": "string"},
                        "storyStructure": {"type": "string"},
                        "storySegments": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "role": {"type": "string"},
                                    "label": {"type": "string"},
                                    "startSec": {"type": "number"},
                                    "endSec": {"type": "number"},
                                    "sceneCount": {"type": "number"},
                                    "representativeTexts": {"type": "array", "items": {"type": "string"}},
                                    "summary": {"type": "string"},
                                },
                                "required": [
                                    "role",
                                    "label",
                                    "startSec",
                                    "endSec",
                                    "sceneCount",
                                    "representativeTexts",
                                    "summary",
                                ],
                            },
                        },
                        "editingPoints": {"type": "string"},
                        "editingDirections": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "key": {"type": "string"},
                                    "title": {"type": "string"},
                                    "summary": {"type": "string"},
                                },
                                "required": ["key", "title", "summary"],
                            },
                        },
                        "targetAudience": {"type": "string"},
                        "targetAudienceKeywords": {"type": "array", "items": {"type": "string"}},
                        "viralPoints": {"type": "array", "items": {"type": "string"}},
                        "viralPointCards": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "title": {"type": "string"},
                                    "summary": {"type": "string"},
                                    "mechanism": {"type": "string"},
                                    "evidence": {"type": "string"},
                                },
                                "required": ["title", "summary", "mechanism", "evidence"],
                            },
                        },
                        "trendContext": {"type": "string"},
                        "ctaStrategy": {"type": "string"},
                        "ctaAnalysis": {
                            "type": "object",
                            "properties": {
                                "type": {"type": "string"},
                                "explicit": {"type": "boolean"},
                                "observedText": {"type": "array", "items": {"type": "string"}},
                                "summary": {"type": "string"},
                                "recommendedAction": {"type": "string"},
                                "evidence": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": [
                                "type",
                                "explicit",
                                "observedText",
                                "summary",
                                "recommendedAction",
                                "evidence",
                            ],
                        },
                        "scenes": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "scene_number": {"type": "number"},
                                    "scene_role": {"type": "string"},
                                    "time_range": {"type": "string"},
                                    "scene_point": {"type": "string"},
                                    "why_it_works": {"type": "string"},
                                    "transfer_note": {"type": "string"},
                                    "duration_sec": {"type": "number"},
                                    "start_time_sec": {"type": "number"},
                                    "end_time_sec": {"type": "number"},
                                    "visual_summary": {"type": "string"},
                                    "narration_excerpt": {"type": "string"},
                                    "editing_takeaway": {"type": "string"},
                                },
                                "required": [
                                    "scene_number",
                                    "scene_role",
                                    "time_range",
                                    "scene_point",
                                    "why_it_works",
                                    "transfer_note",
                                    "duration_sec",
                                    "start_time_sec",
                                    "end_time_sec",
                                    "visual_summary",
                                    "narration_excerpt",
                                    "editing_takeaway",
                                ],
                            },
                        },
                    },
                    "required": [
                        "status",
                        "overview",
                        "storyStructure",
                        "storySegments",
                        "editingPoints",
                        "editingDirections",
                        "targetAudience",
                        "targetAudienceKeywords",
                        "viralPoints",
                        "viralPointCards",
                        "trendContext",
                        "ctaStrategy",
                        "ctaAnalysis",
                        "scenes",
                    ],
                },
            },
            "required": ["version", "source", "thumbnail", "hook", "structure"],
        },
    },
    "required": [
        "analysisVersion",
        "videoTypeGuess",
        "hookSummary",
        "editPace",
        "subtitleStyleSummary",
        "narrationStyleSummary",
        "persuasionStructureSummary",
        "targetAudienceGuess",
        "adaptableElements",
        "doNotCopyElements",
        "benchmarkProfile",
        "benchmarkDna",
        "riskReport",
        "normalized_analysis_tabs",
    ],
}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Probe Gemini direct/frames video analysis and emit frontend-compatible benchmark-analysis payload."
    )
    parser.add_argument("--url", default="", help="Source URL. YouTube URLs can be sent directly.")
    parser.add_argument("--video-path", default="", help="Local video path for upload/frames mode.")
    parser.add_argument("--mode", choices=["youtube-url", "upload", "frames"], default="youtube-url")
    parser.add_argument("--model", default="gemini-3.1-flash-lite-preview")
    parser.add_argument("--video-fps", type=float, default=1.0, help="Gemini video metadata fps for video modes.")
    parser.add_argument("--frame-fps", type=float, default=0.5, help="Frame sampling fps for frames mode.")
    parser.add_argument("--frame-max-width", type=int, default=640)
    parser.add_argument("--frame-jpeg-quality", type=int, default=5)
    parser.add_argument("--max-frames", type=int, default=24)
    parser.add_argument("--output", default="", help="Output JSON path. Defaults to temp/gemini_frontend_analysis_probe_<timestamp>.json")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    args = parser.parse_args()

    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is required")
    if args.mode == "youtube-url" and not args.url:
        raise RuntimeError("--url is required for youtube-url mode")
    if args.mode in {"upload", "frames"} and not args.video_path and not args.url:
        raise RuntimeError("--video-path or --url is required for upload/frames mode")

    started_at = time.perf_counter()
    client = genai.Client(api_key=settings.gemini_api_key)

    local_video_path = args.video_path
    frame_paths: list[Path] = []
    with tempfile.TemporaryDirectory(prefix="gemini-frontend-analysis-") as temp_dir:
        if args.mode in {"upload", "frames"} and not local_video_path:
            local_video_path = build_local_source_video_path(f"gemini-frontend-{int(time.time())}")
            Path(local_video_path).parent.mkdir(parents=True, exist_ok=True)
            local_video_path = download_video(args.url, local_video_path)

        if args.mode == "frames":
            frame_paths = _extract_frames(
                video_path=Path(local_video_path),
                output_dir=Path(temp_dir) / "frames",
                fps=args.frame_fps,
                max_width=args.frame_max_width,
                jpeg_quality=args.frame_jpeg_quality,
                max_frames=args.max_frames,
            )

        contents = _build_contents(
            client=client,
            mode=args.mode,
            url=args.url,
            video_path=local_video_path,
            frame_paths=frame_paths,
            prompt=args.prompt,
            video_fps=args.video_fps,
        )

        input_token_count = _count_input_tokens(client=client, model=args.model, contents=contents)
        config = types.GenerateContentConfig(
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=FRONTEND_PAYLOAD_SCHEMA,
        )
        response = client.models.generate_content(
            model=args.model,
            contents=contents,
            config=config,
        )

    elapsed_ms = round((time.perf_counter() - started_at) * 1000, 2)
    frontend_payload = _parse_response_text(response.text)
    source_url = args.url or ""
    _inject_runtime_known_fields(frontend_payload, source_url=source_url)

    payload = {
        "meta": {
            "mode": args.mode,
            "model": args.model,
            "url": args.url,
            "video_path": local_video_path,
            "video_fps": args.video_fps,
            "frame_fps": args.frame_fps if args.mode == "frames" else None,
            "frame_max_width": args.frame_max_width if args.mode == "frames" else None,
            "frame_jpeg_quality": args.frame_jpeg_quality if args.mode == "frames" else None,
            "frame_count": len(frame_paths),
            "elapsed_ms": elapsed_ms,
            "input_token_count": input_token_count,
            "usage": _usage_payload(response),
        },
        "frontend_payload": {
            "submissionStatus": "COMPLETED",
            "analysisStatus": "COMPLETED",
            "projectStatus": "BENCHMARK_ANALYSIS_COMPLETED",
            "currentStep": "CATEGORY_SELECTION",
            "readyForCategorySelection": True,
            **frontend_payload,
            "analysisRawPayload": {
                "source_url": source_url,
                "normalized_source_url": source_url,
                "platform_type": _platform_from_url(source_url),
                "normalized_analysis_tabs": frontend_payload.get("normalized_analysis_tabs"),
                "gemini_direct_frontend_analysis": frontend_payload,
                "token_probe": {
                    "mode": args.mode,
                    "model": args.model,
                    "input_token_count": input_token_count,
                    "output_token_count": _usage_payload(response).get("candidates_token_count"),
                    "total_token_count": _usage_payload(response).get("total_token_count"),
                    "frame_count": len(frame_paths),
                },
            },
        },
    }

    output_path = Path(args.output) if args.output else ROOT / "temp" / f"gemini_frontend_analysis_probe_{int(time.time())}.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({"output": str(output_path), "elapsed_ms": elapsed_ms, "input_token_count": input_token_count}, ensure_ascii=False))
    return 0


def _build_contents(
    *,
    client,
    mode: str,
    url: str,
    video_path: str,
    frame_paths: list[Path],
    prompt: str,
    video_fps: float,
):
    if mode == "youtube-url":
        return types.Content(
            parts=[
                types.Part(
                    file_data=types.FileData(file_uri=url, mime_type="video/*"),
                    video_metadata=types.VideoMetadata(fps=video_fps),
                ),
                types.Part(text=prompt),
            ]
        )

    if mode == "upload":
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
                    video_metadata=types.VideoMetadata(fps=video_fps),
                ),
                types.Part(text=prompt),
            ]
        )

    if not frame_paths:
        raise RuntimeError("frames mode produced no frames")
    parts: list[Any] = [types.Part(text=_frames_prompt_prefix(len(frame_paths)))]
    for index, frame_path in enumerate(frame_paths, start=1):
        parts.append(types.Part(text=f"[frame_{index:03d}]"))
        parts.append(
            types.Part(
                inline_data=types.Blob(
                    mime_type="image/jpeg",
                    data=frame_path.read_bytes(),
                )
            )
        )
    parts.append(types.Part(text=prompt))
    return types.Content(parts=parts)


def _frames_prompt_prefix(frame_count: int) -> str:
    return (
        f"이 입력은 영상 전체가 아니라 시간순으로 압축 추출한 대표 프레임 {frame_count}장입니다. "
        "오디오와 실제 음성은 확인할 수 없으므로, 내레이션은 자막/화면 문맥으로 확인 가능한 범위에서만 분석하세요."
    )


def _extract_frames(
    *,
    video_path: Path,
    output_dir: Path,
    fps: float,
    max_width: int,
    jpeg_quality: int,
    max_frames: int,
) -> list[Path]:
    if not video_path.exists() or video_path.stat().st_size <= 0:
        raise RuntimeError(f"video file does not exist or is empty: {video_path}")
    output_dir.mkdir(parents=True, exist_ok=True)
    pattern = output_dir / "frame_%04d.jpg"
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(video_path),
        "-vf",
        f"fps={fps},scale={max_width}:-2:force_original_aspect_ratio=decrease",
        "-frames:v",
        str(max_frames),
        "-q:v",
        str(jpeg_quality),
        str(pattern),
    ]
    completed = subprocess.run(command, check=False, capture_output=True, text=True)
    if completed.returncode != 0:
        raise RuntimeError(f"ffmpeg frame extraction failed: {completed.stderr.strip()}")
    frames = sorted(output_dir.glob("frame_*.jpg"))
    if not frames:
        raise RuntimeError("ffmpeg frame extraction produced no frames")
    return frames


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


def _count_input_tokens(*, client, model: str, contents: Any) -> int:
    result = client.models.count_tokens(model=model, contents=contents)
    total = getattr(result, "total_tokens", None)
    if total is None:
        raise RuntimeError("Gemini count_tokens did not return total_tokens")
    return int(total)


def _parse_response_text(text: str) -> dict[str, Any]:
    normalized = str(text or "").strip()
    if not normalized:
        raise RuntimeError("Gemini returned an empty response")
    return json.loads(normalized)


def _inject_runtime_known_fields(payload: dict[str, Any], *, source_url: str) -> None:
    tabs = dict(payload.get("normalized_analysis_tabs") or {})
    source = dict(tabs.get("source") or {})
    metadata = dict(source.get("metadata") or {})
    metadata["source_url"] = source_url or metadata.get("source_url", "")
    metadata["platform_type"] = metadata.get("platform_type") or _platform_from_url(source_url)
    source["metadata"] = metadata
    tabs["source"] = source
    tabs["version"] = tabs.get("version") or "benchmark_analysis_tabs.gemini_direct.v1"
    payload["normalized_analysis_tabs"] = tabs
    payload["analysisVersion"] = payload.get("analysisVersion") or "gemini_direct_frontend_analysis.v1"


def _platform_from_url(url: str) -> str:
    lowered = (url or "").lower()
    if "youtube.com" in lowered or "youtu.be" in lowered:
        return "YOUTUBE"
    if "instagram.com" in lowered:
        return "INSTAGRAM"
    if "tiktok.com" in lowered:
        return "TIKTOK"
    return "UNKNOWN"


def _usage_payload(response: Any) -> dict[str, Any]:
    metadata = getattr(response, "usage_metadata", None)
    if metadata is None:
        return {}
    return {
        "prompt_token_count": getattr(metadata, "prompt_token_count", None),
        "candidates_token_count": getattr(metadata, "candidates_token_count", None),
        "thoughts_token_count": getattr(metadata, "thoughts_token_count", None),
        "total_token_count": getattr(metadata, "total_token_count", None),
    }


if __name__ == "__main__":
    raise SystemExit(main())
