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
DEFAULT_URL = "https://www.youtube.com/shorts/ss-Y6DaE7EY"
DEFAULT_OUT_DIR = REPO_ROOT / "temp" / "reference_planning_smoke"


def _ensure_repo_on_path() -> None:
    os.chdir(REPO_ROOT)
    python_bin_dir = str(Path(sys.executable).resolve().parent)
    current_path = os.environ.get("PATH", "")
    if python_bin_dir and python_bin_dir not in current_path.split(os.pathsep):
        os.environ["PATH"] = os.pathsep.join([python_bin_dir, current_path]) if current_path else python_bin_dir
    repo_root = str(REPO_ROOT)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)


def _json_default(value: Any) -> str:
    return str(value)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default), encoding="utf-8")


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _compact_text(value: Any, *, limit: int = 220) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return f"{text[:limit].rstrip()}..."


def _elapsed_ms(started_at: float) -> int:
    return int((time.perf_counter() - started_at) * 1000)


def _non_empty_text(value: Any) -> str:
    return str(value or "").strip()


def _non_empty_list(*values: Any) -> list[str]:
    result: list[str] = []
    for value in values:
        text = _non_empty_text(value)
        if text:
            result.append(text)
    return result


def _infer_platform_type(url: str) -> str:
    lowered = str(url or "").lower()
    if "instagram.com" in lowered:
        return "INSTAGRAM"
    if "tiktok.com" in lowered:
        return "TIKTOK"
    if "youtube.com" in lowered or "youtu.be" in lowered:
        return "YOUTUBE"
    return "UNKNOWN"


def _stage(label: str) -> float:
    print(f"\n[smoke] {label} 시작", flush=True)
    return time.perf_counter()


def _done(label: str, started_at: float) -> None:
    print(f"[smoke] {label} 완료 elapsed_ms={_elapsed_ms(started_at)}", flush=True)


def _benchmark_context(args: argparse.Namespace, run_id: str) -> dict[str, Any]:
    project_id = args.project_id or f"smoke-{run_id}"
    benchmark_submission_id = args.benchmark_submission_id or f"benchmark-{run_id}"
    return {
        "projectId": project_id,
        "benchmarkSubmissionId": benchmark_submission_id,
        "sourceUrl": args.url,
        "normalizedSourceUrl": args.url,
        "platformType": _infer_platform_type(args.url),
    }


def _product_fact_sheet(args: argparse.Namespace) -> dict[str, Any]:
    core_benefits = _non_empty_list(args.core_message, args.key_features, args.differentiator)
    proof_points = _non_empty_list(args.proof_source)
    return {
        "product_name": args.product_name,
        "core_problem": args.hook_point,
        "core_benefits": core_benefits or ["사용자 답변을 통해 구체화 필요"],
        "target_customer": args.target_customer,
        "cta_goal": args.cta_goal,
        "one_line_intro": args.core_message,
        "proof_points": proof_points,
        "target_duration_sec": args.duration_sec,
    }


