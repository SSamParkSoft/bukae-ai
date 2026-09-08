"""Reference ideation: turn two stored video summaries into four ideas.

The provider sees only the three persisted ``videoSummary`` fields.  Source
identity and the A/B topic/style roles are transport concerns and are bound by
this module after the model response has passed the closed result validator.
"""
from __future__ import annotations

import json
import asyncio
from typing import Any

from src.agent.openai_client import OpenAIEmptyResponseError, openai_ideation_client
from src.platform.reference_intelligence.contracts import (
    ReferenceIntelligenceContractError,
    ReferenceValidationDiagnostic,
    _ALLOW_SEMANTIC_WARNING,
    _require_korean_narrative,
    _require_text,
    _require_uuid,
)
from src.utils.runtime_logger import logger
from src.utils.settings import settings


REFERENCE_IDEATION_INPUT_VERSION = "reference-ideation-input.v1"
REFERENCE_IDEATION_CONTRACT_VERSION = "reference-ideation.v1"
REFERENCE_IDEATION_ACTIVITY_RESULT_VERSION = "reference-ideation-activity-result.v1"
REFERENCE_IDEATION_RESULT_VERSION = "reference-ideation.v1"
REFERENCE_IDEATION_MODEL = "gpt-5.6-sol"
REFERENCE_IDEATION_REASONING_EFFORT = "low"
IDEATION_TYPES = (
    "TOPIC_STYLE_TRANSFER",
    "TOPIC_STYLE_TRANSFER",
    "FRAMEWORK_APPLICATION",
    "FORMAT_CREATION",
)


_TOPIC_FIELDS = ("type", "title", "direction", "explanation", "productionExample", "hookExample", "derivationSummary")
_FRAMEWORK_FIELDS = (
    "type", "title", "direction", "frameworkExplanation", "sourceApplications", "expansionExplanation",
    "expansionExample", "contentExample", "derivationSummary",
)
_FORMAT_FIELDS = (
    "type", "title", "direction", "sourcePrincipleExplanation", "newFormatExplanation", "applicationExamples",
    "sharedDevelopmentExplanation", "hookExample", "derivationSummary",
)


def _error(message: str, *, field: str, rule: str, value: Any = None) -> ReferenceIntelligenceContractError:
    return ReferenceIntelligenceContractError(
        message,
        field=field,
        rule=rule,
        actual_type=type(value).__name__.upper() if value is not None else "NULL",
        diagnostic=ReferenceValidationDiagnostic(field, rule, "REFERENCE_IDEATION", type(value).__name__.upper() if value is not None else "NULL"),
    )


