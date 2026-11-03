"""Offline Reference analysis burst probe. Run inside worker with `python - < this-file`.

Synthetic Apify/Gemini delays model service time; this is not a provider or
Temporal benchmark. All outbound connections and child processes are blocked.
"""

from __future__ import annotations

import argparse
import asyncio
import concurrent.futures
import json
import math
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import requests
from google.genai import models

from src.platform.benchmark.engines.base import BenchmarkAnalysisEngineContext
from src.platform.benchmark.engines.gemini_direct_engine import GeminiDirectBenchmarkAnalysisEngine
from src.platform.benchmark.gemini_client import initialize_gemini_client, shutdown_gemini_client
from src.utils.settings import settings


SOURCE_URL = "https://www.instagram.com/reel/ABC123/"
VIDEO_URL = "https://video.example.invalid/reference.mp4"
PROVIDER_PAYLOAD = {
    "schemaVersion": "reference_analysis.v3",
    "videoSummary": {"content": "요약", "flow": "전개", "threeLineSummary": ["하나", "둘", "셋"]},
    "transcriptSegments": [{"id": "t1", "startTime": "00:00.000", "endTime": "00:01.000", "text": "통합 대사"}],
    "scenes": [
        {"id": "scene-1", "startTime": "00:00.000", "endTime": "00:01.000", "subject": "제품", "action": "제품을 보여줌", "camera": "클로즈업", "framing": "단일 인물 구도", "composition": "중앙 배치", "captionSignals": ["하단 자막"], "audioSignals": ["효과음"], "visibleContent": "제품이 화면에 보임", "narrativeFunction": "주의를 끎"},
        {"id": "scene-2", "startTime": "00:01.000", "endTime": "01:24.500", "subject": "사용자", "action": "제품을 사용함", "camera": "미디엄 샷", "framing": "두 인물 구도", "composition": "전경과 배경", "captionSignals": [], "audioSignals": [], "visibleContent": "사용 장면이 이어짐", "narrativeFunction": "해결을 보여줌"},
    ],
    "frameworkStages": [{"id": "stage-1", "name": "훅", "startTime": "00:00.000", "endTime": "01:24.500", "role": "hook", "contentSummary": "첫 장면과 해결", "sceneIds": ["scene-1", "scene-2"], "transcriptSegmentIds": ["t1"], "integratedInterpretation": "첫 장면의 관심을 사용 장면의 해결로 연결한다", "videoEvidence": [{"startTime": "00:00.000", "endTime": "01:24.500", "observation": "제품 소개 뒤 사용 장면이 이어진다"}]}],
}
RESPONSE_TEXT = json.dumps(PROVIDER_PAYLOAD, ensure_ascii=False)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--concurrency", nargs="+", type=int, default=[1, 2, 5, 10, 20], help="Burst sizes")
    parser.add_argument("--apify-delay", type=float, default=0.0, help="Optional synthetic delay; not calibrated to production")
    parser.add_argument("--gemini-delay", type=float, default=0.0, help="Optional synthetic delay; not calibrated to production")
    parser.add_argument("--thread-workers", type=int, default=settings.bukae_worker_thread_pool_max_workers)
    parser.add_argument("--admission-cap", type=int, default=settings.temporal_max_concurrent_activities)
    parser.add_argument("--sample-interval", type=float, default=0.2)
    parser.add_argument("--max-seconds", type=float, default=600.0)
    parser.add_argument("--max-memory-percent", type=float, default=90.0)
    args = parser.parse_args(argv)
    if not args.concurrency or any(n < 1 or n > 100 for n in args.concurrency):
        parser.error("each concurrency must be in 1..100")
    if len(args.concurrency) > 20:
        parser.error("at most 20 stages")
    for name in ("apify_delay", "gemini_delay"):
        value = getattr(args, name)
        if not math.isfinite(value) or value < 0 or value > 600:
            parser.error(f"{name} must be finite and in 0..600")
    for name in ("sample_interval", "max_seconds"):
        value = getattr(args, name)
        if not math.isfinite(value) or value <= 0 or value > 3600:
            parser.error(f"{name} must be finite and in (0, 3600]")
    if args.sample_interval > 1:
        parser.error("sample-interval must be at most 1 second")
    if not math.isfinite(args.max_memory_percent) or not 1 <= args.max_memory_percent <= 100:
        parser.error("max-memory-percent must be finite and in 1..100")
    if not 1 <= args.thread_workers <= 100 or not 1 <= args.admission_cap <= 100:
        parser.error("thread-workers and admission-cap must be in 1..100")
    return args


def _blocked(*_args, **_kwargs):
    raise RuntimeError("offline probe blocked unexpected network or subprocess operation")


def _wait(delay, stop):
    if stop.wait(delay):
        raise RuntimeError("probe stopped during synthetic provider delay")


