from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


def _run_nvidia_smi() -> dict[str, Any]:
    command = [
        "nvidia-smi",
        "--query-gpu=index,utilization.gpu,memory.used,memory.total",
        "--format=csv,noheader,nounits",
    ]
    try:
        completed = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        return {
            "available": False,
            "error": str(exc),
            "samples": [],
        }

    samples: list[dict[str, int]] = []
    for line in completed.stdout.splitlines():
        parts = [item.strip() for item in line.split(",")]
        if len(parts) != 4:
            continue
        try:
            samples.append(
                {
                    "gpu_index": int(parts[0]),
                    "utilization_gpu": int(parts[1]),
                    "memory_used_mb": int(parts[2]),
                    "memory_total_mb": int(parts[3]),
                }
            )
        except ValueError:
            continue
    return {
        "available": True,
        "samples": samples,
    }


def _poll_gpu_samples(duration_seconds: float, interval_seconds: float) -> list[dict[str, Any]]:
    deadline = time.monotonic() + max(0.0, duration_seconds)
    observations: list[dict[str, Any]] = []
    while True:
        observations.append(
            {
                "captured_at": time.time(),
                "snapshot": _run_nvidia_smi(),
            }
        )
        if time.monotonic() >= deadline:
            break
        time.sleep(max(interval_seconds, 0.1))
    return observations


def _spawn(command: str) -> subprocess.Popen[str]:
    return subprocess.Popen(
        shlex.split(command),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _collect_process_result(process: subprocess.Popen[str], timeout_seconds: float) -> dict[str, Any]:
    started_at = time.time()
    timed_out = False
    try:
        stdout, stderr = process.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.terminate()
        try:
            stdout, stderr = process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate()
    ended_at = time.time()
    return {
        "returncode": process.returncode,
        "timed_out": timed_out,
        "duration_seconds": round(ended_at - started_at, 3),
        "stdout_tail": "\n".join((stdout or "").splitlines()[-20:]),
        "stderr_tail": "\n".join((stderr or "").splitlines()[-20:]),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="analysis와 encoding 명령을 같은 머신에서 순차/중첩 실행해 shared GPU stress 결과를 기록합니다."
    )
    parser.add_argument("--analysis-command", required=True, help="분석 작업 실행 명령")
    parser.add_argument("--encoding-command", required=True, help="인코딩 작업 실행 명령")
    parser.add_argument("--encoding-warmup-seconds", type=float, default=5.0)
    parser.add_argument("--gpu-poll-seconds", type=float, default=2.0)
    parser.add_argument("--analysis-timeout-seconds", type=float, default=1800.0)
    parser.add_argument("--encoding-timeout-seconds", type=float, default=1800.0)
    parser.add_argument("--output", type=Path, default=None, help="JSON 결과 저장 경로")
    args = parser.parse_args()

    report: dict[str, Any] = {
        "started_at": time.time(),
        "analysis_command": args.analysis_command,
        "encoding_command": args.encoding_command,
        "encoding_warmup_seconds": args.encoding_warmup_seconds,
        "gpu_poll_seconds": args.gpu_poll_seconds,
    }

    encoding_process = _spawn(args.encoding_command)
    time.sleep(max(args.encoding_warmup_seconds, 0.0))
    report["warmup_gpu_samples"] = _poll_gpu_samples(
        duration_seconds=args.gpu_poll_seconds,
        interval_seconds=max(args.gpu_poll_seconds / 2, 0.5),
    )

    analysis_process = _spawn(args.analysis_command)
    report["analysis_result"] = _collect_process_result(
        analysis_process,
        timeout_seconds=args.analysis_timeout_seconds,
    )
    report["overlap_gpu_samples"] = _poll_gpu_samples(
        duration_seconds=args.gpu_poll_seconds,
        interval_seconds=max(args.gpu_poll_seconds / 2, 0.5),
    )
    report["encoding_result"] = _collect_process_result(
        encoding_process,
        timeout_seconds=args.encoding_timeout_seconds,
    )

    report["ended_at"] = time.time()
    report["status"] = (
        "ok"
        if report["analysis_result"]["returncode"] == 0 and report["encoding_result"]["returncode"] == 0
        else "warn"
    )

    payload = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    print(payload)
    return 0 if report["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
