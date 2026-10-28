from __future__ import annotations

import unittest
import requests
from decimal import Decimal
from unittest.mock import patch
from src.utils.logging_config import BukaeJsonFormatter

from src.platform.reference_intelligence.youtube_data_api import (
    YouTubeDataApiError,
    fetch_youtube_video_duration,
    fetch_youtube_video_metadata,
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

        self.assertEqual(duration, Decimal("28"))
        self.assertEqual(
            get.call_args.kwargs["params"],
            {"part": "contentDetails,statistics", "id": "abc123", "key": "youtube-test-key"},
        )

    def test_metadata_preserves_original_snippet_title_and_one_request(self):
        for title in ("  원문\n#태그  ", "", None, 123):
            response = _Response(200, {"items": [{"contentDetails": {"duration": "PT28S"}, "snippet": {"title": title}}]})
            with self.subTest(title=title), patch("src.platform.reference_intelligence.youtube_data_api.requests.get", return_value=response) as get:
                metadata = fetch_youtube_video_metadata(video_id="abc123", api_key="test")
            self.assertEqual(metadata.duration_sec, Decimal("28"))
            self.assertEqual(metadata.source_text, title if isinstance(title, str) else None)
            get.assert_called_once()
            self.assertEqual(get.call_args.kwargs["params"]["part"], "contentDetails,snippet,statistics")

    def test_metadata_maps_statistics_without_comments_or_favorite_saves(self):
        response = _Response(200, {"items": [{"contentDetails": {"duration": "PT28S"},
            "snippet": {"title": "Publisher title", "description": "Description", "publishedAt": "2026-10-27T09:00:00+09:00"},
            "statistics": {"viewCount": "509500", "likeCount": "0", "commentCount": "47", "favoriteCount": "900"}}]})
        with patch("src.platform.reference_intelligence.youtube_data_api.requests.get", return_value=response) as get:
            metadata = fetch_youtube_video_metadata(video_id="abc123", api_key="test")
        snapshot = metadata.source_metadata
        self.assertEqual((snapshot["viewCount"], snapshot["likeCount"], snapshot["commentCount"]), (509500, 0, 47))
        self.assertEqual(snapshot["publishedAt"], "2026-10-27T00:00:00Z")
        self.assertNotIn("saveCount", snapshot)
        self.assertNotIn("comments", snapshot)
        get.assert_called_once()

    def test_description_is_delimited_after_unchanged_title_from_same_request(self):
        title = "  원문\n#제목태그  "
        for description in ("설명\n댓글로 자료 요청", "#해시태그만"):
            item = {"contentDetails": {"duration": "PT28S"}, "snippet": {"title": title, "description": description}}
            with self.subTest(description=description), patch(
                "src.platform.reference_intelligence.youtube_data_api.requests.get", return_value=_Response(200, {"items": [item]})
            ) as get:
                metadata = fetch_youtube_video_metadata(video_id="abc123", api_key="test")
            self.assertEqual(metadata.source_text, title + "\n\nBEGIN_YOUTUBE_DESCRIPTION\n" + description + "\nEND_YOUTUBE_DESCRIPTION")
            self.assertEqual(metadata.source_metadata["description"], description)
            get.assert_called_once()

    def test_description_does_not_replace_missing_invalid_or_blank_title(self):
        for title in (None, 123, "", " \n\t"):
            with self.subTest(title=title), patch(
                "src.platform.reference_intelligence.youtube_data_api.requests.get",
                return_value=_Response(200, {"items": [{"contentDetails": {"duration": "PT28S"},
                    "snippet": {"title": title, "description": "설명은 프로젝트 제목이 아님"}}]}),
            ):
                metadata = fetch_youtube_video_metadata(video_id="abc123", api_key="test")
            self.assertEqual(metadata.source_text, title if isinstance(title, str) else None)

    def test_missing_invalid_or_blank_description_keeps_title_only(self):
        for description in (None, 123, "", " \n\t"):
            with self.subTest(description=description), patch(
                "src.platform.reference_intelligence.youtube_data_api.requests.get",
                return_value=_Response(200, {"items": [{"contentDetails": {"duration": "PT28S"},
                    "snippet": {"title": " 원문 ", "description": description}}]}),
            ):
                metadata = fetch_youtube_video_metadata(video_id="abc123", api_key="test")
            self.assertEqual(metadata.source_text, " 원문 ")

    def test_description_cap_marks_partial_input_and_preserves_snapshot(self):
        for size in (4000, 4001):
            description = "가" * size
            with self.subTest(size=size), patch(
                "src.platform.reference_intelligence.youtube_data_api.requests.get",
                return_value=_Response(200, {"items": [{"contentDetails": {"duration": "PT28S"},
                    "snippet": {"title": "원문", "description": description}}]}),
            ):
                metadata = fetch_youtube_video_metadata(video_id="abc123", api_key="test")
            marker = " (partial; first 4000 characters)" if size > 4000 else ""
            self.assertEqual(metadata.source_text, "원문\n\nBEGIN_YOUTUBE_DESCRIPTION" + marker + "\n" + description[:4000] + "\nEND_YOUTUBE_DESCRIPTION")
            self.assertEqual(metadata.source_metadata["description"], description)

    def test_duration_only_does_not_add_source_text_even_if_snippet_returned(self):
        with patch("src.platform.reference_intelligence.youtube_data_api.requests.get", return_value=_Response(200, {
            "items": [{"contentDetails": {"duration": "PT28S"}, "snippet": {"title": "원문", "description": "설명"}}]
        })) as get:
            metadata = fetch_youtube_video_metadata(video_id="abc123", api_key="test", include_source_text=False)
        self.assertIsNone(metadata.source_text)
        self.assertEqual(get.call_args.kwargs["params"]["part"], "contentDetails,statistics")
        get.assert_called_once()

    def test_provider_timing_excludes_json_and_sanitizes_http_and_transport_errors(self):
        error = requests.Timeout("secret URL https://signed.example?token=secret")
        for response, expected_outcome, expected_type in (
            (_Response(200, {"items": [{"contentDetails": {"duration": "PT28S"}}]}), "success", None),
            (_Response(403, {"error": "secret body"}), "error", None),
            (error, "error", "Timeout"),
        ):
            with self.subTest(outcome=expected_outcome, error_type=expected_type), \
                 patch("src.platform.reference_intelligence.youtube_data_api.requests.get", side_effect=error if response is error else None, return_value=response), \
                 patch("src.platform.reference_intelligence.youtube_data_api.time.monotonic", side_effect=[1.0, 1.125]), \
                 self.assertLogs("BukaeWorker", level="INFO") as logs:
                if expected_outcome == "error":
                    with self.assertRaises(YouTubeDataApiError):
                        fetch_youtube_video_duration(video_id="abc123", api_key="secret-key", reference_analysis_id="analysis-1")
                else:
                    self.assertEqual(fetch_youtube_video_duration(video_id="abc123", api_key="secret-key", reference_analysis_id="analysis-1"), Decimal("28"))
            self.assertEqual(len(logs.records), 1)
            timing = logs.records[0]
            self.assertEqual((timing.provider, timing.operation, timing.platform), ("youtube", "videos.list", "YOUTUBE"))
            self.assertEqual((timing.elapsed_ms, timing.outcome, getattr(timing, "error_type", None)), (125.0, expected_outcome, expected_type))
            self.assertEqual(timing.reference_analysis_id, "analysis-1")
            serialized = BukaeJsonFormatter().format(timing)
            for sensitive in ("secret", "abc123", "signed.example"):
                self.assertNotIn(sensitive, serialized)

    def test_provider_timing_keeps_materializer_correlation_without_derived_analysis_id(self):
        response = _Response(200, {"items": [{"contentDetails": {"duration": "PT28S"}}]})
        with patch("src.platform.reference_intelligence.youtube_data_api.requests.get", return_value=response), \
             self.assertLogs("BukaeWorker", level="INFO") as logs:
            fetch_youtube_video_duration(video_id="abc123", api_key="secret-key", project_id="reference-analysis-1", benchmark_submission_id="reference-analysis-1")
        timing = logs.records[0]
        self.assertEqual((timing.project_id, timing.benchmark_submission_id), ("reference-analysis-1", "reference-analysis-1"))
        self.assertFalse(hasattr(timing, "reference_analysis_id"))
        self.assertNotIn("secret", BukaeJsonFormatter().format(timing))

    def test_does_not_fallback_to_gemini_key(self):
        with patch("src.platform.reference_intelligence.youtube_data_api.settings.youtube_data_api_key", ""), \
             patch("src.platform.reference_intelligence.youtube_data_api.settings.gemini_api_key", "gemini-test-key"), \
             patch("src.platform.reference_intelligence.youtube_data_api.requests.get") as get:
            with self.assertRaisesRegex(YouTubeDataApiError, "MISSING_CREDENTIAL"):
                fetch_youtube_video_duration(video_id="abc123")

        get.assert_not_called()

    def test_transient_response_is_fail_closed_and_retryable(self):
        response = _Response(503, {})
        with patch("src.platform.reference_intelligence.youtube_data_api.requests.get", return_value=response) as get:
            with self.assertRaises(YouTubeDataApiError) as raised:
                fetch_youtube_video_duration(video_id="abc123", api_key="test-key")

        self.assertTrue(raised.exception.retryable)
        self.assertEqual(raised.exception.category, "REQUEST_FAILED")
        self.assertEqual(get.call_count, 1)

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

    def test_rejects_empty_private_deleted_and_live_payloads(self):
        payloads = (
            {},
            {"items": []},
            {"items": [{"contentDetails": {"duration": "PT0S"}}]},
        )
        for payload in payloads:
            with self.subTest(payload=payload), patch(
                "src.platform.reference_intelligence.youtube_data_api.requests.get",
                return_value=_Response(200, payload),
            ):
                with self.assertRaises(YouTubeDataApiError) as raised:
                    fetch_youtube_video_duration(video_id="abc123", api_key="test-key")
                self.assertIn(raised.exception.category, {"VIDEO_UNAVAILABLE", "INVALID_DURATION"})

    def test_rejects_malformed_iso_duration(self):
        response = _Response(200, {"items": [{"contentDetails": {"duration": "not-a-duration"}}]})
        with patch("src.platform.reference_intelligence.youtube_data_api.requests.get", return_value=response):
            with self.assertRaisesRegex(YouTubeDataApiError, "INVALID_DURATION"):
                fetch_youtube_video_duration(video_id="abc123", api_key="test-key")

    def test_parses_days_hours_minutes_and_fractional_seconds_exactly(self):
        response = _Response(200, {"items": [{"contentDetails": {"duration": "P1DT2H3M4.125S"}}]})
        with patch("src.platform.reference_intelligence.youtube_data_api.requests.get", return_value=response):
            self.assertEqual(fetch_youtube_video_duration(video_id="abc123", api_key="test-key"), Decimal("93784.125"))

    def test_parses_iso_duration_without_seconds(self):
        response = _Response(200, {"items": [{"contentDetails": {"duration": "PT1M"}}]})
        with patch("src.platform.reference_intelligence.youtube_data_api.requests.get", return_value=response):
            self.assertEqual(fetch_youtube_video_duration(video_id="abc123", api_key="test-key"), Decimal("60"))


if __name__ == "__main__":
    unittest.main()
