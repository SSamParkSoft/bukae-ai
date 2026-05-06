#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT_DIR = REPO_ROOT / "temp" / "generation_prompt_exports"
PROMPT_NAME = "generation_filming_guide_prompt"


def _ensure_repo_on_path() -> None:
    os.chdir(REPO_ROOT)
    repo_root = str(REPO_ROOT)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _json_size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str))


def _top_level_size_report(value: dict[str, Any]) -> list[dict[str, Any]]:
    total = max(1, _json_size(value))
    rows: list[dict[str, Any]] = []
    for key, item in value.items():
        chars = _json_size(item)
        rows.append(
            {
                "key": key,
                "json_chars": chars,
                "percent_of_context_dump": round(chars / total * 100, 2),
                "type": type(item).__name__,
            }
        )
    return sorted(rows, key=lambda row: int(row["json_chars"]), reverse=True)


def _prompt_size_report(*, prompt: str, system_instruction: str, schema: dict[str, Any], context_dump: dict[str, Any]) -> dict[str, Any]:
    context_chars = _json_size(context_dump)
    return {
        "system_instruction_chars": len(system_instruction),
        "formatted_prompt_chars": len(prompt),
        "response_schema_json_chars": _json_size(schema),
        "generation_context_dump_json_chars": context_chars,
        "rough_prompt_token_estimate_chars_div_2_4": round(len(prompt) / 2.4),
        "rough_schema_token_estimate_chars_div_2_4": round(_json_size(schema) / 2.4),
        "largest_generation_context_sections": _top_level_size_report(context_dump)[:20],
    }


def _context_from_smoke_dir(smoke_dir: Path, *, generation_mode: str, variant_count: int) -> dict[str, Any]:
    benchmark = _read_json(smoke_dir / "01_benchmark.json")
    finalize = _read_json(smoke_dir / "04_planning_finalize.json")
    return {
        "projectId": finalize.get("projectId") or benchmark.get("projectId") or smoke_dir.name,
        "planningSessionId": finalize.get("planningSessionId") or f"planning-{smoke_dir.name}",
        "category": finalize.get("category") or "PRODUCT_PROMOTION",
        "currentStep": "GENERATION",
        "benchmarkProfile": dict(benchmark.get("benchmarkProfile") or {}),
        "benchmarkDna": dict(benchmark.get("benchmarkDna") or {}),
        "benchmarkRiskReport": dict(benchmark.get("benchmarkRiskReport") or {}),
        "analysisRawPayload": dict(benchmark.get("analysisRawPayload") or {}),
        "productFactSheet": dict(finalize.get("productFactSheet") or {}),
        "projectBrief": dict(finalize.get("projectBrief") or {}),
        "adaptationRules": dict(finalize.get("adaptationRules") or {}),
        "riskReport": dict(finalize.get("riskReport") or {}),
        "canonicalSlotState": dict(finalize.get("canonicalSlotState") or {}),
        "planningArtifacts": dict(finalize.get("planningArtifacts") or {}),
        "generationRequestId": f"generation-{smoke_dir.name}",
        "generationMode": generation_mode,
        "variantCount": variant_count,
    }


def _build_export_payload(context: dict[str, Any]) -> dict[str, Any]:
    from src.agent.llm_client import llm_client
    from src.platform.generation.generation_filming_guide import build_filming_guide
    from src.platform.generation.generation_llm_guide import (
        _build_generation_context_dump,
        _json_dump,
        _response_schema,
    )
    from src.platform.generation.generation_runtime import _build_generation_render_parts
    from src.utils.settings import settings

    started_at = time.perf_counter()
    parts = _build_generation_render_parts(context)
    seed_guide = build_filming_guide(
        context=context,
        validation_context=parts["validation_context"],
        strategy_context=parts["strategy_context"],
        benchmark_breakdown=parts["benchmark_breakdown"],
    )
    generation_context_dump = _build_generation_context_dump(
        context=context,
        validation_context=parts["validation_context"],
        strategy_context=parts["strategy_context"],
        benchmark_breakdown=parts["benchmark_breakdown"],
        seed_guide=seed_guide,
    )
    prompt_data = llm_client.load_prompt(PROMPT_NAME)
    system_instruction = str(prompt_data.get("system_instruction", ""))
    prompt_template = str(prompt_data.get("prompt_template", ""))
    formatted_prompt = prompt_template.format(generation_context_dump=_json_dump(generation_context_dump))
    schema = _response_schema()
    elapsed_ms = round((time.perf_counter() - started_at) * 1000, 2)
    return {
        "metadata": {
            "export_version": "2026.05.generation-prompt-payload.v1",
            "prompt_name": PROMPT_NAME,
            "model_name": settings.generation_guide_model_name,
            "route": "quality",
            "temperature": 0.28,
            "elapsed_ms_to_build_export": elapsed_ms,
            "note": "This file captures the payload prepared immediately before generate_json_structured_async. It does not call Gemini.",
        },
        "size_report": _prompt_size_report(
            prompt=formatted_prompt,
            system_instruction=system_instruction,
            schema=schema,
            context_dump=generation_context_dump,
        ),
        "llm_request_payload": {
            "system_instruction": system_instruction,
            "prompt": formatted_prompt,
            "schema": schema,
            "route": "quality",
            "model_name": settings.generation_guide_model_name,
            "temperature": 0.28,
            "prompt_name": PROMPT_NAME,
        },
        "generation_context_dump": generation_context_dump,
        "seed_guide": seed_guide,
        "render_parts": {
            "validation_context": parts["validation_context"],
            "benchmark_breakdown": parts["benchmark_breakdown"],
            "strategy_context": parts["strategy_context"],
        },
        "source_generation_context": context,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Export the exact generation_filming_guide_prompt payload without calling Gemini.",
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--context-json", default="", help="Full fetchGenerationContext-style JSON path.")
    source.add_argument("--smoke-dir", default="", help="Smoke output directory containing 01_benchmark.json and 04_planning_finalize.json.")
    parser.add_argument("--out", default="", help="Output JSON path. Defaults to temp/generation_prompt_exports/<source>.json.")
    parser.add_argument("--generation-mode", default="single")
    parser.add_argument("--variant-count", type=int, default=1)
    return parser


def main() -> None:
    _ensure_repo_on_path()
    args = _build_parser().parse_args()
    if args.context_json:
        source_path = Path(args.context_json).expanduser().resolve()
        context = _read_json(source_path)
        default_name = f"{source_path.stem}_generation_prompt_payload.json"
    else:
        source_path = Path(args.smoke_dir).expanduser().resolve()
        context = _context_from_smoke_dir(
            source_path,
            generation_mode=args.generation_mode,
            variant_count=args.variant_count,
        )
        default_name = f"{source_path.name}_generation_prompt_payload.json"

    payload = _build_export_payload(context)
    out_path = Path(args.out).expanduser().resolve() if args.out else DEFAULT_OUT_DIR / default_name
    _write_json(out_path, payload)
    size = payload["size_report"]
    print(f"[export] wrote {out_path}")
    print(
        "[export] size "
        f"prompt_chars={size['formatted_prompt_chars']} "
        f"context_dump_chars={size['generation_context_dump_json_chars']} "
        f"schema_chars={size['response_schema_json_chars']}"
    )
    print("[export] largest sections")
    for row in size["largest_generation_context_sections"][:8]:
        print(f"  {row['key']}: {row['json_chars']} chars ({row['percent_of_context_dump']}%)")


if __name__ == "__main__":
    main()
