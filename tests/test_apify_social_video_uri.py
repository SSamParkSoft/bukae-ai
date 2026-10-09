import unittest
import requests
from unittest.mock import patch

from src.platform.benchmark.apify_instagram_source import BenchmarkSourceProviderResponseError
from src.platform.benchmark.apify_social_video_uri import (
    cleanup_tiktok_kvs_record,
    parse_tiktok_kvs_download_addr,
    resolve_apify_external_video_uri,
)
from src.utils.settings import Settings
from src.utils.logging_config import BukaeJsonFormatter


class TikTokKvsUriTest(unittest.TestCase):
    def test_tiktok_actor_default(self):
        self.assertEqual(Settings.model_fields["apify_tiktok_actor_id"].default, "apidojo/tiktok-scraper-api")

    def test_resolver_sends_exact_platform_payloads(self):
        class Response:
            def raise_for_status(self): pass
            def json(self): return [{"videoUrl": "https://cdn.example/v.mp4", "videoDuration": 12.345}]
        with patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_instagram_max_total_charge_usd", 0.05), patch("src.platform.benchmark.apify_social_video_uri.requests.post", return_value=Response()) as post:
            selected = resolve_apify_external_video_uri(platform_type="INSTAGRAM", source_url="https://www.instagram.com/reel/x")
        self.assertEqual(selected.selected_field, "videoUrl")
        self.assertEqual(selected.uri, "https://cdn.example/v.mp4")
        self.assertEqual(post.call_args.kwargs["json"]["username"], ["https://www.instagram.com/reel/x"])
        self.assertFalse(post.call_args.kwargs["json"]["includeDownloadedVideo"])
        self.assertEqual(post.call_args.kwargs["params"], {"maxItems": "1", "clean": "true", "maxTotalChargeUsd": "0.05"})
        self.assertEqual(
            post.call_args.kwargs["headers"],
            {"Content-Type": "application/json", "Authorization": "Bearer token"},
        )

    def test_provider_timing_tracks_platform_and_submission_without_secrets(self):
        for platform in ("INSTAGRAM", "TIKTOK"):
            with self.subTest(platform=platform), \
                 patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "secret-token"), \
                 patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post, \
                 patch("src.platform.benchmark.apify_social_video_uri.time.monotonic", side_effect=[1.0, 1.125]), \
                 self.assertLogs("BukaeWorker", level="INFO") as logs:
                post.return_value.json.return_value = [{"videoUrl": "https://signed.example?token=secret", "videoDuration": 12, "video": {"url": "https://signed.example?token=secret", "duration": 12}}]
                resolve_apify_external_video_uri(platform_type=platform, source_url="https://source.example/secret", project_id="project-1", benchmark_submission_id="submission-1")
            timing = logs.records[0]
            self.assertEqual((timing.provider, timing.operation, timing.platform), ("apify", "run-sync-get-dataset-items", platform))
            self.assertEqual((timing.elapsed_ms, timing.outcome), (125.0, "success"))
            self.assertEqual((timing.project_id, timing.benchmark_submission_id), ("project-1", "submission-1"))
            self.assertNotIn("secret", BukaeJsonFormatter().format(timing))

    def test_provider_timing_preserves_transport_and_http_error_cause(self):
        for post_error in (True, False):
            error = requests.HTTPError("secret provider URL https://signed.example?token=secret")
            with self.subTest(post_error=post_error), \
                 patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "secret-token"), \
                 patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post, \
                 patch("src.platform.benchmark.apify_social_video_uri.time.monotonic", side_effect=[1.0, 1.25]), \
                 self.assertLogs("BukaeWorker", level="INFO") as logs, self.assertRaises(BenchmarkSourceProviderResponseError) as raised:
                if post_error:
                    post.side_effect = error
                else:
                    post.return_value.raise_for_status.side_effect = error
                resolve_apify_external_video_uri(platform_type="TIKTOK", source_url="https://source.example/secret")
            self.assertIs(raised.exception.__cause__, error)
            self.assertEqual(len(logs.records), 1)
            timing = logs.records[0]
            self.assertEqual((timing.elapsed_ms, timing.outcome, timing.error_type), (250.0, "error", "HTTPError"))
            self.assertNotIn("secret", BukaeJsonFormatter().format(timing))

    def test_instagram_uses_configured_run_budget(self):
        with patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_instagram_max_total_charge_usd", 0.1), patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post:
            post.return_value.json.return_value = [{"videoUrl": "https://cdn.example/v.mp4", "videoDuration": 12.345}]
            resolve_apify_external_video_uri(platform_type="INSTAGRAM", source_url="https://www.instagram.com/p/DbXurg5i3I8/")
        self.assertEqual(post.call_args.kwargs["params"]["maxTotalChargeUsd"], "0.1")

    def test_tiktok_uses_video_url_and_duration_with_exact_actor_payload(self):
        class Response:
            def raise_for_status(self): pass
            def json(self): return [{"id": "1", "video": {"url": "https://cdn.example/video.mp4?signature=sanitized", "duration": 120.8, "width": 576, "height": 1024}, "song": {"duration": 180}, "videoMeta": {"downloadAddr": "https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4", "duration": 12.0}, "mediaUrls": ["https://cdn.example/fallback.mp4"]}]
        with patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_tiktok_actor_id", "apidojo/tiktok-scraper-api"), patch("src.platform.benchmark.apify_social_video_uri.requests.post", return_value=Response()) as post:
            selected = resolve_apify_external_video_uri(platform_type="TIKTOK", source_url="https://www.tiktok.com/@a/video/1")
        self.assertEqual(selected.selected_field, "video.url")
        self.assertEqual(selected.uri, "https://cdn.example/video.mp4?signature=sanitized")
        self.assertEqual(selected.duration_seconds, 120.8)
        self.assertEqual((selected.kvs_store_id, selected.kvs_record_key), ("", ""))
        self.assertEqual(post.call_args.args[0], "https://api.apify.com/v2/acts/apidojo~tiktok-scraper-api/run-sync-get-dataset-items")
        self.assertEqual(post.call_args.kwargs["json"], {"startUrls": ["https://www.tiktok.com/@a/video/1"], "maxItems": 1})
        self.assertEqual(post.call_args.kwargs["params"], {"maxItems": "1", "clean": "true"})
        self.assertEqual(
            post.call_args.kwargs["headers"],
            {"Content-Type": "application/json", "Authorization": "Bearer token"},
        )

    def test_tiktok_rejects_invalid_response_shapes_and_old_fields(self):
        for data in (None, {}, {"0": {}}, [], [None], ["video"], [1], [True],
                     [{}], [{"video": None}], [{"video": []}], [{"video": "url"}],
                     [{"videoMeta": {"downloadAddr": "https://cdn.example/v.mp4", "duration": 12}, "mediaUrls": ["https://cdn.example/v.mp4"]}]):
            with self.subTest(data=data), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post:
                post.return_value.json.return_value = data
                with self.assertRaises(BenchmarkSourceProviderResponseError):
                    resolve_apify_external_video_uri(platform_type="TIKTOK", source_url="https://www.tiktok.com/@a/video/1")

    def test_tiktok_rejects_missing_or_invalid_video_duration_even_with_song_duration(self):
        for duration in (None, True, False, "12", 0, -1, 0.0009, float("nan"), float("inf"), float("-inf"), 180.001, [], {}):
            with self.subTest(duration=duration), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post:
                post.return_value.json.return_value = [{"video": {"url": "https://cdn.example/v.mp4", "duration": duration}, "song": {"duration": 12}}]
                with self.assertRaisesRegex(BenchmarkSourceProviderResponseError, "duration is invalid"):
                    resolve_apify_external_video_uri(platform_type="TIKTOK", source_url="https://www.tiktok.com/@a/video/1")
        with patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post:
            post.return_value.json.return_value = [{"video": {"url": "https://cdn.example/v.mp4"}, "song": {"duration": 12}}]
            with self.assertRaisesRegex(BenchmarkSourceProviderResponseError, "duration is invalid"):
                resolve_apify_external_video_uri(platform_type="TIKTOK", source_url="https://www.tiktok.com/@a/video/1")

    def test_tiktok_normalizes_numeric_video_duration(self):
        for raw, canonical in ((12, 12.0), (12.3459, 12.345), (180.0009, 180.0)):
            with self.subTest(raw=raw), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post:
                post.return_value.json.return_value = [{"video": {"url": "https://cdn.example/v.mp4", "duration": raw}}]
                self.assertEqual(resolve_apify_external_video_uri(platform_type="TIKTOK", source_url="https://www.tiktok.com/@a/video/1").duration_seconds, canonical)

    def test_tiktok_rejects_missing_and_non_https_video_urls(self):
        for url in (None, "", " ", 1, "http://cdn.example/v.mp4", "https:///v.mp4", "https://[invalid/v.mp4"):
            with self.subTest(url=url), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post:
                post.return_value.json.return_value = [{"video": {"url": url, "duration": 12}}]
                with self.assertRaises(BenchmarkSourceProviderResponseError):
                    resolve_apify_external_video_uri(platform_type="TIKTOK", source_url="https://www.tiktok.com/@a/video/1")
    def test_accepts_exact_kvs_mp4_path(self):
        self.assertEqual(
            parse_tiktok_kvs_download_addr(
                "https://api.apify.com/v2/key-value-stores/STORE1/records/video%20id.mp4"
            ),
            ("STORE1", "video id.mp4"),
        )

    def test_rejects_query_traversal_and_non_kvs_hosts(self):
        for value in (
            "https://api.apify.com/v2/key-value-stores/S/records/a.mp4?token=x",
            "https://api.apify.com/v2/key-value-stores/S/records/%2E%2E.mp4",
            "https://example.com/v2/key-value-stores/S/records/a.mp4",
        ):
            self.assertIsNone(parse_tiktok_kvs_download_addr(value))

    def test_cleanup_uses_bearer_and_treats_404_as_success(self):
        with patch("src.platform.benchmark.apify_social_video_uri.requests.delete") as delete:
            delete.return_value.status_code = 404
            cleanup_tiktok_kvs_record(store_id="STORE1", record_key="a b.mp4", token="secret")
        self.assertEqual(delete.call_args.kwargs["headers"], {"Authorization": "Bearer secret"})
        self.assertIn("a%20b.mp4", delete.call_args.args[0])
