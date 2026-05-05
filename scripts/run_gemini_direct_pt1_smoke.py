#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URL = "https://www.youtube.com/shorts/ayRk_P7BMnM"
DEFAULT_OUT_DIR = REPO_ROOT / "temp" / "gemini_direct_pt1_smoke"


def _ensure_repo_on_path() -> None:
    os.chdir(REPO_ROOT)
    python_bin_dir = str(Path(sys.executable).resolve().parent)
    current_path = os.environ.get("PATH", "")
    if python_bin_dir and python_bin_dir not in current_path.split(os.pathsep):
        os.environ["PATH"] = os.pathsep.join([python_bin_dir, current_path]) if current_path else python_bin_dir
    repo_root = str(REPO_ROOT)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _elapsed_ms(started_at: float) -> int:
    return int((time.perf_counter() - started_at) * 1000)


def _compact(value: Any, *, limit: int = 180) -> str:
    text = str(value or "").strip().replace("\n", " ")
    if len(text) <= limit:
        return text
    return f"{text[:limit].rstrip()}..."


def _infer_platform_type(url: str) -> str:
    lowered = str(url or "").lower()
    if "instagram.com" in lowered:
        return "INSTAGRAM"
    if "tiktok.com" in lowered:
        return "TIKTOK"
    if "youtube.com" in lowered or "youtu.be" in lowered:
        return "YOUTUBE"
    return "UNKNOWN"


def _benchmark_context(args: argparse.Namespace, run_id: str) -> dict[str, Any]:
    return {
        "projectId": args.project_id or f"gemini-direct-smoke-{run_id}",
        "benchmarkSubmissionId": args.benchmark_submission_id or f"benchmark-{run_id}",
        "sourceUrl": args.url,
        "normalizedSourceUrl": args.url,
        "platformType": _infer_platform_type(args.url),
    }


def _product_fact_sheet(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "product_name": args.product_name,
        "core_problem": args.viewer_problem,
        "core_benefits": [args.key_features, args.main_benefit],
        "target_customer": args.target_audience,
        "cta_goal": args.cta_goal,
        "one_line_intro": args.main_benefit,
        "proof_points": [args.proof_source],
        "target_duration_sec": args.duration_sec,
    }


def _planning_context(args: argparse.Namespace, run_id: str, benchmark_result: dict[str, Any]) -> dict[str, Any]:
    return {
        "projectId": args.project_id or f"gemini-direct-smoke-{run_id}",
        "planningSessionId": args.planning_session_id or f"planning-{run_id}",
        "category": "PRODUCT_PROMOTION",
        "currentStep": "PLANNING",
        "productFactSheet": _product_fact_sheet(args),
        "benchmarkProfile": dict(benchmark_result.get("benchmarkProfile") or {}),
        "benchmarkDna": dict(benchmark_result.get("benchmarkDna") or {}),
        "benchmarkRiskReport": dict(benchmark_result.get("riskReport") or {}),
        "analysisRawPayload": dict(benchmark_result.get("analysisRawPayload") or {}),
        "intakeContext": {
            "category": "PRODUCT_PROMOTION",
            "raw_input_summary": args.intake_summary,
        },
        "messages": [],
    }


def _stage(label: str) -> float:
    print(f"\n[gemini-direct-pt1] {label} 시작", flush=True)
    return time.perf_counter()


def _done(label: str, started_at: float) -> None:
    print(f"[gemini-direct-pt1] {label} 완료 elapsed_ms={_elapsed_ms(started_at)}", flush=True)


