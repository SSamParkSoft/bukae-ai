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
    build_common_evidence_catalog,
    build_common_reference_result,
)


_CANDIDATE_COUNT_MIN = 6
_CANDIDATE_COUNT_MAX = 8
_NORMAL_INSIGHT_COUNT = 4


def _evidence_schema(evidence_ids: list[str], *, structural_role: bool = False) -> dict[str, Any]:
    properties: dict[str, Any] = {"evidenceId": {"type": "string", "enum": evidence_ids}}
    required = ["evidenceId"]
    if structural_role:
        properties["structuralRole"] = {"type": "string"}
        required.append("structuralRole")
    return {"type": "object", "properties": properties, "required": required}


def _insight_schema(evidence_ids: list[str], *, include_external_evidence: bool) -> dict[str, Any]:
    properties: dict[str, Any] = {
        "title": {"type": "string"},
        "concept": {"type": "string"},
        "abstraction": {"type": "string"},
        "transfer": {"type": "string"},
        "creativeRecombination": {
            "type": "object",
            "properties": {
                "intent": {"type": "string"},
                "elements": {
                    "type": "array",
                    "minItems": 2,
                    "items": _evidence_schema(evidence_ids, structural_role=True),
                },
                "expectedEffect": {"type": "string"},
            },
            "required": ["intent", "elements", "expectedEffect"],
        },
        "evidence": {
            "type": "array",
            "minItems": 2,
            "maxItems": 8,
            "items": _evidence_schema(evidence_ids),
        },
    }
    if include_external_evidence:
        properties["externalEvidence"] = {
            "type": "array",
            "nullable": True,
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string"},
                    "sourceTitle": {"type": "string"},
                    "publisher": {"type": "string"},
                    "url": {"type": "string"},
                    "grounding": {
                        "type": "object",
                        "properties": {
                            "evidenceIds": {
                                "type": "array",
                                "minItems": 1,
                                "maxItems": 4,
                                "items": {"type": "string", "enum": evidence_ids},
                            },
                            "supportingExcerpt": {"type": "string"},
                        },
                        "required": ["evidenceIds", "supportingExcerpt"],
                    },
                },
                "required": ["claim", "sourceTitle", "publisher", "url", "grounding"],
            },
        }
    return {"type": "object", "properties": properties, "required": ["title", "concept", "abstraction", "creativeRecombination", "transfer", "evidence"]}


def _candidate_schema(evidence_ids: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "candidates": {
                "type": "array",
                "minItems": _CANDIDATE_COUNT_MIN,
                "maxItems": _CANDIDATE_COUNT_MAX,
                "items": _insight_schema(evidence_ids, include_external_evidence=False),
            },
            "researchRequest": {"type": "string", "nullable": True},
        },
        "required": ["candidates", "researchRequest"],
    }


def _selection_schema(evidence_ids: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "insights": {
                "type": "array",
                "minItems": 3,
                "maxItems": _NORMAL_INSIGHT_COUNT,
                "items": _insight_schema(evidence_ids, include_external_evidence=True),
            },
        },
        "required": ["insights"],
    }

_RESEARCH_SCHEMA = {
    "type": "object",
    "properties": {
        "externalEvidence": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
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


def _compact_completed_inputs(
    individual_results: list[dict[str, Any]],
    evidence_catalog: dict[str, dict[str, Any]],
    source_aliases: dict[str, str],
) -> list[dict[str, Any]]:
    """Pass only persisted V3 semantics and time evidence, never media paths."""
    evidence_ids_by_stage: dict[tuple[str, str], list[str]] = {}
    for evidence_id, evidence in evidence_catalog.items():
        reference = evidence["evidenceRef"]
        evidence_ids_by_stage.setdefault(
            (reference["referenceAnalysisId"], reference["frameworkStageId"]), []
        ).append(evidence_id)
    compact: list[dict[str, Any]] = []
    for envelope in individual_results:
        result = envelope.get("result")
        if not isinstance(result, dict):
            raise ReferenceIntelligenceContractError("Common synthesis requires completed V3 result objects")
        stages = result.get("frameworkStages")
        if not isinstance(stages, list):
            raise ReferenceIntelligenceContractError("Common synthesis requires V3 frameworkStages")
        compact.append({
            "sourceAlias": source_aliases[str(envelope.get("referenceAnalysisId") or "")],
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
                    "evidenceIds": evidence_ids_by_stage.get(
                        (str(envelope.get("referenceAnalysisId") or ""), str(stage.get("id") or "")), []
                    ),
                }
                for stage in stages
            ],
        })
    return compact


