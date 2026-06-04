from __future__ import annotations

from typing import Any


class Pt2RewriteContract:
    def response_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "question_id": {"type": "string"},
                "slot_key": {"type": "string"},
                "question_axis": {"type": "string"},
                "title": {"type": "string"},
                "question": {"type": "string"},
                "reference_insight": {"type": "string"},
                "reference_application": {"type": "string"},
                "reason_why_asked": {"type": "string"},
                "response_type": {"type": "string"},
                "options": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "option_id": {"type": "string"},
                            "label": {"type": "string"},
                            "value": {"type": "string"},
                            "description": {"type": "string"},
                            "why_recommended": {"type": "string"},
                        },
                        "required": ["label", "value"],
                    },
                },
                "allow_custom": {"type": "boolean"},
                "custom_placeholder": {"type": "string"},
                "required": {"type": "boolean"},
                "priority": {"type": "integer"},
            },
            "required": [
                "title",
                "question",
                "reference_insight",
                "reference_application",
                "reason_why_asked",
                "response_type",
                "options",
                "allow_custom",
                "custom_placeholder",
            ],
        }

    def normalize(self, response: dict[str, Any], *, next_question: dict[str, Any]) -> dict[str, Any]:
        question = str(response.get("question") or "").strip()
        reference_insight = str(response.get("reference_insight") or response.get("referenceInsight") or "").strip()
        reference_application = str(
            response.get("reference_application") or response.get("referenceApplication") or ""
        ).strip()
        reason_why_asked = str(response.get("reason_why_asked") or response.get("reasonWhyAsked") or "").strip()
        options = self.normalize_options(response.get("options"))
        if len(question) < 12:
            raise ValueError("rewritten PT2 question is too short")
        if "이 레퍼런스의 성공 구조는" not in question or "이걸" not in question:
            raise ValueError("rewritten PT2 question must use the reference-to-user two sentence template")
        if question.count("?") + question.count("나요") > 3:
            raise ValueError("rewritten PT2 question asks too many things")
        if len(options) < 3:
            raise ValueError("rewritten PT2 question must include at least three options")
        rewritten = dict(next_question)
        slot = str(response.get("slot_key") or response.get("slot") or next_question.get("slot") or "").strip()
        if slot:
            rewritten["slot"] = slot
            rewritten["slot_key"] = slot
        rewritten["question_id"] = str(
            response.get("question_id")
            or response.get("questionId")
            or next_question.get("question_id")
            or f"pt2_q_{slot}"
        ).strip()
        rewritten["title"] = str(response.get("title") or next_question.get("title") or "").strip()
        rewritten["question"] = question
        if reference_insight:
            rewritten["reference_insight"] = reference_insight
        if reference_application:
            rewritten["reference_application"] = reference_application
        if reason_why_asked:
            rewritten["reason"] = reason_why_asked
            rewritten["reason_why_asked"] = reason_why_asked
        rewritten["response_type"] = str(
            response.get("response_type") or response.get("responseType") or "single_select_with_custom"
        ).strip()
        rewritten["options"] = options
        rewritten["allow_custom"] = response.get("allow_custom", response.get("allowCustom", True)) is not False
        rewritten["custom_placeholder"] = str(
            response.get("custom_placeholder") or response.get("customPlaceholder") or "직접 입력"
        ).strip()
        rewritten["required"] = response.get("required", True) is not False
        rewritten["priority"] = int(response.get("priority") or next_question.get("priority") or 1)
        if response.get("question_axis") or response.get("questionAxis"):
            rewritten["question_axis"] = str(response.get("question_axis") or response.get("questionAxis")).strip()
        rewritten["question_source"] = "llm_rewrite"
        return rewritten

    def normalize_options(self, value: Any) -> list[dict[str, str]]:
        if not isinstance(value, list):
            return []
        options: list[dict[str, str]] = []
        for index, raw in enumerate(value, start=1):
            if not isinstance(raw, dict):
                continue
            label = str(raw.get("label") or "").strip()
            option_value = str(raw.get("value") or label).strip()
            if not label or not option_value:
                continue
            option_id = str(raw.get("option_id") or raw.get("optionId") or raw.get("id") or chr(96 + index)).strip()
            options.append({
                "id": option_id,
                "option_id": option_id,
                "label": label,
                "value": option_value,
                "description": str(
                    raw.get("description") or raw.get("why_recommended") or raw.get("whyRecommended") or ""
                ).strip(),
            })
        return options[:5]