def _print_benchmark_report(result: dict[str, Any]) -> None:
    raw = dict(result.get("analysisRawPayload") or {})
    tabs = dict(raw.get("normalized_analysis_tabs") or {})
    structure = dict(tabs.get("structure") or {})
    hook = dict(tabs.get("hook") or {})
    hook_card = dict(hook.get("coreCard") or {})
    cta = dict(structure.get("ctaAnalysis") or {})
    token_probe = dict(raw.get("token_probe") or {})
    scenes = list(structure.get("scenes") or [])

    print("\n[gemini-direct-pt1] benchmark report", flush=True)
    print(f"  analysisVersion: {result.get('analysisVersion')}", flush=True)
    print(f"  videoTypeGuess: {result.get('videoTypeGuess')}", flush=True)
    print(f"  hookSummary: {_compact(result.get('hookSummary'))}", flush=True)
    print(f"  hookRange: {hook_card.get('hookRange')} / pacing={hook_card.get('pacing')}", flush=True)
    print(f"  ctaType: {cta.get('type')} explicit={cta.get('explicit')}", flush=True)
    print(f"  ctaObserved: {_compact(', '.join(cta.get('observedText') or []))}", flush=True)
    print(f"  ctaStrategy: {_compact(structure.get('ctaStrategy'))}", flush=True)
    print(f"  scenes: {len(scenes)}", flush=True)
    for scene in scenes[:6]:
        print(
            "    "
            f"{scene.get('scene_number')}. {scene.get('scene_role')} "
            f"{scene.get('time_range')} - {_compact(scene.get('scene_point'), limit=80)}",
            flush=True,
        )
    print(f"  tokenProbe: {token_probe}", flush=True)


def _print_pt1_report(result: dict[str, Any]) -> None:
    questions = list(result.get("clarifyingQuestions") or [])
    artifacts = dict(result.get("planningArtifacts") or {})
    pt1_context = dict(artifacts.get("pt1_question_context") or {})
    canonical = dict(result.get("canonicalSlotState") or {})

    print("\n[gemini-direct-pt1] pt1 report", flush=True)
    print(f"  planningStatus: {result.get('planningStatus')}", flush=True)
    print(f"  planningMode: {result.get('planningMode')}", flush=True)
    print(f"  readyForApproval: {result.get('readyForApproval')}", flush=True)
    print(f"  questionCount: {len(questions)}", flush=True)
    print(f"  questionSource: {pt1_context.get('question_source')}", flush=True)
    print(f"  readinessLevel: {pt1_context.get('readiness_level')}", flush=True)
    print(f"  missingSlots: {canonical.get('missing_slots')}", flush=True)
    print(f"  blockingSlots: {canonical.get('blocking_slots')}", flush=True)
    for index, question in enumerate(questions, start=1):
        print(
            "    "
            f"Q{index} slot={question.get('slotKey')} title={question.get('title')} "
            f"question={_compact(question.get('question'), limit=160)}",
            flush=True,
        )
        reason = question.get("reasonWhyAsked") or question.get("referenceInsight")
        if reason:
            print(f"       reason={_compact(reason, limit=160)}", flush=True)


def _quality_checks(benchmark_result: dict[str, Any], pt1_result: dict[str, Any]) -> dict[str, Any]:
    raw = dict(benchmark_result.get("analysisRawPayload") or {})
    tabs = dict(raw.get("normalized_analysis_tabs") or {})
    structure = dict(tabs.get("structure") or {})
    hook = dict(tabs.get("hook") or {})
    hook_card = dict(hook.get("coreCard") or {})
    cta = dict(structure.get("ctaAnalysis") or {})
    cta_strategy = str(structure.get("ctaStrategy") or "")
    cta_evidence = "\n".join(str(item or "") for item in cta.get("evidence") or [])
    cta_observed = "\n".join(str(item or "") for item in cta.get("observedText") or [])
    questions = list(pt1_result.get("clarifyingQuestions") or [])

    question_text = "\n".join(str(question.get("question") or "") for question in questions)
    checks = {
        "benchmark_has_tabs": bool(tabs.get("hook") and tabs.get("structure") and tabs.get("thumbnail")),
        "hook_pacing_contract": hook_card.get("pacing") in {"fast", "medium", "slow"},
        "hook_range_contract": "~" in str(hook_card.get("hookRange") or "") and str(hook_card.get("hookRange") or "").endswith("초"),
        "cta_detected_or_explicit_none": cta.get("type") in {"explicit", "implicit_closing", "none_detected"},
        "cta_has_observed_or_evidence": bool(cta_strategy.strip() and (cta_observed.strip() or cta_evidence.strip())),
        "pt1_questions_present": len(questions) > 0,
        "pt1_questions_reference_based": any(token in question_text for token in ("레퍼런스", "영상", "구조", "초반", "CTA", "후킹")),
    }
    checks["passed"] = all(checks.values())
    return checks


