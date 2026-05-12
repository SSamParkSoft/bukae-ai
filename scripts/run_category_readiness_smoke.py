#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT_DIR = REPO_ROOT / "temp" / "category_readiness_smoke"
HIGH_RISK_CATEGORIES = ("SELF_NARRATIVE", "CHALLENGE_MEME", "TUTORIAL")
ALL_CATEGORIES = (
    "PRODUCT_PROMOTION",
    "INFORMATION",
    "REVIEW",
    "TUTORIAL",
    "VLOG",
    "SELF_NARRATIVE",
    "CHALLENGE_MEME",
    "INTERVIEW_TALK",
)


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


def _elapsed_ms(started_at: float) -> int:
    return int((time.perf_counter() - started_at) * 1000)


def _category_example(category: str) -> dict[str, Any]:
    examples: dict[str, dict[str, Any]] = {
        "PRODUCT_PROMOTION": {
            "core_subject": "여름용 매운 볶음면 조합",
            "target_audience": "저장할 만한 간편 레시피를 찾는 20대 숏폼 시청자",
            "viewer_problem": "늘 같은 방식으로 먹어 새로움이 부족하다",
            "main_benefit": "차갑고 매운 조합으로 익숙한 제품을 새롭게 즐긴다",
            "benchmark_transfer_intent": "레퍼런스처럼 첫 장면에 완성 비주얼을 보여준다",
        },
        "INFORMATION": {
            "core_subject": "퇴사 후 실업급여 신청 전 확인해야 할 기준",
            "target_audience": "권고사직 직후 절차가 헷갈리는 직장인",
            "viewer_problem": "자격 조건과 준비 서류를 어디서부터 확인해야 할지 모른다",
            "main_benefit": "신청 전에 놓치기 쉬운 기준을 3단계로 정리한다",
            "benchmark_transfer_intent": "레퍼런스의 저장형 체크리스트 구조를 적용한다",
        },
        "REVIEW": {
            "core_subject": "한 달 사용한 휴대용 미니 프린터 후기",
            "target_audience": "공부 기록과 다이어리 꾸미기에 관심 있는 대학생",
            "viewer_problem": "가격 대비 실제 활용도가 충분한지 판단하기 어렵다",
            "main_benefit": "장점과 아쉬운 점을 실제 사용 맥락으로 비교한다",
            "benchmark_transfer_intent": "레퍼런스의 사용 전후 비교와 결론 선공개를 활용한다",
        },
        "TUTORIAL": {
            "core_subject": "스마트폰으로 음식 사진 밝게 보정하는 방법",
            "target_audience": "카페 사진을 더 깔끔하게 올리고 싶은 초보자",
            "viewer_problem": "사진이 어둡고 색이 탁해 맛있어 보이지 않는다",
            "main_benefit": "기본 앱만으로 밝기와 색감을 빠르게 정리한다",
            "benchmark_transfer_intent": "레퍼런스의 완성본 선공개 후 단계 분해를 적용한다",
        },
        "VLOG": {
            "core_subject": "면접 전날부터 당일까지의 하루 기록",
            "target_audience": "중요한 일정을 앞두고 긴장하는 취준생",
            "viewer_problem": "준비 과정의 불안과 루틴을 현실적으로 보고 싶다",
            "main_benefit": "긴장과 정돈이 함께 느껴지는 하루 흐름을 보여준다",
            "benchmark_transfer_intent": "레퍼런스의 감정 변화 중심 장면 배열을 적용한다",
        },
        "SELF_NARRATIVE": {
            "core_subject": "권고사직 이후 다시 일상을 회복한 개인 경험",
            "target_audience": "갑작스러운 커리어 단절로 불안한 2030 직장인",
            "viewer_problem": "실패처럼 느껴지는 사건을 어떻게 받아들여야 할지 모르겠다",
            "main_benefit": "무너진 순간에서 다시 선택권을 찾는 전환을 보여준다",
            "benchmark_transfer_intent": "레퍼런스의 변화 전후 대비와 마지막 메시지 구조를 적용한다",
        },
        "CHALLENGE_MEME": {
            "core_subject": "아침 10분 정리 챌린지",
            "target_audience": "짧고 따라 하기 쉬운 생활 챌린지를 좋아하는 시청자",
            "viewer_problem": "정리를 해야 한다는 생각은 있지만 시작 장벽이 높다",
            "main_benefit": "10분 안에 눈에 보이는 변화를 만들어 참여 욕구를 높인다",
            "benchmark_transfer_intent": "레퍼런스의 반복 동작과 반전 결과 공개 방식을 활용한다",
        },
        "INTERVIEW_TALK": {
            "core_subject": "신입 디자이너가 말하는 첫 프로젝트 회고",
            "target_audience": "실무 적응 과정이 궁금한 예비 디자이너",
            "viewer_problem": "실무에서 실제로 어떤 부분이 어려운지 알기 어렵다",
            "main_benefit": "한 질문에 한 인사이트가 남는 대화 흐름을 만든다",
            "benchmark_transfer_intent": "레퍼런스의 핵심 발언 자막화와 질문 전환 리듬을 적용한다",
        },
    }
    payload = dict(examples[category])
    payload["proof_source"] = ""
    payload["cta_goal"] = ""
    payload["production_constraints"] = ""
    return payload