def _memory_sample():
    rss = None
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                rss = int(line.split()[1]) * 1024
                break
    except (OSError, ValueError):
        pass
    base = Path("/sys/fs/cgroup")
    def read_number(path):
        try:
            value = path.read_text().strip()
            return int(value) if value != "max" else None
        except (OSError, ValueError):
            return None
    current = read_number(base / "memory.current")
    limit = read_number(base / "memory.max")
    peak = read_number(base / "memory.peak")
    if current is None:
        current = read_number(base / "memory/memory.usage_in_bytes")
        limit = read_number(base / "memory/memory.limit_in_bytes")
        peak = read_number(base / "memory/memory.max_usage_in_bytes")
    if limit is not None and limit >= 1 << 60:
        limit = None
    return {"process_rss_bytes": rss, "cgroup_current_bytes": current, "cgroup_limit_bytes": limit, "cgroup_peak_bytes": peak}


def _percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[math.ceil(fraction * len(ordered)) - 1], 3)


def _summary(values):
    return {"p50": _percentile(values, 0.5), "p95": _percentile(values, 0.95), "max": round(max(values), 3) if values else None}


def _context(index):
    return BenchmarkAnalysisEngineContext(
        project_id=f"probe-{index}", benchmark_submission_id=f"probe-{index}",
        source_url=SOURCE_URL, user_id="", platform_type="INSTAGRAM",
        reference_analysis_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        source_id="11111111-1111-4111-8111-111111111111", reference_mode="REFERENCE_V1",
    )


async def _stage(count, args, stop):
    loop = asyncio.get_running_loop()
    admission = asyncio.Semaphore(args.admission_cap)
    dispatched = time.perf_counter()
    cpu_before = time.process_time()
    baseline = _memory_sample()
    samples = [baseline]
    def memory_too_high(sample):
        limit = sample["cgroup_limit_bytes"]
        current = sample["cgroup_current_bytes"]
        return bool(limit and current is not None and current / limit * 100 >= args.max_memory_percent)

    if memory_too_high(baseline):
        stop.set()
        raise RuntimeError("cgroup memory limit reached before burst")

    async def sampler():
        while True:
            await asyncio.sleep(args.sample_interval)
            sample = _memory_sample()
            samples.append(sample)
            if memory_too_high(sample):
                stop.set()

    async def job(index):
        queued = time.perf_counter()
        async with admission:
            if stop.is_set():
                raise RuntimeError("probe stopped before admission")
            admitted = time.perf_counter()
            try:
                result = await GeminiDirectBenchmarkAnalysisEngine().analyze(_context(index))
                if result.reference_analysis_result is None or result.reference_analysis_result.get("schemaVersion") != "reference_analysis.v3":
                    raise RuntimeError("analysis returned no validated V3 result")
                ended = time.perf_counter()
                return ((admitted - queued) * 1000, (ended - admitted) * 1000, (ended - queued) * 1000)
            except BaseException:
                stop.set()
                raise

    sample_task = asyncio.create_task(sampler())
    try:
        outcomes = await asyncio.gather(*(job(i) for i in range(count)), return_exceptions=True)
        ended = time.perf_counter()
    finally:
        sample_task.cancel()
        try:
            await sample_task
        except asyncio.CancelledError:
            pass
    samples.append(_memory_sample())
    idle = _memory_sample()
    successful = [item for item in outcomes if not isinstance(item, BaseException)]
    failed = [item for item in outcomes if isinstance(item, BaseException)]
    return {
        "kind": "stage", "burst": count, "completed": len(successful), "failed": len(failed),
        "error_types": sorted({type(item).__name__ for item in failed}),
        "queue_admission_ms": _summary([item[0] for item in successful]),
        "execution_ms": _summary([item[1] for item in successful]),
        "end_to_end_ms": _summary([item[2] for item in successful]),
        "wall_seconds": round(ended - dispatched, 3),
        "completed_per_second_in_burst": round(len(successful) / (ended - dispatched), 3),
        "process_cpu_seconds": round(time.process_time() - cpu_before, 3),
        "memory_baseline": baseline, "memory_idle_after": idle,
        "process_rss_sampled_max_bytes": max((s["process_rss_bytes"] for s in samples if s["process_rss_bytes"] is not None), default=None),
        "cgroup_current_sampled_max_bytes": max((s["cgroup_current_bytes"] for s in samples if s["cgroup_current_bytes"] is not None), default=None),
        "cgroup_lifetime_peak_bytes": max((s["cgroup_peak_bytes"] for s in samples if s["cgroup_peak_bytes"] is not None), default=None),
    }