async def _run(args: argparse.Namespace) -> None:
    os.environ["BENCHMARK_ANALYSIS_ENGINE"] = "gemini_direct"
    _ensure_repo_on_path()

    from src.platform.benchmark.benchmark_runtime import build_benchmark_analysis_async
    from src.platform.planning.pt1_question_engine import build_fast_pt1_question_result

    run_id = args.run_id or uuid.uuid4().hex[:12]
    out_dir = Path(args.out_dir).expanduser().resolve() / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"[gemini-direct-pt1] run_id={run_id}", flush=True)
    print(f"[gemini-direct-pt1] out_dir={out_dir}", flush=True)
    print(f"[gemini-direct-pt1] url={args.url}", flush=True)

    benchmark_path = out_dir / "01_benchmark_gemini_direct.json"
    pt1_path = out_dir / "02_pt1_questions.json"
    report_path = out_dir / "03_report.json"

    if args.reuse_benchmark and benchmark_path.exists():
        benchmark_result = _read_json(benchmark_path)
        print(f"[gemini-direct-pt1] benchmark 재사용 path={benchmark_path}", flush=True)
    else:
        started_at = _stage("benchmark gemini-direct")
        benchmark_result = await build_benchmark_analysis_async(_benchmark_context(args, run_id))
        _done("benchmark gemini-direct", started_at)
        _write_json(benchmark_path, benchmark_result)

    _print_benchmark_report(benchmark_result)

    started_at = _stage("pt1 question generation")
    pt1_result = await build_fast_pt1_question_result(
        _planning_context(args, run_id, benchmark_result),
        allow_llm=not args.no_llm,
        allow_text_classification=not args.no_llm,
    )
    _done("pt1 question generation", started_at)
    _write_json(pt1_path, pt1_result)
    _print_pt1_report(pt1_result)

    checks = _quality_checks(benchmark_result, pt1_result)
    report = {
        "run_id": run_id,
        "url": args.url,
        "out_dir": str(out_dir),
        "benchmark_json": str(benchmark_path),
        "pt1_json": str(pt1_path),
        "checks": checks,
    }
    _write_json(report_path, report)
    print("\n[gemini-direct-pt1] checks", flush=True)
    print(json.dumps(checks, ensure_ascii=False, indent=2), flush=True)
    print(f"[gemini-direct-pt1] report={report_path}", flush=True)
    if args.fail_on_check and not checks["passed"]:
        raise SystemExit(2)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run Gemini direct benchmark analysis then PT1 question generation.")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--run-id", default="")
    parser.add_argument("--reuse-benchmark", action="store_true")
    parser.add_argument("--no-llm", action="store_true")
    parser.add_argument("--fail-on-check", action="store_true")
    parser.add_argument("--project-id", default="")
    parser.add_argument("--benchmark-submission-id", default="")
    parser.add_argument("--planning-session-id", default="")
    parser.add_argument("--product-name", default="불닭볶음면")
    parser.add_argument("--key-features", default="매운 볶음면, 간편 조리, 다양한 조합 레시피")
    parser.add_argument("--target-audience", default="매번 같은 불닭 조합이 지겨운 숏폼 시청자")
    parser.add_argument("--viewer-problem", default="매번 똑같은 불닭 레시피가 지겨움")
    parser.add_argument("--main-benefit", default="불닭을 새로운 조합으로 즐기는 저장 가치 있는 레시피")
    parser.add_argument("--proof-source", default="완성 비주얼, 조리 과정, 실제 먹는 반응")
    parser.add_argument("--cta-goal", default="저장/공유 유도")
    parser.add_argument("--intake-summary", default="Gemini direct 분석 기반 상품홍보 PT1 질문 생성 smoke")
    parser.add_argument("--duration-sec", type=int, default=30)
    return parser


def main() -> None:
    asyncio.run(_run(_build_parser().parse_args()))


if __name__ == "__main__":
    main()
