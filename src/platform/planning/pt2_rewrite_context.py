from __future__ import annotations

import json
from typing import Any

from src.agent.sanitized_context import sanitize_for_llm
from src.platform.planning.pt1_question_engine import build_benchmark_compact_context


class Pt2RewriteContextBuilder:
    def build_prompt_values(
        self,
        *,
        context: dict[str, Any],
        state: dict[str, Any],
        next_question: dict[str, Any],
    ) -> dict[str, str]:
        slot = str(next_question.get("slot") or "").strip()
        return {
            "selected_gap_dump": self.json_dump(next_question),
            "current_slot_value_dump": self.json_dump(dict(state.get("filled_slots") or {}).get(slot, "")),
            "slot_readiness_dump": self.json_dump(dict(state.get("slot_readiness") or {}).get(slot, {})),
            "planning_readiness_dump": self.json_dump(state.get("planning_readiness") or {}),
            "recent_pt2_messages_dump": self.json_dump(self.recent_pt2_messages(context)),
            "product_context_dump": self.json_dump(self.product_context(context, state)),
            "benchmark_compact_dump": self.json_dump(self.benchmark_compact(context)),
        }

    def recent_pt2_messages(self, context: dict[str, Any]) -> list[dict[str, str]]:
        messages: list[dict[str, str]] = []
        for message in list(context.get("messages") or [])[-12:]:
            if not isinstance(message, dict):
                continue
            message_type = str(message.get("message_type") or message.get("messageType") or "").strip()
            payload = dict(message.get("payload") or {})
            if message_type not in {"free_text", "revision_note", "planning_workspace_entered"}:
                continue
            event_type = str(payload.get("event_type") or "").strip()
            answer_source = str(payload.get("answer_source") or "").strip()
            if message_type == "free_text" and event_type != "pt2_answer" and answer_source != "planning_pt2":
                continue
            messages.append(
                {
                    "role": str(message.get("role") or "user").strip(),
                    "message_type": message_type,
                    "slot_key": str(payload.get("slot_key") or payload.get("slotKey") or "").strip(),
                    "content": str(message.get("content") or message.get("message") or "").strip(),
                }
            )
        return [item for item in messages if item.get("content")][-6:]

    def product_context(self, context: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
        product_facts = dict(context.get("productFactSheet") or {})
        return {
            "category": context.get("category"),
            "product_facts": product_facts,
            "filled_slots": dict(state.get("filled_slots") or {}),
        }

    def benchmark_compact(self, context: dict[str, Any]) -> dict[str, Any]:
        compact = build_benchmark_compact_context(context)
        return {
            "hook": compact.get("hook_pattern"),
            "structure": compact.get("story_pattern"),
            "message": compact.get("message_pattern"),
            "reaction": compact.get("emotion_pattern"),
            "proof": compact.get("proof_pattern"),
            "cta": compact.get("cta_pattern"),
            "editing": compact.get("editing_pattern"),
            "reference_axis_observations": compact.get("reference_axis_observations"),
        }

    def json_dump(self, payload: Any) -> str:
        return json.dumps(sanitize_for_llm(payload), ensure_ascii=False)
