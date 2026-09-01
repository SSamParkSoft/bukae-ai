"""Bounded LLM orchestration for the closed Common reference-analysis result.

This module deliberately does not infer relationships from strings in Python.
It supplies completed V3 evidence to the model, then delegates all semantic
abstraction, transfer and quality selection to the model.  The contracts
module remains the authority for structural/linkage validation.
"""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

from src.agent.llm_client import llm_client
from src.platform.reference_intelligence.contracts import (
    ReferenceIntelligenceContractError,
    build_common_reference_result,
)


_CANDIDATE_COUNT_MIN = 6
_CANDIDATE_COUNT_MAX = 8
_NORMAL_INSIGHT_COUNT = 4


def _evidence_ref_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "referenceAnalysisId": {"type": "string"},
            "frameworkStageId": {"type": "string"},
            "startSec": {"type": "number"},
            "endSec": {"type": "number"},
            "observationSha256": {"type": "string"},
        },
        "required": ["referenceAnalysisId", "frameworkStageId", "startSec", "endSec", "observationSha256"],
    }


def _evidence_schema(*, structural_role: bool = False) -> dict[str, Any]:
    properties: dict[str, Any] = {
        "evidenceRef": _evidence_ref_schema(),
        "observation": {"type": "string"},
    }
    required = ["evidenceRef", "observation"]
    if structural_role:
        properties["structuralRole"] = {"type": "string"}
        required.append("structuralRole")
    return {"type": "object", "additionalProperties": False, "properties": properties, "required": required}


def _insight_schema(*, include_external_evidence: bool) -> dict[str, Any]:
    properties: dict[str, Any] = {
        "title": {"type": "string"},
        "concept": {"type": "string"},
        "abstraction": {"type": "string"},
        "transfer": {"type": "string"},
        "creativeRecombination": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "intent": {"type": "string"},
                "elements": {"type": "array", "items": _evidence_schema(structural_role=True)},
                "expectedEffect": {"type": "string"},
            },
            "required": ["intent", "elements", "expectedEffect"],
        },
        "evidence": {"type": "array", "items": _evidence_schema()},
    }
    if include_external_evidence:
        properties["externalEvidence"] = {
            "type": "array",
            "nullable": True,
            "items": {
                "type": "object",
                "additionalProperties": False, "properties": {
                    "claim": {"type": "string"},
                    "sourceTitle": {"type": "string"},
                    "publisher": {"type": "string"},
                    "url": {"type": "string"},
                    "grounding": {
                        "type": "object", "additionalProperties": False,
                        "properties": {
                            "evidenceRefs": {"type": "array", "items": _evidence_ref_schema()},
                            "supportingExcerpt": {"type": "string"},
                        },
                        "required": ["evidenceRefs", "supportingExcerpt"],
                    },
                },
                "required": ["claim", "sourceTitle", "publisher", "url", "grounding"],
            },
        }
    return {"type": "object", "additionalProperties": False, "properties": properties, "required": ["title", "concept", "abstraction", "creativeRecombination", "transfer", "evidence"]}


_CANDIDATE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "candidates": {"type": "array", "items": _insight_schema(include_external_evidence=False)},
        "researchRequest": {"type": "string", "nullable": True},
    },
    "required": ["candidates", "researchRequest"],
}

_SELECTION_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"insights": {"type": "array", "items": _insight_schema(include_external_evidence=True)}},
    "required": ["insights"],
}

_RESEARCH_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "externalEvidence": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False, "properties": {
                    "claim": {"type": "string"},
                    "sourceTitle": {"type": "string"},
                    "publisher": {"type": "string"},
                    "url": {"type": "string"},
                },
                "required": ["claim", "sourceTitle", "publisher", "url"],
            },
        },
    },
    "required": ["externalEvidence"],
}


