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
