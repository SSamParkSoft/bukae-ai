import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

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

    @staticmethod
    def _run(coro):
        import asyncio
        return asyncio.run(coro)


if __name__ == "__main__":
    unittest.main()
