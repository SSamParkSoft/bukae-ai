import unittest
from unittest.mock import patch

from src.agent.llm_client import GeminiClient
from src.utils.settings import settings


class GeminiClientTest(unittest.TestCase):
    def test_create_client_requires_api_key_when_vertex_is_disabled(self):
        with patch.object(settings, "vertex_ai_enabled", False), patch.object(settings, "gemini_api_key", ""):
            client = GeminiClient()

            with self.assertRaisesRegex(RuntimeError, "Gemini API key is not configured"):
                client._create_client()


if __name__ == "__main__":
    unittest.main()