def _base_planning_context(
    *,
    args: argparse.Namespace,
    run_id: str,
    benchmark_result: dict[str, Any],
    messages: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    analysis_raw_payload = dict(benchmark_result.get("analysisRawPayload") or {})
    return {
        "projectId": args.project_id or f"smoke-{run_id}",
        "planningSessionId": args.planning_session_id or f"planning-{run_id}",
        "category": "PRODUCT_PROMOTION",
        "currentStep": "PLANNING",
        "productFactSheet": _product_fact_sheet(args),
        "benchmarkProfile": dict(benchmark_result.get("benchmarkProfile") or {}),
        "benchmarkDna": dict(benchmark_result.get("benchmarkDna") or {}),
        "benchmarkRiskReport": dict(benchmark_result.get("benchmarkRiskReport") or {}),
        "analysisRawPayload": analysis_raw_payload,
        "intakeContext": {
            "category": "PRODUCT_PROMOTION",
            "raw_input_summary": args.intake_summary,
        },
        "messages": list(messages or []),
    }


def _slot_answer(
    *,
    slot: str,
    question_id: str,
    title: str,
    answer: str,
    selected_option_id: str = "",
    field_values: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "answer_source": "planning_pt1",
        "slot_key": slot,
        "question_id": question_id,
        "question_title": title,
        "raw_answer": answer,
        "selected_option_id": selected_option_id,
    }
    if field_values:
        payload["field_values"] = field_values
    return {
        "role": "user",
        "message_type": "slot_answer",
        "content": answer,
        "payload": payload,
    }


def _default_pt1_answer_messages(args: argparse.Namespace) -> list[dict[str, Any]]:
    product_answer = (
        f"상품명 / 모델명: {args.product_name} / "
        f"핵심 기능: {args.key_features} / "
        f"타겟 고객: {args.target_customer} / "
        f"경쟁 제품 대비 차별점: {args.differentiator}"
    )
    return [
        _slot_answer(
            slot="core_subject",
            question_id="q_core_subject",
            title="홍보할 상품 구체화",
            answer=product_answer,
            field_values={
                "product_name": args.product_name,
                "key_features": args.key_features,
                "target_customer": args.target_customer,
                "differentiator": args.differentiator,
            },
        ),
        _slot_answer(
            slot="hook_point",
            question_id="q_hook_point",
            title="후킹 소재",
            answer=args.hook_point,
        ),
        _slot_answer(
            slot="story_direction",
            question_id="q_story_direction",
            title="스토리 구조",
            answer=args.story_direction,
            selected_option_id="b",
        ),
        _slot_answer(
            slot="core_message",
            question_id="q_core_message",
            title="핵심 메시지",
            answer=args.core_message,
            selected_option_id="custom",
        ),
        _slot_answer(
            slot="target_reaction",
            question_id="q_target_reaction",
            title="원하는 시청자 반응",
            answer=args.target_reaction,
            selected_option_id="a",
        ),
        _slot_answer(
            slot="cta_goal",
            question_id="q_cta_goal",
            title="마지막 행동 유도",
            answer=args.cta_goal,
            selected_option_id="d",
        ),
    ]


def _planning_workspace_entered(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "role": "user",
        "message_type": "planning_workspace_entered",
        "content": (
            "AI 기획 pt.1 질문 답변을 마치고 pt.2 대화 단계로 진입합니다.\n"
            "answered_count=6\n"
            "이전 slot_answer payload들을 기준으로 다음 대화와 최종 기획안 생성을 이어가 주세요."
        ),
        "payload": {
            "event_type": "planning_workspace_entered",
            "answer_source": "planning_pt1",
            "planning_session_id": args.planning_session_id or "",
        },
    }


def _print_benchmark_summary(result: dict[str, Any]) -> None:
    raw = dict(result.get("analysisRawPayload") or {})
    breakdown = dict(raw.get("benchmark_breakdown") or {})
    print(
        "[smoke] benchmark summary "
        f"videoTypeGuess={result.get('videoTypeGuess')} "
        f"analysisVersion={result.get('analysisVersion')} "
        f"scene_count={len(list(breakdown.get('scenes') or []))} "
        f"raw_keys={len(raw.keys())}",
        flush=True,
    )


def _print_pt1_summary(result: dict[str, Any]) -> None:
    questions = list(result.get("clarifyingQuestions") or [])
    canonical = dict(result.get("canonicalSlotState") or {})
    print(
        "[smoke] pt1 summary "
        f"question_count={len(questions)} "
        f"required={canonical.get('required_slots')} "
        f"missing={canonical.get('missing_slots')} "
        f"blocking={canonical.get('blocking_slots')}",
        flush=True,
    )
    for index, question in enumerate(questions, start=1):
        print(
            "  "
            f"Q{index} slot={question.get('slotKey')} "
            f"title={question.get('title')} "
            f"question={_compact_text(question.get('question'), limit=160)}",
            flush=True,
        )


def _print_planning_summary(result: dict[str, Any]) -> None:
    print(
        "[smoke] planning summary "
        f"mode={result.get('planningMode')} "
        f"status={result.get('planningStatus')} "
        f"ready={result.get('readyForApproval')} "
        f"candidate_angles={len(list(result.get('candidateAngles') or []))} "
        f"questions={len(list(result.get('clarifyingQuestions') or []))}",
        flush=True,
    )


def _print_generation_summary(result: dict[str, Any]) -> None:
    guide = dict((result.get("guideContent") or {}).get("filming_guide") or {})
    scenes = list(guide.get("scenes") or [])
    print(
        "[smoke] generation summary "
        f"scene_count={len(scenes)} "
        f"script_chars={len(str(result.get('scriptContent') or ''))}",
        flush=True,
    )
    for index, scene in enumerate(scenes[:4], start=1):
        print(
            "  "
            f"Scene{index} role={scene.get('role') or scene.get('scene_role')} "
            f"subject={_compact_text(scene.get('subject'), limit=100)}",
            flush=True,
        )


async def _run(args: argparse.Namespace) -> None:
    _ensure_repo_on_path()

    from src.platform.benchmark.benchmark_runtime import build_benchmark_analysis_async
    from src.platform.generation.generation_runtime import render_generation_result, render_generation_result_async
    from src.platform.planning.pt1_question_engine import build_fast_pt1_question_result
    from src.platform.runtime_entrypoints import build_planning_detail_result_async, build_planning_result_async
    from src.utils.settings import settings

    run_id = args.run_id or uuid.uuid4().hex[:12]
    out_dir = Path(args.out_dir).expanduser().resolve() / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"[smoke] run_id={run_id}", flush=True)
    print(f"[smoke] out_dir={out_dir}", flush=True)

    benchmark_path = Path(args.benchmark_json).expanduser().resolve() if args.benchmark_json else out_dir / "01_benchmark.json"
    pt1_path = out_dir / "02_pt1_questions.json"
    detail_path = out_dir / "03_pt2_detail.json"
    finalize_path = out_dir / "04_planning_finalize.json"
    generation_path = out_dir / "05_generation.json"

    benchmark_result: dict[str, Any]
    if benchmark_path.exists() and args.reuse_benchmark:
        benchmark_result = _read_json(benchmark_path)
        print(f"[smoke] benchmark 재사용 path={benchmark_path}", flush=True)
        _print_benchmark_summary(benchmark_result)
    else:
        if args.phase in {"pt1", "detail", "finalize", "generation"} and args.benchmark_json:
            benchmark_result = _read_json(benchmark_path)
            print(f"[smoke] benchmark 로드 path={benchmark_path}", flush=True)
        else:
            started_at = _stage("benchmark")
            benchmark_result = await build_benchmark_analysis_async(_benchmark_context(args, run_id))
            _done("benchmark", started_at)
            _write_json(benchmark_path, benchmark_result)
            _print_benchmark_summary(benchmark_result)

    if args.phase == "benchmark":
        return

    pt1_context = _base_planning_context(args=args, run_id=run_id, benchmark_result=benchmark_result)
    started_at = _stage("pt1")
    pt1_result = await build_fast_pt1_question_result(
        pt1_context,
        allow_llm=not args.no_llm,
        allow_text_classification=not args.no_llm,
    )
    _done("pt1", started_at)
    _write_json(pt1_path, pt1_result)
    _print_pt1_summary(pt1_result)

    if args.phase == "pt1":
        return

    answered_messages = _default_pt1_answer_messages(args)
    detail_context = _base_planning_context(
        args=args,
        run_id=run_id,
        benchmark_result=benchmark_result,
        messages=[*answered_messages, _planning_workspace_entered(args)],
    )
    started_at = _stage("pt2 detail-gap")
    detail_result = await build_planning_detail_result_async(detail_context, planning_mode="revise")
    _done("pt2 detail-gap", started_at)
    _write_json(detail_path, detail_result)
    _print_planning_summary(detail_result)

    if args.phase == "detail":
        return

    finalize_context = _base_planning_context(
        args=args,
        run_id=run_id,
        benchmark_result=benchmark_result,
        messages=answered_messages,
    )
    started_at = _stage("planning finalize")
    finalize_result = await build_planning_result_async(finalize_context, planning_mode="finalize", force_ready=True)
    _done("planning finalize", started_at)
    _write_json(finalize_path, finalize_result)
    _print_planning_summary(finalize_result)

    if args.phase == "finalize":
        return

    generation_context = {
        **finalize_context,
        "projectBrief": dict(finalize_result.get("projectBrief") or {}),
        "adaptationRules": dict(finalize_result.get("adaptationRules") or {}),
        "riskReport": dict(finalize_result.get("riskReport") or {}),
        "canonicalSlotState": dict(finalize_result.get("canonicalSlotState") or {}),
        "planningArtifacts": dict(finalize_result.get("planningArtifacts") or {}),
        "generationRequestId": args.generation_request_id or f"generation-{run_id}",
        "generationMode": args.generation_mode,
        "variantCount": args.variant_count,
    }
    started_at = _stage("generation")
    if args.llm_generation_guide:
        previous_generation_llm_guide_enabled = settings.generation_llm_guide_enabled
        settings.generation_llm_guide_enabled = True
        try:
            generation_result = await render_generation_result_async(generation_context)
        finally:
            settings.generation_llm_guide_enabled = previous_generation_llm_guide_enabled
    else:
        generation_result = render_generation_result(generation_context)
    _done("generation", started_at)
    _write_json(generation_path, generation_result)
    _print_generation_summary(generation_result)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run a local reference-driven planning smoke test without Temporal.",
    )
    parser.add_argument("--url", default=DEFAULT_URL, help="Reference YouTube URL.")
    parser.add_argument(
        "--phase",
        choices=["benchmark", "pt1", "detail", "finalize", "generation", "full"],
        default="full",
        help="Pipeline phase to run. full runs every phase.",
    )
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR), help="Directory for JSON artifacts.")
    parser.add_argument("--run-id", default="", help="Stable run id for output directory.")
    parser.add_argument("--benchmark-json", default="", help="Existing benchmark JSON to reuse/load.")
    parser.add_argument("--reuse-benchmark", action="store_true", help="Reuse output benchmark JSON if it exists.")
    parser.add_argument("--no-llm", action="store_true", help="Disable PT1 LLM calls. Useful only for failure-path checks.")
    parser.add_argument("--project-id", default="", help="Override projectId.")
    parser.add_argument("--benchmark-submission-id", default="", help="Override benchmarkSubmissionId.")
    parser.add_argument("--planning-session-id", default="", help="Override planningSessionId.")
    parser.add_argument("--generation-request-id", default="", help="Override generationRequestId.")
    parser.add_argument("--product-name", default="불닭볶음면", help="Product name for default PT1 answers.")
    parser.add_argument("--key-features", default="매운 볶음면, 간편 조리, 다양한 조합 레시피", help="Product key features.")
    parser.add_argument("--target-customer", default="매번 같은 불닭 조합이 지겨운 숏폼 시청자", help="Target customer.")
    parser.add_argument("--differentiator", default="계란과 냉면육수 조합으로 시원하고 자극적인 여름 레시피를 만들 수 있음")
    parser.add_argument("--hook-point", default="불닭, 계란, 냉면육수를 섞으면 완전히 다른 여름 레시피가 된다")
    parser.add_argument("--story-direction", default="문제 제기 후 해결")
    parser.add_argument("--core-message", default="불닭을 새로운 조합으로 즐기는 저장 가치 있는 여름 레시피")
    parser.add_argument("--target-reaction", default="저장하고 따라 해보고 싶다는 반응")
    parser.add_argument("--cta-goal", default="저장/공유 유도")
    parser.add_argument("--proof-source", default="완성 비주얼, 조리 과정, 실제 먹는 반응")
    parser.add_argument("--intake-summary", default="유튜브 레퍼런스 기반 상품홍보형 숏폼 기획 테스트")
    parser.add_argument("--duration-sec", type=int, default=60)
    parser.add_argument("--generation-mode", default="single")
    parser.add_argument("--variant-count", type=int, default=1)
    parser.add_argument(
        "--llm-generation-guide",
        action="store_true",
        help="Use the async generation path with the Gemini LLM filming guide enabled.",
    )
    return parser


def main() -> None:
    args = _build_parser().parse_args()
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
