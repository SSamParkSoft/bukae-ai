import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import requests

from src.platform.observability.ai_events import (
    build_gemini_observability_payload,
    emit_gemini_observability_event,
)
from src.utils.settings import settings


class AiObservabilityEventsTest(unittest.TestCase):
    def test_build_payload_uses_temporal_context_without_raw_prompt(self):
        usage = SimpleNamespace(
            prompt_token_count=100,
            candidates_token_count=20,
            thoughts_token_count=7,
            cached_content_token_count=30,
            total_token_count=127,
        )
        activity_info = SimpleNamespace(
            workflow_id="project-2166207d-ffbd-4239-a74d-c9b104c4606a",
            workflow_run_id="run-1",
            activity_type="handle_generation_request",
            attempt=2,
        )

        with patch("src.platform.observability.ai_events.activity", SimpleNamespace(info=lambda: activity_info)):
            payload = build_gemini_observability_payload(
                event_name="llm:call_complete",
                model_name="gemini-3.1-flash-lite",
                model_route="quality",
                prompt_name="generation_filming_guide_prompt",
                usage_metadata=usage,
                latency_ms=1234,
                finish_reason="STOP",
                validation_status="passed",
                payload_summary={"root_keys": ["scenes"], "schema_keys": "scenes"},
                event_instance_id="event-instance-1",
            )

        self.assertEqual(payload["projectId"], "2166207d-ffbd-4239-a74d-c9b104c4606a")
        self.assertEqual(payload["workflowId"], "project-2166207d-ffbd-4239-a74d-c9b104c4606a")
        self.assertEqual(payload["activityName"], "handle_generation_request")
        self.assertEqual(payload["activityAttempt"], 2)
        self.assertEqual(payload["stage"], "generation")
        self.assertEqual(payload["inputTokens"], 100)
        self.assertEqual(payload["billableInputTokens"], 70)
        self.assertEqual(payload["outputTokens"], 20)
        self.assertEqual(payload["thoughtsTokens"], 7)
        self.assertEqual(payload["totalTokens"], 127)
        self.assertEqual(payload["finishReason"], "STOP")
        self.assertEqual(payload["payloadSummary"]["schema_keys"], "scenes")
        self.assertEqual(payload["payloadSummary"]["event_instance_id"], "event-instance-1")
        self.assertNotIn("prompt_text", payload["payloadSummary"])

    def test_build_payload_reuses_idempotency_key_for_same_event_instance(self):
        first = build_gemini_observability_payload(
            event_name="llm:call_complete",
            model_name="gemini-3.1-flash-lite",
            model_route="fast",
            prompt_name="test_prompt",
            event_instance_id="stable-instance",
        )
        second = build_gemini_observability_payload(
            event_name="llm:call_complete",
            model_name="gemini-3.1-flash-lite",
            model_route="fast",
            prompt_name="test_prompt",
            event_instance_id="stable-instance",
        )
        distinct = build_gemini_observability_payload(
            event_name="llm:call_complete",
            model_name="gemini-3.1-flash-lite",
            model_route="fast",
            prompt_name="test_prompt",
            event_instance_id="other-instance",
        )

        self.assertEqual(first["idempotencyKey"], second["idempotencyKey"])
        self.assertNotEqual(first["idempotencyKey"], distinct["idempotencyKey"])

    def test_build_payload_default_idempotency_key_is_stable_for_same_semantic_event(self):
        first = build_gemini_observability_payload(
            event_name="llm:call_complete",
            model_name="gemini-3.1-flash-lite",
            model_route="fast",
            prompt_name="test_prompt",
            payload_summary={"root_keys": ["answer"], "schema_keys": "answer"},
        )
        second = build_gemini_observability_payload(
            event_name="llm:call_complete",
            model_name="gemini-3.1-flash-lite",
            model_route="fast",
            prompt_name="test_prompt",
            payload_summary={"schema_keys": "answer", "root_keys": ["answer"]},
        )
        failed = build_gemini_observability_payload(
            event_name="llm:json_parse_failed",
            model_name="gemini-3.1-flash-lite",
            model_route="fast",
            prompt_name="test_prompt",
            payload_summary={"root_keys": ["answer"], "schema_keys": "answer"},
        )

        self.assertEqual(first["idempotencyKey"], second["idempotencyKey"])
        self.assertNotEqual(first["idempotencyKey"], failed["idempotencyKey"])

    def test_emit_event_is_noop_when_sink_is_disabled(self):
        with patch.object(settings, "ai_observability_sink_enabled", False), \
             patch("src.platform.observability.ai_events.requests.post") as post_mock:
            asyncio.run(
                emit_gemini_observability_event(
                    event_name="llm:call_complete",
                    model_name="gemini-3.1-flash-lite",
                    model_route="fast",
                    prompt_name="test_prompt",
                )
            )

        post_mock.assert_not_called()

    def test_emit_event_posts_to_internal_endpoint_when_enabled(self):
        response = SimpleNamespace(raise_for_status=lambda: None)

        with patch.object(settings, "ai_observability_sink_enabled", True), \
             patch.object(settings, "bukae_api_internal_base_url", "https://api.example.com/"), \
             patch.object(settings, "bukae_api_internal_token", "secret-token"), \
             patch("src.platform.observability.ai_events.requests.post", return_value=response) as post_mock:
            asyncio.run(
                emit_gemini_observability_event(
                    event_name="llm:call_complete",
                    model_name="gemini-3.1-flash-lite",
                    model_route="fast",
                    prompt_name="test_prompt",
                    payload_summary={"root_keys": ["answer"]},
                )
            )

        post_mock.assert_called_once()
        self.assertEqual(
            post_mock.call_args.args[0],
            "https://api.example.com/api/internal/observability/ai-events",
        )
        self.assertEqual(post_mock.call_args.kwargs["headers"]["X-Bukae-Internal-Token"], "secret-token")
        self.assertEqual(post_mock.call_args.kwargs["json"]["eventName"], "llm:call_complete")

    def test_emit_event_retries_once_with_same_idempotency_key(self):
        response = SimpleNamespace(raise_for_status=lambda: None)

        with patch.object(settings, "ai_observability_sink_enabled", True), \
             patch.object(settings, "bukae_api_internal_base_url", "https://api.example.com/"), \
             patch.object(settings, "bukae_api_internal_token", "secret-token"), \
             patch("src.platform.observability.ai_events.requests.post",
                   side_effect=[requests.Timeout("timeout"), response]) as post_mock:
            asyncio.run(
                emit_gemini_observability_event(
                    event_name="llm:call_complete",
                    model_name="gemini-3.1-flash-lite",
                    model_route="fast",
                    prompt_name="test_prompt",
                    event_instance_id="retry-instance",
                )
            )

        self.assertEqual(post_mock.call_count, 2)
        first_payload = post_mock.call_args_list[0].kwargs["json"]
        second_payload = post_mock.call_args_list[1].kwargs["json"]
        self.assertEqual(first_payload["idempotencyKey"], second_payload["idempotencyKey"])


if __name__ == "__main__":
    unittest.main()