def _source_aliases(individual_results: list[dict[str, Any]]) -> dict[str, str]:
    return {
        str(envelope.get("referenceAnalysisId") or ""): f"source-{index}"
        for index, envelope in enumerate(individual_results, start=1)
    }


def _grouped_evidence_catalog_prompt_values(
    evidence_catalog: dict[str, dict[str, Any]],
    source_aliases: dict[str, str],
) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, str]]] = {alias: [] for alias in source_aliases.values()}
    for evidence_id, evidence in evidence_catalog.items():
        analysis_id = evidence["evidenceRef"]["referenceAnalysisId"]
        alias = source_aliases.get(analysis_id)
        if alias is None:
            raise ReferenceIntelligenceContractError("Common evidence catalog must map to a submitted source alias")
        groups[alias].append({"evidenceId": evidence_id, "observation": evidence["observation"]})
    return [
        {
            "sourceAlias": alias,
            "allowedEvidenceIds": [item["evidenceId"] for item in evidence],
            "evidence": evidence,
        }
        for alias, evidence in groups.items()
    ]


def _prompt_context(
    individual_results: list[dict[str, Any]],
    evidence_catalog: dict[str, dict[str, Any]],
    source_aliases: dict[str, str],
    grouped_evidence_catalog: list[dict[str, Any]],
) -> str:
    return json.dumps(
        {
            "sources": _compact_completed_inputs(individual_results, evidence_catalog, source_aliases),
            "groupedEvidenceCatalog": grouped_evidence_catalog,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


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


def _require_model_dict(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ReferenceIntelligenceContractError(f"{field} must be an object")
    return value


def _resolve_evidence_id(value: Any, evidence_catalog: dict[str, dict[str, Any]], field: str) -> dict[str, Any]:
    if not isinstance(value, str) or not value:
        raise ReferenceIntelligenceContractError(f"{field} must contain a registered Common evidence ID")
    evidence = evidence_catalog.get(value)
    if evidence is None:
        raise ReferenceIntelligenceContractError(f"{field} references an unknown Common evidence ID")
    return evidence


def _validate_model_evidence(
    value: Any,
    evidence_catalog: dict[str, dict[str, Any]],
    field: str,
    *,
    structural_role: bool,
) -> None:
    item = _require_model_dict(value, field)
    expected_keys = {"evidenceId", "structuralRole"} if structural_role else {"evidenceId"}
    if set(item) != expected_keys:
        raise ReferenceIntelligenceContractError(f"{field} must use only Common evidence ID fields")
    _resolve_evidence_id(item.get("evidenceId"), evidence_catalog, f"{field}.evidenceId")
    if structural_role and (not isinstance(item.get("structuralRole"), str) or not item["structuralRole"].strip()):
        raise ReferenceIntelligenceContractError(f"{field}.structuralRole must be nonblank")


def _validate_model_insights(
    value: Any,
    evidence_catalog: dict[str, dict[str, Any]],
    *,
    include_external_evidence: bool,
) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise ReferenceIntelligenceContractError("Common model insights must be an array")
    base_keys = {"title", "concept", "abstraction", "creativeRecombination", "transfer", "evidence"}
    allowed_keys = base_keys | ({"externalEvidence"} if include_external_evidence else set())
    for insight_index, insight_value in enumerate(value):
        field = f"Common model insights[{insight_index}]"
        insight = _require_model_dict(insight_value, field)
        if not base_keys.issubset(insight) or not set(insight).issubset(allowed_keys):
            raise ReferenceIntelligenceContractError(f"{field} must use the Common intermediate insight fields")
        evidence = insight.get("evidence")
        if not isinstance(evidence, list):
            raise ReferenceIntelligenceContractError(f"{field}.evidence must be an array")
        for evidence_index, evidence_value in enumerate(evidence):
            _validate_model_evidence(
                evidence_value,
                evidence_catalog,
                f"{field}.evidence[{evidence_index}]",
                structural_role=False,
            )
        recombination = _require_model_dict(insight.get("creativeRecombination"), f"{field}.creativeRecombination")
        if set(recombination) != {"intent", "elements", "expectedEffect"} or not isinstance(recombination.get("elements"), list):
            raise ReferenceIntelligenceContractError(f"{field}.creativeRecombination must use Common intermediate fields")
        for element_index, element_value in enumerate(recombination["elements"]):
            _validate_model_evidence(
                element_value,
                evidence_catalog,
                f"{field}.creativeRecombination.elements[{element_index}]",
                structural_role=True,
            )
        if not include_external_evidence or "externalEvidence" not in insight or insight["externalEvidence"] is None:
            continue
        if not isinstance(insight["externalEvidence"], list):
            raise ReferenceIntelligenceContractError(f"{field}.externalEvidence must be an array or omitted")
        for external_index, external_value in enumerate(insight["externalEvidence"]):
            external = _require_model_dict(external_value, f"{field}.externalEvidence[{external_index}]")
            if set(external) != {"claim", "sourceTitle", "publisher", "url", "grounding"}:
                raise ReferenceIntelligenceContractError(f"{field}.externalEvidence[{external_index}] must use Common intermediate fields")
            grounding = _require_model_dict(external.get("grounding"), f"{field}.externalEvidence[{external_index}].grounding")
            if set(grounding) != {"evidenceIds", "supportingExcerpt"} or not isinstance(grounding.get("evidenceIds"), list):
                raise ReferenceIntelligenceContractError(f"{field}.externalEvidence[{external_index}].grounding must use Common evidence IDs")
            for evidence_index, evidence_id in enumerate(grounding["evidenceIds"]):
                _resolve_evidence_id(
                    evidence_id,
                    evidence_catalog,
                    f"{field}.externalEvidence[{external_index}].grounding.evidenceIds[{evidence_index}]",
                )
    return value


def _evidence_source_alias(
    evidence_id: str,
    evidence_catalog: dict[str, dict[str, Any]],
    source_aliases: dict[str, str],
) -> str:
    evidence = _resolve_evidence_id(evidence_id, evidence_catalog, "Common model evidenceId")
    return source_aliases[evidence["evidenceRef"]["referenceAnalysisId"]]


def _model_structure_violations(
    insights: list[dict[str, Any]],
    evidence_catalog: dict[str, dict[str, Any]],
    source_aliases: dict[str, str],
    *,
    selection: bool,
) -> list[str]:
    """Return model-controlled constraints before immutable canonical validation."""
    violations: list[str] = []
    if selection:
        if not 3 <= len(insights) <= _NORMAL_INSIGHT_COUNT:
            violations.append("insights must contain exactly 3 to 4 items")
        fingerprints: set[tuple[str, str]] = set()
    for index, insight in enumerate(insights):
        prefix = f"insights[{index}]"
        evidence = insight["evidence"]
        if not 2 <= len(evidence) <= 8:
            violations.append(f"{prefix}.evidence must contain 2 to 8 IDs")
        if len({_evidence_source_alias(item["evidenceId"], evidence_catalog, source_aliases) for item in evidence}) < 2:
            violations.append(f"{prefix}.evidence must span at least 2 source aliases")
        elements = insight["creativeRecombination"]["elements"]
        if len(elements) < 2:
            violations.append(f"{prefix}.creativeRecombination.elements must contain at least 2 IDs")
        if len({_evidence_source_alias(item["evidenceId"], evidence_catalog, source_aliases) for item in elements}) < 2:
            violations.append(f"{prefix}.creativeRecombination.elements must span at least 2 source aliases")
        if not selection:
            continue
        title = insight.get("title")
        concept = insight.get("concept")
        if not isinstance(title, str) or not title.strip() or not isinstance(concept, str) or not concept.strip():
            violations.append(f"{prefix} must have nonblank title and concept")
        else:
            fingerprint = (title, concept)
            if fingerprint in fingerprints:
                violations.append(f"{prefix} must be unique by title and concept")
            fingerprints.add(fingerprint)
        for external_index, external in enumerate(insight.get("externalEvidence") or []):
            evidence_ids = external["grounding"]["evidenceIds"]
            if not 1 <= len(evidence_ids) <= 4:
                violations.append(f"{prefix}.externalEvidence[{external_index}].grounding.evidenceIds must contain 1 to 4 IDs")
            if len(set(evidence_ids)) != len(evidence_ids):
                violations.append(f"{prefix}.externalEvidence[{external_index}].grounding.evidenceIds must not duplicate IDs")
    return violations


def _selection_prompt(
    candidates: list[dict[str, Any]],
    grouped_evidence_catalog: list[dict[str, Any]],
    grounded_evidence: set[tuple[str, str, str, str]] | None,
    *,
    violations: list[str] | None = None,
) -> str:
    repair = ""
    if violations is not None:
        repair = (
            "첫 선택은 아래 구조 제약을 위반했습니다. 후보를 새로 만들지 말고 아래 위반만 고쳐 전체 선택을 다시 반환하세요. "
            f"위반 사실: {json.dumps(violations, ensure_ascii=False, separators=(',', ':'))}\n"
        )
    return (
        f"{repair}후보 중 서로 중복되지 않는 고품질 인사이트를 정확히 3~4개 선택하세요. "
        "각 인사이트의 evidence는 제공된 evidenceId만 2~8개 선택하고 최소 두 sourceAlias에 걸쳐야 합니다. "
        "creativeRecombination.elements도 제공된 evidenceId를 최소 2개 선택하고 최소 두 sourceAlias에 걸쳐야 합니다. "
        "외부 근거가 있으면 각 grounding.evidenceIds는 제공된 ID만 중복 없이 1~4개 선택하세요. "
        "evidenceRef, 시간, 해시, 관찰문을 다시 쓰지 마세요. 외부 근거는 제공된 groundedEvidence와 정확히 같은 항목만 넣으세요.\n"
        f"후보: {json.dumps(candidates, ensure_ascii=False, separators=(',', ':'))}\n"
        f"source별 allowed evidence IDs: {json.dumps(grouped_evidence_catalog, ensure_ascii=False, separators=(',', ':'))}\n"
        f"groundedEvidence: {json.dumps([dict(zip(('claim','sourceTitle','publisher','url'), item)) for item in sorted(grounded_evidence or set())], ensure_ascii=False, separators=(',', ':'))}"
    )


def _restored_evidence(value: dict[str, Any], evidence_catalog: dict[str, dict[str, Any]]) -> dict[str, Any]:
    evidence = _resolve_evidence_id(value["evidenceId"], evidence_catalog, "Common model evidenceId")
    return {"evidenceRef": dict(evidence["evidenceRef"]), "observation": evidence["observation"]}


def _restore_selection_evidence(selection: dict[str, Any], evidence_catalog: dict[str, dict[str, Any]]) -> dict[str, Any]:
    restored = {**selection, "insights": []}
    for insight in selection["insights"]:
        copied = dict(insight)
        copied["evidence"] = [_restored_evidence(item, evidence_catalog) for item in insight["evidence"]]
        recombination = dict(insight["creativeRecombination"])
        recombination["elements"] = [
            {**_restored_evidence(item, evidence_catalog), "structuralRole": item["structuralRole"]}
            for item in insight["creativeRecombination"]["elements"]
        ]
        copied["creativeRecombination"] = recombination
        if isinstance(copied.get("externalEvidence"), list):
            copied["externalEvidence"] = []
            for external in insight["externalEvidence"]:
                restored_external = dict(external)
                grounding = dict(external["grounding"])
                grounding["evidenceRefs"] = [
                    dict(_resolve_evidence_id(evidence_id, evidence_catalog, "Common model external grounding evidenceId")["evidenceRef"])
                    for evidence_id in grounding.pop("evidenceIds")
                ]
                restored_external["grounding"] = grounding
                copied["externalEvidence"].append(restored_external)
        restored["insights"].append(copied)
    return restored


async def synthesize_common_reference_insights(
    individual_results: list[dict[str, Any]],
    *,
    client: Any = llm_client,
) -> dict[str, Any]:
    """Generate candidates, optional grounded evidence, then select up to four cards.

    Candidate/selection failures are deliberately terminal.  Research is
    optional enrichment: any research exception is converted to no evidence.
    """
    evidence_catalog = build_common_evidence_catalog(individual_results)
    if not evidence_catalog:
        raise ReferenceIntelligenceContractError("Common synthesis requires registered V3 videoEvidence")
    evidence_ids = list(evidence_catalog)
    source_aliases = _source_aliases(individual_results)
    grouped_evidence_catalog = _grouped_evidence_catalog_prompt_values(evidence_catalog, source_aliases)
    context = _prompt_context(individual_results, evidence_catalog, source_aliases, grouped_evidence_catalog)
    candidate_response = await client.generate_json_structured_async(
        system_instruction="당신은 여러 영상 근거를 재사용 가능한 제작 인사이트로 통합하는 분석가입니다.",
        prompt=(
            "제출된 완료 V3 분석의 source별 allowed evidence IDs, scenes, transcriptSegments, videoSummary와 frameworkStages의 integratedInterpretation을 함께 읽고 정확히 6~8개의 후보를 만드세요. "
            "각 후보는 구체 관찰을 일반화하고 다른 제작물에 전이 가능한 설명을 포함해야 합니다. "
            "각 후보의 evidence는 제공된 evidenceId만 2~8개 선택하고 최소 두 sourceAlias에 걸쳐야 합니다. "
            "creativeRecombination.elements도 제공된 evidenceId를 최소 2개 선택하고 최소 두 sourceAlias에 걸쳐야 합니다. "
            "evidenceRef, 시간, 해시, 관찰문을 다시 쓰지 마세요. "
            "외부 지식이 실제로 유용할 때만 researchRequest에 짧은 검색 필요성을 쓰고, 아니면 null로 두세요.\n"
            f"입력: {context}"
        ),
        schema=_candidate_schema(evidence_ids),
        route="quality",
        prompt_name="reference_common_candidates",
    )
    candidates = candidate_response.get("candidates") if isinstance(candidate_response, dict) else None
    if not isinstance(candidates, list) or not _CANDIDATE_COUNT_MIN <= len(candidates) <= _CANDIDATE_COUNT_MAX:
        raise ReferenceIntelligenceContractError("Common candidate generation must return 6 to 8 candidates")
    _validate_model_insights(candidates, evidence_catalog, include_external_evidence=False)
    candidate_violations = _model_structure_violations(
        candidates, evidence_catalog, source_aliases, selection=False,
    )
    if candidate_violations:
        raise ReferenceIntelligenceContractError(
            f"Common candidate generation violates required structure: {'; '.join(candidate_violations)}"
        )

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

    selection_response = await client.generate_json_structured_async(
        system_instruction="당신은 Common 분석의 품질 선별자입니다.",
        prompt=_selection_prompt(candidates, grouped_evidence_catalog, grounded_evidence),
        schema=_selection_schema(evidence_ids),
        route="quality",
        prompt_name="reference_common_selection",
    )
    if not isinstance(selection_response, dict) or not isinstance(selection_response.get("insights"), list):
        raise ReferenceIntelligenceContractError("Common selection generation must return insights")
    _validate_model_insights(selection_response["insights"], evidence_catalog, include_external_evidence=True)
    selection_response = _omit_unverified_external_evidence(selection_response, grounded_evidence)
    selection_violations = _model_structure_violations(
        selection_response["insights"], evidence_catalog, source_aliases, selection=True,
    )
    if selection_violations:
        selection_response = await client.generate_json_structured_async(
            system_instruction="당신은 Common 분석의 품질 선별자입니다.",
            prompt=_selection_prompt(
                candidates,
                grouped_evidence_catalog,
                grounded_evidence,
                violations=selection_violations,
            ),
            schema=_selection_schema(evidence_ids),
            route="quality",
            prompt_name="reference_common_selection_repair",
        )
        if not isinstance(selection_response, dict) or not isinstance(selection_response.get("insights"), list):
            raise ReferenceIntelligenceContractError("Common selection repair must return insights")
        _validate_model_insights(selection_response["insights"], evidence_catalog, include_external_evidence=True)
        selection_response = _omit_unverified_external_evidence(selection_response, grounded_evidence)
        repaired_violations = _model_structure_violations(
            selection_response["insights"], evidence_catalog, source_aliases, selection=True,
        )
        if repaired_violations:
            raise ReferenceIntelligenceContractError(
                f"Common selection repair violates required structure: {'; '.join(repaired_violations)}"
            )
    selection_response = _restore_selection_evidence(selection_response, evidence_catalog)
    raw_result = {"schemaVersion": "reference-common.v3", "sourceIds": [item.get("sourceId") for item in individual_results], "insights": selection_response.get("insights") if isinstance(selection_response, dict) else None}
    try:
        result = build_common_reference_result(individual_results, raw_result, grounded_evidence=grounded_evidence)
    except ReferenceIntelligenceContractError:
        raise
    return result