async def run(args):
    stop = threading.Event()
    expected_endpoint = "https://api.apify.com/v2/acts/" + settings.apify_instagram_actor_id.replace("/", "~") + "/run-sync-get-dataset-items"

    def apify_post(url, **kwargs):
        body = kwargs.get("json")
        headers = kwargs.get("headers")
        if (
            url != expected_endpoint
            or not isinstance(body, dict)
            or body.get("username") != [SOURCE_URL]
            or body.get("resultsLimit") != 1
            or body.get("includeDownloadedVideo") is not False
            or not isinstance(headers, dict)
            or headers.get("Authorization") != "Bearer offline-probe-token"
        ):
            raise RuntimeError("unexpected Apify request")
        _wait(args.apify_delay, stop)
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: [{"videoUrl": VIDEO_URL, "videoDuration": 84.5}])

    def gemini_generate(_self, **kwargs):
        if kwargs.get("model") != "offline-probe" or len(kwargs.get("contents").parts) != 2:
            raise RuntimeError("unexpected Gemini request")
        _wait(args.gemini_delay, stop)
        return SimpleNamespace(text=RESPONSE_TEXT, parsed=None)

    def video_size_get(url, **kwargs):
        if (url != VIDEO_URL
                or kwargs.get("headers") != {"Range": "bytes=0-255", "Accept-Encoding": "identity"}
                or kwargs.get("stream") is not True or kwargs.get("allow_redirects") is not False
                or kwargs.get("params") or kwargs.get("data") or kwargs.get("json")):
            _blocked()
        # Only the router's header probe is synthetic; downloads stay blocked.
        response = requests.Response()
        response.status_code = 206
        response.headers.update({"Content-Range": "bytes 0-255/1000000", "Content-Length": "256"})
        response._content = b""
        response._content_consumed = True
        return response

    loop = asyncio.get_running_loop()
    loop.set_default_executor(concurrent.futures.ThreadPoolExecutor(max_workers=args.thread_workers))
    print(json.dumps({"kind": "config", "pid": os.getpid(), "concurrency": args.concurrency, "synthetic_apify_delay_seconds": args.apify_delay, "synthetic_gemini_delay_seconds": args.gemini_delay, "delay_provenance": "optional synthetic inputs; 44 seconds is full worker request time, not provider delay", "thread_workers": args.thread_workers, "admission_cap": args.admission_cap, "max_memory_percent": args.max_memory_percent, "scope": "probe process includes Python/SDK overhead; no Temporal/API/auth/DB/provider network; cgroup includes other container processes"}), flush=True)
    started = time.monotonic()
    deadline = loop.call_later(args.max_seconds, stop.set)
    old_handlers = {kind: signal.getsignal(kind) for kind in (signal.SIGINT, signal.SIGTERM)}
    for kind in old_handlers:
        signal.signal(kind, lambda _signum, _frame: stop.set())
    with patch.object(socket.socket, "connect", _blocked), patch.object(socket.socket, "connect_ex", _blocked), patch.object(socket.socket, "sendto", _blocked), patch.object(socket, "getaddrinfo", _blocked), patch.object(socket, "gethostbyname", _blocked), patch.object(socket, "gethostbyname_ex", _blocked), patch.object(socket, "gethostbyaddr", _blocked), patch.object(subprocess, "Popen", _blocked), patch.object(subprocess, "run", _blocked), patch.object(requests, "post", apify_post), patch.object(requests, "get", video_size_get), patch.object(requests, "delete", _blocked), patch.object(models.Models, "generate_content", gemini_generate):
        try:
            initialize_gemini_client()
            for count in args.concurrency:
                if stop.is_set():
                    raise TimeoutError("probe stop requested or overall deadline reached")
                remaining = args.max_seconds - (time.monotonic() - started)
                if remaining <= 0:
                    raise TimeoutError("overall deadline reached")
                stage = await asyncio.wait_for(_stage(count, args, stop), timeout=remaining)
                print(json.dumps(stage), flush=True)
                if stage["failed"]:
                    return 1
                if stop.is_set():
                    print(json.dumps({"kind": "stop", "reason": "stop requested or cgroup memory threshold reached"}), flush=True)
                    return 1
        except (TimeoutError, asyncio.TimeoutError) as exc:
            stop.set()
            print(json.dumps({"kind": "stop", "reason": type(exc).__name__}), flush=True)
            return 1
        finally:
            try:
                stop.set()
                await shutdown_gemini_client()
            finally:
                deadline.cancel()
                for kind, handler in old_handlers.items():
                    signal.signal(kind, handler)
    return 0


def main(argv=None):
    args = parse_args(argv)
    try:
        with patch.multiple(
            settings,
            social_external_uri_instagram_enabled=True,
            apify_token="offline-probe-token",
            gemini_api_key="offline-probe-key",
            vertex_ai_enabled=False,
            benchmark_analysis_generate_retry_delay_seconds=0.001,
            benchmark_analysis_model_name="offline-probe",
        ):
            return asyncio.run(run(args))
    except Exception as exc:
        print(json.dumps({"kind": "error", "type": type(exc).__name__, "message": str(exc)}), flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