def _slot_status(filled_slots: dict[str, Any]) -> dict[str, Any]:
    return {
        slot: {
            "filled": bool(str(value or "").strip()),
            "source": "smoke_fixture",
        }
        for slot, value in filled_slots.items()
    }


def _context_summary(category: str) -> dict[str, Any]:
    return {
        "category": category,
        "reference_success_structure": "초반에 판단 기준을 제시하고 실제 장면으로 납득을 만든 뒤 저장/참여 이유를 남긴다",
        "user_subject": _category_example(category).get("core_subject"),
        "benchmark_profile": {
            "hook": "결과를 먼저 보여주고 왜 봐야 하는지 빠르게 설명한다",
            "structure": "문제 또는 기대감을 만든 뒤 장면 근거로 이어간다",
            "cta": "시청자가 바로 저장하거나 따라 할 이유를 남긴다",
        },
    }


def _assert_smoke_contract(category: str, result: dict[str, Any]) -> None:
    planning = dict(result.get("planning_readiness") or {})
    slots = dict(result.get("slot_readiness") or {})
    action = str(planning.get("next_action") or "")
    if action not in {"ask_one", "blocked", "proceed"}:
        raise AssertionError(f"{category}: invalid next_action={action}")
    if action == "proceed":
        raise AssertionError(f"{category}: smoke fixture should require one follow-up question")
    question = dict(planning.get("next_question") or {})
    options = list(question.get("options") or [])
    text = str(question.get("question") or "")
    if "이 레퍼런스의 성공 구조는" not in text or "이걸" not in text:
        raise AssertionError(f"{category}: next_question does not use reference-to-user template")
    if question.get("response_type") != "single_select_with_custom":
        raise AssertionError(f"{category}: next_question must be single_select_with_custom")
    if question.get("allow_custom") is not True:
        raise AssertionError(f"{category}: next_question.allow_custom must be true")
    if len(options) < 3 or len(options) > 5:
        raise AssertionError(f"{category}: expected 3 to 5 options, got {len(options)}")
    if set(slots) != {
        "core_subject",
        "target_audience",
        "viewer_problem",
        "main_benefit",
        "proof_source",
        "cta_goal",
        "benchmark_transfer_intent",
        "production_constraints",
    }:
        raise AssertionError(f"{category}: slot_readiness keys are incomplete")


async def _run_one(category: str, args: argparse.Namespace) -> dict[str, Any]:
    from src.platform.planning.slot_readiness import evaluate_product_promotion_readiness

    filled_slots = _category_example(category)
    started_at = time.perf_counter()
    result = await evaluate_product_promotion_readiness(
        filled_slots,
        slot_status=_slot_status(filled_slots),
        context_summary=_context_summary(category),
        raw_category=category,
        max_attempts=args.max_attempts,
    )
    elapsed_ms = _elapsed_ms(started_at)
    _assert_smoke_contract(category, result)
    planning = dict(result.get("planning_readiness") or {})
    question = dict(planning.get("next_question") or {})
    print(
        "[category-smoke] "
        f"{category} PASS elapsed_ms={elapsed_ms} "
        f"action={planning.get('next_action')} "
        f"level={planning.get('level')} "
        f"question_slot={question.get('slot')}",
        flush=True,
    )
    return {
        "category": category,
        "elapsed_ms": elapsed_ms,
        "filled_slots": filled_slots,
        "result": result,
    }


async def _run(args: argparse.Namespace) -> None:
    _ensure_repo_on_path()
    categories = _resolve_categories(args.categories)
    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"[category-smoke] categories={','.join(categories)}", flush=True)
    print(f"[category-smoke] out_dir={out_dir}", flush=True)

    report: dict[str, Any] = {
        "categories": categories,
        "results": [],
        "passed": False,
    }
    for category in categories:
        result = await _run_one(category, args)
        report["results"].append(result)
        _write_json(out_dir / f"{category.lower()}.json", result)
    report["passed"] = True
    _write_json(out_dir / "report.json", report)
    print(f"[category-smoke] PASS report={out_dir / 'report.json'}", flush=True)


def _resolve_categories(raw_values: list[str]) -> list[str]:
    if not raw_values or raw_values == ["high-risk"]:
        return list(HIGH_RISK_CATEGORIES)
    if raw_values == ["all"]:
        return list(ALL_CATEGORIES)
    categories = [value.strip().upper().replace("-", "_") for value in raw_values if value.strip()]
    invalid = sorted(set(categories) - set(ALL_CATEGORIES))
    if invalid:
        raise SystemExit(f"Unknown categories: {', '.join(invalid)}")
    return categories


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run live LLM readiness smoke tests for category-specific PT1 prompts.")
    parser.add_argument(
        "--categories",
        nargs="*",
        default=["high-risk"],
        help="Use high-risk, all, or explicit category names. Default: high-risk.",
    )
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--max-attempts", type=int, default=2)
    return parser


def main() -> None:
    args = _build_parser().parse_args()
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