def _require_object(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _error(f"{field} must be an object", field=field, rule="object", value=value)
    return value


def _reject_unknown(value: dict[str, Any], allowed: tuple[str, ...], field: str) -> None:
    unknown = sorted(set(value).difference(allowed))
    if unknown:
        raise _error(f"{field} contains unknown keys: {', '.join(unknown)}", field=field, rule="unknown_keys", value=unknown)


def _summary(value: Any, field: str) -> dict[str, Any]:
    summary = _require_object(value, field)
    _reject_unknown(summary, ("content", "flow", "threeLineSummary"), field)
    lines = summary.get("threeLineSummary")
    if not isinstance(lines, list) or len(lines) != 3:
        raise _error(f"{field}.threeLineSummary must contain exactly 3 strings", field=f"{field}.threeLineSummary", rule="exact_count_3", value=lines)
    return {
        "content": _require_text(summary.get("content"), f"{field}.content"),
        "flow": _require_text(summary.get("flow"), f"{field}.flow"),
        "threeLineSummary": [_require_text(item, f"{field}.threeLineSummary[{index}]") for index, item in enumerate(lines)],
    }


def build_reference_ideation_input(value: Any) -> dict[str, Any]:
    value = _require_object(value, "referenceIdeationInput")
    expected = ("schemaVersion", "contractVersion", "referenceIdeationId", "sourceIds", "sources", "workflowId", "runId")
    _reject_unknown(value, expected, "referenceIdeationInput")
    if value.get("schemaVersion") != REFERENCE_IDEATION_INPUT_VERSION:
        raise _error("reference ideation input schemaVersion is invalid", field="schemaVersion", rule="version", value=value.get("schemaVersion"))
    if value.get("contractVersion") != REFERENCE_IDEATION_CONTRACT_VERSION:
        raise _error("reference ideation input contractVersion is invalid", field="contractVersion", rule="version", value=value.get("contractVersion"))
    reference_ideation_id = _require_uuid(value.get("referenceIdeationId"), "referenceIdeationId")
    source_ids = value.get("sourceIds")
    if not isinstance(source_ids, list) or len(source_ids) != 2:
        raise _error("sourceIds must contain exactly two IDs", field="sourceIds", rule="exact_count_2", value=source_ids)
    canonical_source_ids = [_require_uuid(item, f"sourceIds[{index}]") for index, item in enumerate(source_ids)]
    if len(set(canonical_source_ids)) != 2:
        raise _error("sourceIds must be unique", field="sourceIds", rule="unique", value=source_ids)
    sources = value.get("sources")
    if not isinstance(sources, list) or len(sources) != 2:
        raise _error("sources must contain exactly two items", field="sources", rule="exact_count_2", value=sources)
    canonical_sources: list[dict[str, Any]] = []
    for index, source_value in enumerate(sources):
        field = f"sources[{index}]"
        source = _require_object(source_value, field)
        _reject_unknown(source, ("sourceId", "referenceAnalysisId", "videoSummary"), field)
        source_id = _require_uuid(source.get("sourceId"), f"{field}.sourceId")
        if source_id != canonical_source_ids[index]:
            raise _error("sources must preserve sourceIds order", field=f"{field}.sourceId", rule="ordered", value=source_id)
        canonical_sources.append({
            "sourceId": source_id,
            "referenceAnalysisId": _require_uuid(source.get("referenceAnalysisId"), f"{field}.referenceAnalysisId"),
            "videoSummary": _summary(source.get("videoSummary"), f"{field}.videoSummary"),
        })
    workflow_id = _require_text(value.get("workflowId"), "workflowId")
    run_id = _require_text(value.get("runId"), "runId")
    return {
        "schemaVersion": REFERENCE_IDEATION_INPUT_VERSION,
        "contractVersion": REFERENCE_IDEATION_CONTRACT_VERSION,
        "referenceIdeationId": reference_ideation_id,
        "sourceIds": canonical_source_ids,
        "sources": canonical_sources,
        "workflowId": workflow_id,
        "runId": run_id,
    }


def reference_ideation_response_schema() -> dict[str, Any]:
    topic = {
        "type": "object", "additionalProperties": False,
        "properties": {
            "type": {"type": "string", "enum": ["TOPIC_STYLE_TRANSFER"]},
            **{field: {"type": "string"} for field in _TOPIC_FIELDS if field != "type"},
        }, "required": list(_TOPIC_FIELDS),
    }
    framework = {
        "type": "object", "additionalProperties": False,
        "properties": {
            "type": {"type": "string", "enum": ["FRAMEWORK_APPLICATION"]},
            "title": {"type": "string"}, "direction": {"type": "string"},
            "frameworkExplanation": {"type": "string"},
            "sourceApplications": {"type": "object", "additionalProperties": False, "properties": {"a": {"type": "string"}, "b": {"type": "string"}}, "required": ["a", "b"]},
            "expansionExplanation": {"type": "string"}, "expansionExample": {"type": "string"},
            "contentExample": {"type": "object", "additionalProperties": False, "properties": {"title": {"type": "string"}, "developmentExplanation": {"type": "string"}}, "required": ["title", "developmentExplanation"]},
            "derivationSummary": {"type": "string"},
        }, "required": list(_FRAMEWORK_FIELDS),
    }
    format_idea = {
        "type": "object", "additionalProperties": False,
        "properties": {
            "type": {"type": "string", "enum": ["FORMAT_CREATION"]},
            "title": {"type": "string"}, "direction": {"type": "string"},
            "sourcePrincipleExplanation": {"type": "string"}, "newFormatExplanation": {"type": "string"},
            "applicationExamples": {"type": "array", "minItems": 4, "maxItems": 4, "items": {"type": "string"}},
            "sharedDevelopmentExplanation": {"type": "string"}, "hookExample": {"type": "string"}, "derivationSummary": {"type": "string"},
        }, "required": list(_FORMAT_FIELDS),
    }
    # OpenAI strict Structured Outputs accepts anyOf for discriminated object
    # variants; each branch remains closed and has its own type enum.
    return {"type": "object", "additionalProperties": False, "properties": {"ideas": {"type": "array", "minItems": 4, "maxItems": 4, "items": {"anyOf": [topic, framework, format_idea]}}}, "required": ["ideas"]}


def build_reference_ideation_prompt(value: Any) -> str:
    canonical = build_reference_ideation_input(value)
    summaries = [source["videoSummary"] for source in canonical["sources"]]
    guidance = """아래 A영상과 B영상의 핵심 요약만 참고해, 두 영상을 융합했을 때 새롭게 시도해볼 수 있는 영상 기획 아이디어 네 가지를 제안하세요.

반드시 다음 네 방식과 순서를 지키세요.
1. A의 주제 × B의 표현 방식
2. B의 주제 × A의 표현 방식
3. A·B의 공통 프레임워크를 새로운 소재에 적용합니다. 원본과 다른 주제여야 하며, 한 편이 아니라 시리즈로 확장해도 됩니다.
4. A·B에서 공통 원리를 추출해 새로운 콘텐츠 포맷을 만듭니다. 원본의 프레임워크에 묶이지 않고, 원리만 재해석한 새 포맷이어야 합니다.

단순히 키워드를 합치지 말고, 실제 영상으로 만들었을 때 “이 두 레퍼런스에서 이런 기획까지 나올 수 있구나”라는 느낌이 들도록 제안하세요. 상세한 제작 계획을 완성하는 것이 아니라, 두 레퍼런스의 연결에서 발견되는 의외성과 새로운 기획 가능성을 보여주세요. 설명은 그 발상이 이해되고 납득되는 만큼만 작성하세요. 창의성은 촬영 디테일의 양이 아니라, 주제·표현 방식·프레임워크·원리를 새롭게 연결하는 데서 드러나야 합니다.

예를 들어 음식 원가 분석 영상과 패션 리뷰 영상이라면 패션 제품의 원가를 분석하거나 음식을 패션 리뷰처럼 소개할 수 있습니다. 또는 원가 분석이라는 기획을 소프트웨어 서비스의 원가 분석처럼 다른 분야에 적용해 새로운 소재까지 확장할 수 있습니다. 클로드 토큰 절약 영상과 바벨로우 자세 교정 영상이라면 클로드 사용법을 운동 자세 교정처럼 설명하거나, 반대로 운동 콘텐츠를 AI 사용자 상황에 적용할 수 있습니다. 더 나아가 두 영상에서 공통으로 발견되는 “잘못된 방식 때문에 효율이 떨어진다”는 구조를 다른 소재로 확장하거나, “투입한 자원이 어디에서 새고 있는가”처럼 새로운 콘텐츠 포맷으로 발전시킬 수도 있습니다.

위 예시는 내용을 복사하라는 뜻이 아니라 서로의 기획을 적용하고 공통 구조를 확장하는 사고방식만 참고하라는 뜻입니다. 원본에 실제로 있었던 장면처럼 새 제안을 쓰지 말고, 새로운 소재·장면·후킹·전개는 기획 제안으로 작성하세요. 불필요한 서론이나 마무리는 쓰지 마세요.

기획 설명에는 무엇을 새롭게 결합했고 왜 흥미로운지, 두 레퍼런스에서 어떻게 그 발상이 나왔는지를 담으세요. 예시는 아이디어를 감 잡을 수 있는 대표 사례로 작성하고, 촬영 순서·화면 배치·라운드별 구성 같은 상세 제작 계획까지 설계하지 마세요.

각 기획에는 설계된 타입별 모든 내용 필드를 빠짐없이 채우되, 필드마다 맡은 역할에 집중하고 같은 설명을 반복하지 마세요.
공통으로 title은 아이디어를 한 문장으로 표현한 제목, direction은 새로운 결합이나 발상을 한 문장으로 제시하는 기획 방향입니다. hookExample은 영상 첫 대사로 사용할 한 문장으로 작성하세요. 후킹에는 장면·소품·진행자 동작 설명을 넣지 말고 대사만 쓰세요. derivationSummary는 두 레퍼런스에서 해당 아이디어를 어떻게 도출했는지 한 문장으로 정리합니다.
1·2번은 title·direction과 함께 새로운 결합과 그 의미를 설명하는 explanation, 실제 영상에서 어떻게 풀어낼 수 있는지 감을 주는 대표 예시 productionExample, hookExample, derivationSummary를 포함합니다.
3번은 title·direction과 함께 두 영상의 공통 구조를 설명하는 frameworkExplanation, 그 구조가 A영상과 B영상에서 각각 어떻게 나타나는지 짧게 쓰는 sourceApplications.a·sourceApplications.b, 새로운 소재로 확장하는 이유를 설명하는 expansionExplanation, 대표 확장 사례 expansionExample, 콘텐츠 제목이나 핵심 문장인 contentExample.title, 그 콘텐츠의 전개 방향을 한 문장으로 설명하는 contentExample.developmentExplanation, derivationSummary를 포함합니다.
4번은 title·direction, A영상에서 추출한 원리와 B영상에서 추출한 원리를 각각 설명하는 sourcePrincipleExplanation, 공통 원리를 새로운 콘텐츠 개념 또는 포맷으로 발전시키는 newFormatExplanation, 서로 다른 적용 사례 applicationExamples 네 가지, 이 사례들이 공유하는 전개 구조를 한 문장으로 정리하는 sharedDevelopmentExplanation, hookExample, derivationSummary를 포함합니다.
"""
    return guidance + "\n[A영상 videoSummary]\n" + json.dumps(summaries[0], ensure_ascii=False, separators=(",", ":")) + "\n\n[B영상 videoSummary]\n" + json.dumps(summaries[1], ensure_ascii=False, separators=(",", ":"))


def _narrative(value: Any, field: str, *, warnings: list[str], allow_semantic_warnings: bool) -> str:
    try:
        return _require_korean_narrative(value, field)
    except ReferenceIntelligenceContractError as exc:
        if exc.rule != "KOREAN_NARRATIVE_REQUIRED":
            raise
        if not allow_semantic_warnings:
            raise
        warnings.append(field)
        token = _ALLOW_SEMANTIC_WARNING.set(True)
        try:
            return _require_korean_narrative(value, field)
        finally:
            _ALLOW_SEMANTIC_WARNING.reset(token)


def _idea_texts(value: dict[str, Any], fields: tuple[str, ...], field: str, *, warnings: list[str], allow_semantic_warnings: bool) -> dict[str, Any]:
    _reject_unknown(value, fields, field)
    return {key: (_narrative(value.get(key), f"{field}.{key}", warnings=warnings, allow_semantic_warnings=allow_semantic_warnings) if key != "type" else value.get(key)) for key in fields}


def build_reference_ideation_result(raw: Any, *, source_ids: list[str], allow_semantic_warnings: bool = False) -> dict[str, Any]:
    raw = _require_object(raw, "referenceIdeationResponse")
    _reject_unknown(raw, ("ideas",), "referenceIdeationResponse")
    ideas = raw.get("ideas")
    if not isinstance(ideas, list) or len(ideas) != 4:
        raise _error("ideas must contain exactly four items", field="ideas", rule="exact_count_4", value=ideas)
    if len(source_ids) != 2:
        raise _error("source_ids must contain exactly two IDs", field="source_ids", rule="exact_count_2", value=source_ids)
    canonical_source_ids = [_require_uuid(item, f"source_ids[{index}]") for index, item in enumerate(source_ids)]
    warnings: list[str] = []
    canonical: list[dict[str, Any]] = []
    for index, item_value in enumerate(ideas):
        field = f"ideas[{index}]"
        item = _require_object(item_value, field)
        expected_type = IDEATION_TYPES[index]
        if item.get("type") != expected_type:
            raise _error(f"{field}.type must be {expected_type}", field=f"{field}.type", rule="ordered_type", value=item.get("type"))
        if expected_type == "TOPIC_STYLE_TRANSFER":
            current = _idea_texts(item, _TOPIC_FIELDS, field, warnings=warnings, allow_semantic_warnings=allow_semantic_warnings)
            current["topicSourceId"] = canonical_source_ids[index]
            current["styleSourceId"] = canonical_source_ids[1 - index]
        elif expected_type == "FRAMEWORK_APPLICATION":
            _reject_unknown(item, _FRAMEWORK_FIELDS, field)
            current = {key: item.get(key) for key in _FRAMEWORK_FIELDS}
            for key in ("title", "direction", "frameworkExplanation", "expansionExplanation", "expansionExample", "derivationSummary"):
                current[key] = _narrative(item.get(key), f"{field}.{key}", warnings=warnings, allow_semantic_warnings=allow_semantic_warnings)
            applications = _require_object(item.get("sourceApplications"), f"{field}.sourceApplications")
            _reject_unknown(applications, ("a", "b"), f"{field}.sourceApplications")
            current["sourceApplications"] = {key: _narrative(applications.get(key), f"{field}.sourceApplications.{key}", warnings=warnings, allow_semantic_warnings=allow_semantic_warnings) for key in ("a", "b")}
            content = _require_object(item.get("contentExample"), f"{field}.contentExample")
            _reject_unknown(content, ("title", "developmentExplanation"), f"{field}.contentExample")
            current["contentExample"] = {key: _narrative(content.get(key), f"{field}.contentExample.{key}", warnings=warnings, allow_semantic_warnings=allow_semantic_warnings) for key in ("title", "developmentExplanation")}
        else:
            _reject_unknown(item, _FORMAT_FIELDS, field)
            current = {key: item.get(key) for key in _FORMAT_FIELDS}
            for key in ("title", "direction", "sourcePrincipleExplanation", "newFormatExplanation", "sharedDevelopmentExplanation", "hookExample", "derivationSummary"):
                current[key] = _narrative(item.get(key), f"{field}.{key}", warnings=warnings, allow_semantic_warnings=allow_semantic_warnings)
            examples = item.get("applicationExamples")
            if not isinstance(examples, list) or len(examples) != 4:
                raise _error(f"{field}.applicationExamples must contain exactly four strings", field=f"{field}.applicationExamples", rule="exact_count_4", value=examples)
            current["applicationExamples"] = [_narrative(example, f"{field}.applicationExamples[{example_index}]", warnings=warnings, allow_semantic_warnings=allow_semantic_warnings) for example_index, example in enumerate(examples)]
        canonical.append(current)
    if warnings:
        logger.warning("Reference ideation Korean narrative warnings: fields=%s", ",".join(warnings))
    return {"schemaVersion": REFERENCE_IDEATION_RESULT_VERSION, "ideas": canonical}


def _idea_index(field: str) -> int:
    marker = "ideas["
    if marker not in field:
        return 0
    tail = field.split(marker, 1)[1]
    try:
        return int(tail.split("]", 1)[0])
    except (TypeError, ValueError):
        return 0


async def _call(client: Any, *, prompt: str) -> dict[str, Any]:
    empty_attempt = 0
    while True:
        try:
            response = await client.generate_json_structured_async(
                system_instruction="당신은 두 레퍼런스의 핵심 요약만 근거로 구체적인 영상 기획을 만드는 기획자입니다. 외부 검색이나 원문에 없는 사실을 사용하지 마세요.",
                prompt=prompt,
                schema=reference_ideation_response_schema(),
                model_name=settings.reference_ideation_model,
                reasoning_effort=settings.reference_ideation_reasoning_effort,
                prompt_name="reference_ideation",
                max_output_tokens=16000,
            )
        except OpenAIEmptyResponseError:
            response = None
        if response is not None:
            if not isinstance(response, dict):
                raise ReferenceIntelligenceContractError("Reference ideation provider response must be an object")
            return response
        empty_attempt += 1
        if empty_attempt >= 3:
            raise OpenAIEmptyResponseError("Reference ideation returned an empty response three times")
        await asyncio.sleep(float(settings.benchmark_analysis_generate_retry_delay_seconds))


async def generate_reference_ideation(value: Any, *, client: Any = None) -> dict[str, Any]:
    canonical_input = build_reference_ideation_input(value)
    client = client or openai_ideation_client
    prompt = build_reference_ideation_prompt(canonical_input)
    raw = await _call(client, prompt=prompt)
    for repair_round in range(4):
        try:
            return build_reference_ideation_result(raw, source_ids=canonical_input["sourceIds"])
        except ReferenceIntelligenceContractError as exc:
            if exc.rule != "KOREAN_NARRATIVE_REQUIRED":
                raise
            if repair_round >= 3:
                return build_reference_ideation_result(raw, source_ids=canonical_input["sourceIds"], allow_semantic_warnings=True)
            target_index = _idea_index(exc.field)
            repair_prompt = (
                f"{prompt}\n\n"
                f"이전 응답의 ideas[{target_index}]에서 한국어 서술 조건을 충족하지 못한 필드가 있습니다. "
                f"검증 경로는 {exc.field}입니다. ideas[{target_index}]만 모든 필드를 한국어의 구체적인 서술로 교체하고, 나머지 세 아이디어는 이전 응답과 동일하게 유지하세요. "
                "전체 {{ideas:[...]}} 응답을 다시 반환하세요. 외부 검색은 하지 마세요. 원래의 네 가지 타입 순서, 타입별 필드 역할, 두 가지 예시와 요약 입력을 그대로 따르세요.\n"
                f"이전 응답: {json.dumps(raw, ensure_ascii=False, separators=(',', ':'))}"
            )
            repaired = await _call(client, prompt=repair_prompt)
            repaired_ideas = repaired.get("ideas") if isinstance(repaired, dict) else None
            if not isinstance(repaired_ideas, list) or len(repaired_ideas) != 4:
                raise ReferenceIntelligenceContractError("Reference ideation repair must return exactly four ideas")
            updated = dict(raw)
            updated["ideas"] = list(raw.get("ideas") or [])
            if len(updated["ideas"]) != 4:
                raise exc
            updated["ideas"][target_index] = repaired_ideas[target_index]
            raw = updated
    raise AssertionError("unreachable")


__all__ = [
    "IDEATION_TYPES", "REFERENCE_IDEATION_INPUT_VERSION", "REFERENCE_IDEATION_CONTRACT_VERSION",
    "REFERENCE_IDEATION_ACTIVITY_RESULT_VERSION", "REFERENCE_IDEATION_RESULT_VERSION",
    "build_reference_ideation_input", "build_reference_ideation_prompt", "reference_ideation_response_schema",
    "build_reference_ideation_result", "generate_reference_ideation",
]
