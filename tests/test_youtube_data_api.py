from __future__ import annotations

import unittest
from unittest.mock import patch

from src.platform.reference_intelligence.youtube_data_api import (
    YouTubeDataApiError,
    fetch_youtube_video_duration,
)


class _Response:
    def __init__(self, status_code: int, payload: object) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if isinstance(self._payload, BaseException):
            raise self._payload
        return self._payload


class YouTubeDataApiTest(unittest.TestCase):
    def test_fetches_content_details_duration_with_override_key(self):
        response = _Response(200, {"items": [{"contentDetails": {"duration": "PT28S"}}]})
        with patch("src.platform.reference_intelligence.youtube_data_api.requests.get", return_value=response) as get:
            duration = fetch_youtube_video_duration(video_id="abc123", api_key="youtube-test-key")

        self.assertEqual(duration, 28.0)
        self.assertEqual(
            get.call_args.kwargs["params"],
            {"part": "snippet,contentDetails", "id": "abc123", "key": "youtube-test-key"},
        )

    def test_uses_gemini_key_only_when_youtube_override_is_empty(self):
        response = _Response(200, {"items": [{"contentDetails": {"duration": "PT28S"}}]})
        with patch("src.platform.reference_intelligence.youtube_data_api.settings.youtube_data_api_key", ""), \
             patch("src.platform.reference_intelligence.youtube_data_api.settings.gemini_api_key", "gemini-test-key"), \
             patch("src.platform.reference_intelligence.youtube_data_api.requests.get", return_value=response) as get:
            fetch_youtube_video_duration(video_id="abc123")

        self.assertEqual(get.call_args.kwargs["params"]["key"], "gemini-test-key")

    def test_retries_transient_response_only_with_bounded_attempts(self):
        response = _Response(503, {})
        with patch("src.platform.reference_intelligence.youtube_data_api.requests.get", return_value=response) as get, \
             patch("src.platform.reference_intelligence.youtube_data_api.time.sleep") as sleep:
            with self.assertRaises(YouTubeDataApiError) as raised:
                fetch_youtube_video_duration(video_id="abc123", api_key="test-key")

        self.assertTrue(raised.exception.retryable)
        self.assertEqual(raised.exception.category, "TRANSIENT")
        self.assertEqual(get.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [0.5, 1.0])

    def test_does_not_retry_forbidden_or_leak_response_text(self):
        response = _Response(403, {"error": {"message": "secret response"}})
        with patch("src.platform.reference_intelligence.youtube_data_api.requests.get", return_value=response) as get:
            with self.assertRaises(YouTubeDataApiError) as raised:
                fetch_youtube_video_duration(video_id="abc123", api_key="test-key")

        self.assertFalse(raised.exception.retryable)
        self.assertEqual(raised.exception.category, "FORBIDDEN")
        self.assertNotIn("secret response", str(raised.exception))
        self.assertEqual(get.call_count, 1)

    def test_invalid_json_is_non_retryable_invalid_response(self):
        response = _Response(200, ValueError("invalid json"))
        with patch("src.platform.reference_intelligence.youtube_data_api.requests.get", return_value=response) as get:
            with self.assertRaises(YouTubeDataApiError) as raised:
                fetch_youtube_video_duration(video_id="abc123", api_key="test-key")

        self.assertEqual(raised.exception.category, "INVALID_RESPONSE")
        self.assertFalse(raised.exception.retryable)
        self.assertEqual(get.call_count, 1)


if __name__ == "__main__":
    unittest.main()
