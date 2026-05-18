import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.agent.llm_client import GeminiClient
from src.utils.settings import settings


class GeminiClientTest(unittest.TestCase):
    def test_create_client_requires_api_key_when_vertex_is_disabled(self):
        with patch.object(settings, "vertex_ai_enabled", False), patch.object(settings, "gemini_api_key", ""):
            client = GeminiClient()

            with self.assertRaisesRegex(RuntimeError, "Gemini API key is not configured"):
                client._create_client()

    def test_extract_finish_reason_from_candidate_object(self):
        response = SimpleNamespace(
            candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="MAX_TOKENS"))]
        )

        finish_reason = GeminiClient._extract_finish_reason(response)

        self.assertEqual(finish_reason, "MAX_TOKENS")

    def test_extract_finish_reason_from_response_dump(self):
        class DumpOnlyResponse:
            def model_dump(self):
                return {"candidates": [{"finishReason": {"name": "STOP"}}]}

        finish_reason = GeminiClient._extract_finish_reason(DumpOnlyResponse())

        self.assertEqual(finish_reason, "STOP")

    def test_parse_json_response_text_recovers_json_from_markdown_wrapper(self):
        parsed = GeminiClient._parse_json_response_text(
            "```json\n{\"answer\": \"ok\"}\n```"
        )

        self.assertEqual(parsed, {"answer": "ok"})

    def test_load_prompt_resolves_nested_prompt_file(self):
        client = GeminiClient()

        prompt = client.load_prompt("generation_filming_guide_prompt")

        self.assertEqual(prompt["prompt_version"], "2026.05.generation.llm_guide.v4")
        self.assertIn("prompt_template", prompt)

    def test_generate_json_structured_async_retries_after_invalid_json(self):
        client = GeminiClient(model_name="gemini-test")
        responses = [
            SimpleNamespace(text="{\n  \"answer\": "),
            SimpleNamespace(text="{\"answer\": \"ok\"}"),
        ]

        with patch.object(client, "_generate_content_sync", side_effect=responses) as generate_mock, \
             patch.object(settings, "gemini_api_key", "test-key"), \
             patch.object(settings, "vertex_ai_enabled", False):
            result = self._run(
                client.generate_json_structured_async(
                    system_instruction="system",
                    prompt="prompt",
                    schema={
                        "type": "object",
                        "properties": {"answer": {"type": "string"}},
                        "required": ["answer"],
                    },
                    prompt_name="test_prompt",
                )
            )

        self.assertEqual(result, {"answer": "ok"})
        self.assertEqual(generate_mock.call_count, 2)

    def test_generate_json_structured_async_passes_output_budget_and_timeout(self):
        client = GeminiClient(model_name="gemini-test")
        generate_mock = AsyncMock(return_value=SimpleNamespace(text="{\"answer\": \"ok\"}"))

        with patch.object(client, "_generate_content_async", generate_mock):
            result = self._run(
                client.generate_json_structured_async(
                    system_instruction="system",
                    prompt="prompt",
                    schema={
                        "type": "object",
                        "properties": {"answer": {"type": "string"}},
                        "required": ["answer"],
                    },
                    prompt_name="budgeted_prompt",
                    max_output_tokens=1234,
                    timeout_seconds=12.5,
                )
            )

        self.assertEqual(result, {"answer": "ok"})
        kwargs = generate_mock.await_args.kwargs
        self.assertEqual(kwargs["timeout_seconds"], 12.5)
        self.assertEqual(getattr(kwargs["config"], "max_output_tokens"), 1234)

    def test_generate_json_structured_async_logs_finish_reason_on_success(self):
        client = GeminiClient(model_name="gemini-test")
        response = SimpleNamespace(
            text="{\"answer\": \"ok\"}",
            candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
        )
        generate_mock = AsyncMock(return_value=response)

        with patch.object(client, "_generate_content_async", generate_mock), \
             patch("src.agent.llm_client.logger.info") as info_log:
            result = self._run(
                client.generate_json_structured_async(
                    system_instruction="system",
                    prompt="prompt",
                    schema={
                        "type": "object",
                        "properties": {"answer": {"type": "string"}},
                        "required": ["answer"],
                    },
                    prompt_name="logged_prompt",
                )
            )

        self.assertEqual(result, {"answer": "ok"})
        completion_logs = [
            call.args[0]
            for call in info_log.call_args_list
            if call.args and "추론 완료" in call.args[0]
        ]
        self.assertTrue(completion_logs)
        self.assertTrue(any("finish_reason=STOP" in message for message in completion_logs))

    def test_generate_json_structured_async_emits_sanitized_observability_event(self):
        client = GeminiClient(model_name="gemini-test")
        response = SimpleNamespace(
            text="{\"answer\": \"ok\"}",
            candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
            usage_metadata=SimpleNamespace(
                prompt_token_count=10,
                candidates_token_count=5,
                cached_content_token_count=2,
                total_token_count=15,
            ),
        )
        generate_mock = AsyncMock(return_value=response)

        with patch.object(client, "_generate_content_async", generate_mock), \
             patch("src.agent.llm_client.emit_gemini_observability_event", new_callable=AsyncMock) as emit_mock:
            result = self._run(
                client.generate_json_structured_async(
                    system_instruction="system",
                    prompt="prompt",
                    schema={
                        "type": "object",
                        "properties": {"answer": {"type": "string"}},
                        "required": ["answer"],
                    },
                    prompt_name="observed_prompt",
                    route="fast",
                )
            )

        self.assertEqual(result, {"answer": "ok"})
        emit_mock.assert_awaited_once()
        emit_kwargs = emit_mock.await_args.kwargs
        self.assertEqual(emit_kwargs["event_name"], "llm:call_complete")
        self.assertEqual(emit_kwargs["model_route"], "fast")
        self.assertEqual(emit_kwargs["prompt_name"], "observed_prompt")
        self.assertEqual(emit_kwargs["finish_reason"], "STOP")
        self.assertEqual(emit_kwargs["validation_status"], "passed")
        self.assertEqual(emit_kwargs["payload_summary"]["root_keys"], ["answer"])
        self.assertNotIn("prompt_text", emit_kwargs["payload_summary"])

    def test_generate_grounded_json_structured_async_emits_observability_event(self):
        client = GeminiClient(model_name="gemini-test")
        response = SimpleNamespace(
            text="{\"answer\": \"ok\"}",
            candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
        )
        generate_mock = AsyncMock(return_value=response)

        with patch.object(client, "_generate_content_async", generate_mock), \
             patch("src.agent.llm_client.emit_gemini_observability_event", new_callable=AsyncMock) as emit_mock:
            result = self._run(
                client.generate_grounded_json_structured_async(
                    system_instruction="system",
                    prompt="prompt",
                    schema={
                        "type": "object",
                        "properties": {"answer": {"type": "string"}},
                        "required": ["answer"],
                    },
                    prompt_name="grounded_prompt",
                    route="fast",
                )
            )

        self.assertEqual(result, {"answer": "ok"})
        emit_mock.assert_awaited_once()
        emit_kwargs = emit_mock.await_args.kwargs
        self.assertEqual(emit_kwargs["event_name"], "llm:call_complete")
        self.assertEqual(emit_kwargs["model_route"], "fast")
        self.assertEqual(emit_kwargs["prompt_name"], "grounded_prompt")
        self.assertEqual(emit_kwargs["payload_summary"]["mode"], "grounded_structured_json")
        self.assertEqual(emit_kwargs["payload_summary"]["grounding"], "google_search")

    def test_generate_json_structured_async_logs_finish_reason_on_retry_path(self):
        client = GeminiClient(model_name="gemini-test")
        responses = [
            SimpleNamespace(
                text="{\n  \"answer\": ",
                candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="MAX_TOKENS"))],
            ),
            SimpleNamespace(
                text="{\"answer\": \"ok\"}",
                candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
            ),
        ]
        generate_mock = AsyncMock(side_effect=responses)

        with patch.object(client, "_generate_content_async", generate_mock), \
             patch("src.agent.llm_client.logger.warning") as warning_log, \
             patch("src.agent.llm_client.logger.info") as info_log:
            result = self._run(
                client.generate_json_structured_async(
                    system_instruction="system",
                    prompt="prompt",
                    schema={
                        "type": "object",
                        "properties": {"answer": {"type": "string"}},
                        "required": ["answer"],
                    },
                    prompt_name="retry_logged_prompt",
                )
            )

        self.assertEqual(result, {"answer": "ok"})
        warning_messages = [call.args[0] for call in warning_log.call_args_list if call.args]
        retry_success_logs = [
            call.args[0]
            for call in info_log.call_args_list
            if call.args and "저온 재시도 성공" in call.args[0]
        ]
        self.assertTrue(any("finish_reason=MAX_TOKENS" in message for message in warning_messages))
        self.assertTrue(any("finish_reason=STOP" in message for message in retry_success_logs))

    def test_generate_json_structured_async_logs_finish_reason_on_double_json_failure(self):
        client = GeminiClient(model_name="gemini-test")
        responses = [
            SimpleNamespace(
                text="{\n  \"answer\": ",
                candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="MAX_TOKENS"))],
            ),
            SimpleNamespace(
                text="{\n  \"answer\": ",
                candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="MAX_TOKENS"))],
            ),
        ]
        generate_mock = AsyncMock(side_effect=responses)

        with patch.object(client, "_generate_content_async", generate_mock), \
             patch("src.agent.llm_client.logger.error") as error_log:
            with self.assertRaises(json.JSONDecodeError):
                self._run(
                    client.generate_json_structured_async(
                        system_instruction="system",
                        prompt="prompt",
                        schema={
                            "type": "object",
                            "properties": {"answer": {"type": "string"}},
                            "required": ["answer"],
                        },
                        prompt_name="double_failure_prompt",
                    )
                )

        error_messages = [call.args[0] for call in error_log.call_args_list if call.args]
        self.assertTrue(any("first_finish_reason=MAX_TOKENS" in message for message in error_messages))
        self.assertTrue(any("retry_finish_reason=MAX_TOKENS" in message for message in error_messages))

    def test_json_error_diagnostics_exposes_error_location(self):
        invalid = "{\n  \"items\": [\n    {\"a\": 1},\n    { }\n    {\"b\": 2}\n  ]\n}"

        try:
            GeminiClient._parse_json_response_text(invalid)
        except json.JSONDecodeError as exc:
            diagnostics = GeminiClient._json_error_diagnostics(invalid, exc)
        else:
            self.fail("Expected JSONDecodeError")

        self.assertGreater(diagnostics["position"], 0)
        self.assertIn("\\n", diagnostics["near_error"])
        self.assertIn("\"b\"", diagnostics["near_error"])

    def test_parse_json_response_text_salvages_trailing_commas_and_missing_closers(self):
        parsed = GeminiClient._parse_json_response_text(
            """
            ```json
            {
              "answer": "ok",
              "items": [1, 2,],
            """
        )

        self.assertEqual(parsed["answer"], "ok")
        self.assertEqual(parsed["items"], [1, 2])

    def test_generate_json_structured_async_times_out(self):
        client = GeminiClient(model_name="gemini-test")

        def slow_generate(**kwargs):
            time.sleep(0.05)
            return SimpleNamespace(text="{\"answer\": \"ok\"}")

        with patch.object(client, "_generate_content_sync", side_effect=slow_generate), \
             patch.object(settings, "gemini_api_key", "test-key"), \
             patch.object(settings, "vertex_ai_enabled", False), \
             patch.object(settings, "gemini_request_timeout_seconds", 0.01):
            with self.assertRaises(TimeoutError):
                self._run(
                    client.generate_json_structured_async(
                        system_instruction="system",
                        prompt="prompt",
                        schema={
                            "type": "object",
                            "properties": {"answer": {"type": "string"}},
                            "required": ["answer"],
                        },
                        prompt_name="timeout_prompt",
                    )
                )

    @staticmethod
    def _run(coro):
        import asyncio
        return asyncio.run(coro)


if __name__ == "__main__":
    unittest.main()