def _compact_completed_inputs(individual_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pass only persisted V3 semantics and time evidence, never media paths."""
    compact: list[dict[str, Any]] = []
    for envelope in individual_results:
        result = envelope.get("result")
        if not isinstance(result, dict):
            raise ReferenceIntelligenceContractError("Common synthesis requires completed V3 result objects")
        stages = result.get("frameworkStages")
        if not isinstance(stages, list):
            raise ReferenceIntelligenceContractError("Common synthesis requires V3 frameworkStages")
        compact.append({
            "referenceAnalysisId": envelope.get("referenceAnalysisId"),
            "sourceId": envelope.get("sourceId"),
            "videoSummary": result.get("videoSummary"),
            "transcriptSegments": result.get("transcriptSegments"),
            "scenes": result.get("scenes"),
            "frameworkStages": [
                {
                    "id": stage.get("id"),
                    "name": stage.get("name"),
                    "role": stage.get("role"),
                    "contentSummary": stage.get("contentSummary"),
                    "integratedInterpretation": stage.get("integratedInterpretation"),
                    "videoEvidence": stage.get("videoEvidence"),
                }
                for stage in stages
            ],
        })
    return compact


def _prompt_context(individual_results: list[dict[str, Any]]) -> str:
    return json.dumps(_compact_completed_inputs(individual_results), ensure_ascii=False, separators=(",", ":"))


def _omit_unverified_external_evidence(
    selection: Any,
    grounded_evidence: set[tuple[str, str, str, str]] | None,
) -> Any:
    """Omit, rather than invent or persist, a citation not returned by grounding."""
    if not isinstance(selection, dict) or not isinstance(selection.get("insights"), list):
        return selection
    normalized = {**selection, "insights": []}
    for insight in selection["insights"]:
        if not isinstance(insight, dict):
            normalized["insights"].append(insight)
            continue
        copied = dict(insight)
        evidence = copied.get("externalEvidence")
        if isinstance(evidence, list):
            allowed = []
            for item in evidence:
                if not isinstance(item, dict):
                    continue
                identity = tuple(str(item.get(key, "")).strip() for key in ("claim", "sourceTitle", "publisher", "url"))
                parsed = urlparse(identity[3])
                if (
                    grounded_evidence is not None
                    and all(identity)
                    and parsed.scheme == "https"
                    and bool(parsed.netloc)
                    and identity in grounded_evidence
                ):
                    allowed.append(item)
            if allowed:
                copied["externalEvidence"] = allowed
            else:
                copied.pop("externalEvidence", None)
        elif evidence is None:
            copied.pop("externalEvidence", None)
        normalized["insights"].append(copied)
    return normalized


async def synthesize_common_reference_insights(
    individual_results: list[dict[str, Any]],
    *,
    client: Any = llm_client,
) -> dict[str, Any]:
    """Generate candidates, optional grounded evidence, then select up to four cards.

    Candidate/selection failures are deliberately terminal.  Research is
    optional enrichment: any research exception is converted to no evidence.
    """
    context = _prompt_context(individual_results)
    candidate_response = await client.generate_json_structured_async(
        system_instruction="당신은 여러 영상 근거를 재사용 가능한 제작 인사이트로 통합하는 분석가입니다.",
        prompt=(
            "제출된 완료 V3 분석의 실제 videoEvidence, scenes, transcriptSegments, videoSummary와 frameworkStages의 integratedInterpretation을 함께 읽고 6~8개의 후보를 만드세요. "
            "각 후보는 구체 관찰을 일반화하고 다른 제작물에 전이 가능한 설명을 포함해야 합니다. "
            "외부 지식이 실제로 유용할 때만 researchRequest에 짧은 검색 필요성을 쓰고, 아니면 null로 두세요.\n"
            f"입력: {context}"
        ),
        schema=_CANDIDATE_SCHEMA,
        route="quality",
        prompt_name="reference_common_candidates",
    )
    candidates = candidate_response.get("candidates") if isinstance(candidate_response, dict) else None
    if not isinstance(candidates, list) or not _CANDIDATE_COUNT_MIN <= len(candidates) <= _CANDIDATE_COUNT_MAX:
        raise ReferenceIntelligenceContractError("Common candidate generation must return 6 to 8 candidates")

    grounded_evidence: set[tuple[str, str, str, str]] | None = None
    research_request = candidate_response.get("researchRequest")
    if isinstance(research_request, str) and research_request.strip():
        try:
            research_response = await client.generate_grounded_json_structured_async(
                system_instruction="신뢰 가능한 공개 출처만 사용해 짧은 외부 근거를 수집하세요.",
                prompt=f"필요한 외부 조사: {research_request.strip()}",
                schema=_RESEARCH_SCHEMA,
                route="quality",
                prompt_name="reference_common_research",
            )
            evidence_items = research_response.get("externalEvidence") if isinstance(research_response, dict) else None
            if isinstance(evidence_items, list):
                grounded_evidence = set()
                for item in evidence_items:
                    if not isinstance(item, dict):
                        continue
                    identity = tuple(str(item.get(key, "")).strip() for key in ("claim", "sourceTitle", "publisher", "url"))
                    parsed = urlparse(identity[3])
                    if all(identity) and parsed.scheme == "https" and parsed.netloc:
                        grounded_evidence.add(identity)
        except Exception:
            # Research does not make a structurally valid Common analysis fail.
            grounded_evidence = None

    selection_prompt = (
        "후보 중 서로 중복되지 않는 고품질 인사이트를 정상적으로 4개 선택하세요. "
            "제출된 evidenceRef 이외의 근거는 만들지 말고, 각 인사이트에 2개 이상의 실제 evidence와 의도적 creativeRecombination을 넣으세요. 외부 근거는 제공된 groundedEvidence와 정확히 같은 항목만 넣으세요.\n"
        f"후보: {json.dumps(candidates, ensure_ascii=False, separators=(',', ':'))}\n"
        f"groundedEvidence: {json.dumps([dict(zip(('claim','sourceTitle','publisher','url'), item)) for item in sorted(grounded_evidence or set())], ensure_ascii=False, separators=(',', ':'))}"
    )
    selection_response = await client.generate_json_structured_async(
        system_instruction="당신은 Common 분석의 품질 선별자입니다.",
        prompt=selection_prompt,
        schema=_SELECTION_SCHEMA,
        route="quality",
        prompt_name="reference_common_selection",
    )
    selection_response = _omit_unverified_external_evidence(selection_response, grounded_evidence)
    raw_result = {"schemaVersion": "reference-common.v3", "sourceIds": [item.get("sourceId") for item in individual_results], "insights": selection_response.get("insights") if isinstance(selection_response, dict) else None}
    try:
        result = build_common_reference_result(individual_results, raw_result, grounded_evidence=grounded_evidence)
    except ReferenceIntelligenceContractError:
        raise
    return result
