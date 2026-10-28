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
    def test_bounded_metadata_maps_sample_counts_and_missing_comments(self):
        from src.platform.reference_intelligence.source_metadata import collect_source_metadata
        snapshot = collect_source_metadata("TIKTOK", {
            "playCount": 509500, "diggCount": 9346, "commentCount": 47,
            "shareCount": 417, "collectCount": 1994, "text": "example caption",
            "commentsDatasetUrl": "https://must-not-retain.example", "authorMeta": {"name": "demo"},
        })
        self.assertEqual([snapshot[k] for k in ("viewCount", "likeCount", "commentCount", "shareCount", "saveCount")],
                         [509500, 9346, 47, 417, 1994])
        self.assertEqual(snapshot["viewCountSource"], "playCount")
        self.assertNotIn("comments", snapshot)
        self.assertNotIn("commentsDatasetUrl", snapshot)

    def test_bounded_metadata_preserves_zero_caps_comments_and_omits_bad_counts(self):
        from src.platform.reference_intelligence.source_metadata import collect_source_metadata, normalize_source_metadata
        item = {"videoPlayCount": 0, "videoViewCount": 99, "likesCount": True, "commentsCount": -1,
                "caption": "x" * 20001, "latestComments": [
                    {"id": str(i), "text": "c" * 2001, "likesCount": 0, "repliesCount": 2,
                     "ownerUsername": "demo", "replies": [{"text": "ignored"}]} for i in range(15)]}
        snapshot = collect_source_metadata("INSTAGRAM", item)
        self.assertEqual(snapshot["viewCount"], 0)
        self.assertNotIn("likeCount", snapshot)
        self.assertNotIn("commentCount", snapshot)
        self.assertEqual(snapshot["truncatedFields"], ["caption", "comments"])
        self.assertEqual(snapshot["comments"]["returnedCount"], 10)
        self.assertEqual(snapshot["comments"]["selection"], "LATEST")
        self.assertEqual(snapshot["comments"]["items"][0]["likeCount"], 0)
        self.assertTrue(snapshot["comments"]["items"][0]["textTruncated"])
        self.assertNotIn("replies", snapshot["comments"]["items"][0])
        self.assertEqual(normalize_source_metadata(snapshot), snapshot)
        for bad in (None, {}, {"schemaVersion": snapshot["schemaVersion"], "collectedAt": "bad"}):
            self.assertIsNone(normalize_source_metadata(bad))
        for bad in (False, -1, 1.2, 2**63, "1.5", "9" * 5000):
            result = collect_source_metadata("TIKTOK", {"playCount": bad})
            self.assertNotIn("viewCount", result)

    def test_metadata_utf8_budget_preserves_metrics_and_records_removed_sections(self):
        import json
        from src.platform.reference_intelligence.source_metadata import collect_source_metadata, normalize_source_metadata
        snapshot = collect_source_metadata("INSTAGRAM", {
            "videoPlayCount": None, "videoViewCount": 97663, "likesCount": 853, "commentsCount": 1971,
            "caption": "😀" * 20000, "latestComments": [{"text": "😀" * 2000} for _ in range(15)]})
        self.assertLessEqual(len(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode()), 128 * 1024)
        self.assertEqual(snapshot["viewCountSource"], "videoViewCount")
        self.assertEqual(snapshot["truncatedFields"], ["comments"])
        self.assertNotIn("comments", snapshot)
        self.assertEqual(normalize_source_metadata(snapshot), snapshot)
        empty = collect_source_metadata("INSTAGRAM", {"latestComments": []})
        self.assertEqual(empty["comments"]["items"], [])
        self.assertEqual(empty["comments"]["returnedCount"], 0)
        for optional in ({"description": "bad\x00text", "author": {"displayName": "bad\x00text"}, "comments": {"selection": "LATEST", "items": [{"text": "bad\x00text"}]}}, {"caption": "\ud800", "description": "\ud800", "author": {"displayName": "\ud800"}, "hashtags": ["\ud800"], "comments": {"selection": "LATEST", "items": [{"text": "\ud800"}]}}, {"viewCountSource": []}, {"truncatedFields": [{"bad": "value"}]}, {"comments": {"selection": [], "items": []}}):
            self.assertIsNotNone(normalize_source_metadata(empty | optional))

    def test_all_optional_string_caps_are_signaled_and_preserved_on_roundtrip(self):
        from src.platform.reference_intelligence.source_metadata import normalize_source_metadata
        snapshot = normalize_source_metadata({"schemaVersion": "reference-source-metadata.v1",
            "collectedAt": "2026-10-27T00:00:00Z", "viewCount": "0" * 5000 + "42",
            "author": {"id": "i" * 501, "username": "u" * 501, "displayName": "d" * 501},
            "hashtags": ["h" * 201], "comments": {"selection": "LATEST", "items": [{"id": "c" * 501,
                "text": "comment", "authorUsername": "u" * 501}]}})
        self.assertEqual(snapshot["viewCount"], 42)
        self.assertEqual(set(snapshot["truncatedFields"]), {"author.id", "author.username", "author.displayName", "hashtags", "comments"})
        self.assertEqual(len(snapshot["author"]["id"]), 500)
        self.assertEqual(len(snapshot["hashtags"][0]), 200)
        self.assertEqual(len(snapshot["comments"]["items"][0]["id"]), 500)
        self.assertEqual(normalize_source_metadata(snapshot), snapshot)
        zero = normalize_source_metadata(snapshot | {"viewCount": "0" * 5000})
        self.assertEqual(zero["viewCount"], 0)

    def test_unpersistable_optional_strings_are_omitted_without_losing_metrics(self):
        from src.platform.reference_intelligence.source_metadata import normalize_source_metadata
        for bad in ("bad\x00text", "\ud800"):
            snapshot = normalize_source_metadata({"schemaVersion": "reference-source-metadata.v1",
                "collectedAt": "2026-10-27T00:00:00Z", "viewCount": 0, "description": bad,
                "author": {"displayName": bad}, "hashtags": [bad],
                "comments": {"selection": "LATEST", "items": [{"text": bad}]}})
            self.assertEqual(snapshot["viewCount"], 0)
            self.assertNotIn("description", snapshot)
            self.assertNotIn("author", snapshot)
            self.assertEqual(snapshot["hashtags"], [])
            self.assertEqual(snapshot["comments"]["items"], [])

    def test_source_text_uses_exact_provider_field_and_preserves_raw_string(self):
        for platform, field in (("INSTAGRAM", "caption"), ("TIKTOK", "text")):
            for text in ("  원문\n#태그  ", "", None, 12, ["text"]):
                item = {"videoUrl": "https://cdn.example/v.mp4", "videoDuration": 12,
                        "videoMeta": {"downloadAddr": "https://api.apify.com/v2/key-value-stores/S/records/a.mp4", "duration": 12},
                        field: text, "title": "must not use"}
                with self.subTest(platform=platform, text=text), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_tiktok_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post:
                    post.return_value.json.return_value = [item]
                    source = resolve_apify_external_video_uri(platform_type=platform, source_url="https://source.example/video")
                    self.assertEqual(source.source_text, text if isinstance(text, str) else None)
                    post.assert_called_once()

    def test_item_restrictions_are_classified_before_url_selection(self):
        description = "Restricted access, only partial data available. Reason: This content is age-restricted based on your age or account settings."
        cases = [
            ({"error": "restricted_page", "errorDescription": description}, "SOURCE_AGE_RESTRICTED"),
            ({"error": " RESTRICTED_PAGE ", "errorDescription": description.upper()}, "SOURCE_AGE_RESTRICTED"),
            ({"error": "restricted_page", "errorDescription": "Restricted access"}, "SOURCE_ACCESS_RESTRICTED"),
            ({"error": "restricted_page"}, "SOURCE_ACCESS_RESTRICTED"),
            ({"error": "restricted_page", "errorDescription": [description]}, "SOURCE_ACCESS_RESTRICTED"),
            ({"error": "restricted_page", "errorDescription": {"reason": description}}, "SOURCE_ACCESS_RESTRICTED"),
        ]
        from src.platform.benchmark.source_materializer import BenchmarkSourceAccessRestrictedError
        for platform in ("INSTAGRAM", "TIKTOK"):
            for item, code in cases:
                with self.subTest(platform=platform, item=item), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_tiktok_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post:
                    post.return_value.json.return_value = [item]
                    with self.assertRaises(BenchmarkSourceAccessRestrictedError) as raised:
                        resolve_apify_external_video_uri(platform_type=platform, source_url="https://source.example/video")
                    self.assertEqual(raised.exception.code, code)
                    self.assertFalse(raised.exception.retryable)
                    self.assertNotIn(description, str(raised.exception))
                    self.assertNotIn("errorDescription", vars(raised.exception))

    def test_unknown_or_malformed_item_error_stays_generic(self):
        for error in ("unknown_error", {"type": "restricted_page"}, ["restricted_page"], True, 123):
            with self.subTest(error=error), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post:
                post.return_value.json.return_value = [{"error": error, "errorDescription": "This content is age-restricted", "videoUrl": "https://cdn.example/v.mp4", "videoDuration": 12}]
                with self.assertRaises(BenchmarkSourceProviderResponseError) as raised:
                    resolve_apify_external_video_uri(platform_type="INSTAGRAM", source_url="https://source.example/video")
                self.assertNotIn("age-restricted", str(raised.exception))

    def test_tiktok_actor_default(self):
        self.assertEqual(Settings.model_fields["apify_tiktok_actor_id"].default, "clockworks/tiktok-scraper")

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
                 patch("src.platform.benchmark.apify_social_video_uri.settings.apify_tiktok_token", "tiktok-secret-token", create=True), \
                 patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post, \
                 patch("src.platform.benchmark.apify_social_video_uri.time.monotonic", side_effect=[1.0, 1.125]), \
                 self.assertLogs("BukaeWorker", level="INFO") as logs:
                post.return_value.json.return_value = [{"videoUrl": "https://signed.example?token=secret", "videoDuration": 12, "videoMeta": {"downloadAddr": "https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4", "duration": 12}}]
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
                 patch("src.platform.benchmark.apify_social_video_uri.settings.apify_tiktok_token", "tiktok-secret-token", create=True), \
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

    def _resolve_tiktok(self, data):
        with patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "instagram-token"), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_tiktok_token", "tiktok-token", create=True), patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post, patch("src.platform.benchmark.apify_social_video_uri.requests.delete") as delete:
            delete.return_value.status_code = 204
            post.return_value.json.return_value = data
            selected = resolve_apify_external_video_uri(platform_type="TIKTOK", source_url="https://www.tiktok.com/@a/video/1")
        return selected, post

    def test_tiktok_uses_clockworks_kvs_duration_and_separate_token(self):
        selected, post = self._resolve_tiktok([{
            "videoMeta": {"downloadAddr": "https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4", "duration": 12.3459},
            "video": {"url": "https://cdn.example/old.mp4", "duration": 120},
            "mediaUrls": ["https://api.apify.com/v2/key-value-stores/OTHER/records/b.mp4"],
        }])
        self.assertEqual(selected.selected_field, "videoMeta.downloadAddr")
        self.assertEqual(selected.uri, "https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4")
        self.assertEqual(selected.duration_seconds, 12.345)
        self.assertEqual((selected.kvs_store_id, selected.kvs_record_key), ("STORE1", "a.mp4"))
        self.assertEqual(post.call_args.args[0], "https://api.apify.com/v2/acts/clockworks~tiktok-scraper/run-sync-get-dataset-items")
        self.assertEqual(post.call_args.kwargs["json"], {
            "postURLs": ["https://www.tiktok.com/@a/video/1"], "resultsPerPage": 1,
            "scrapeRelatedVideos": False, "shouldDownloadVideos": True,
            "shouldDownloadCovers": False, "shouldDownloadSlideshowImages": False,
            "shouldDownloadAvatars": False, "shouldDownloadMusicCovers": False,
            "downloadSubtitlesOptions": "NEVER_DOWNLOAD_SUBTITLES", "commentsPerPost": 0,
            "topLevelCommentsPerPost": 0, "maxRepliesPerComment": 0,
        })
        self.assertEqual(post.call_args.kwargs["params"], {"maxItems": "1", "clean": "true"})
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer tiktok-token")

    def test_tiktok_missing_token_never_uses_instagram_token(self):
        with patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "instagram-token"), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_tiktok_token", "", create=True), patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post:
            with self.assertRaisesRegex(BenchmarkSourceProviderResponseError, "token is not configured"):
                resolve_apify_external_video_uri(platform_type="TIKTOK", source_url="https://www.tiktok.com/@a/video/1")
            post.assert_not_called()

    def test_tiktok_media_fallback_requires_its_own_public_kvs_identity(self):
        for download_addr in (None, "https://cdn.example/v.mp4", "https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4?token=secret"):
            with self.subTest(download_addr=download_addr):
                selected, _ = self._resolve_tiktok([{"videoMeta": {"downloadAddr": download_addr, "duration": 12}, "mediaUrls": ["https://api.apify.com/v2/key-value-stores/STORE2/records/b.mp4"]}])
                self.assertEqual(selected.selected_field, "mediaUrls[0]")
                self.assertEqual((selected.kvs_store_id, selected.kvs_record_key), ("STORE2", "b.mp4"))

    def test_tiktok_rejects_invalid_response_shapes_and_old_fields(self):
        for data in (None, {}, {"0": {}}, [], [None], ["video"], [1], [True], [{}],
                     [{"videoMeta": None}], [{"videoMeta": []}], [{"videoMeta": "url"}],
                     [{"video": {"url": "https://cdn.example/v.mp4", "duration": 12}}]):
            with self.subTest(data=data), self.assertRaises(BenchmarkSourceProviderResponseError):
                self._resolve_tiktok(data)

    def test_tiktok_rejects_missing_or_invalid_video_duration_even_with_song_duration(self):
        for duration in (None, True, False, "12", 0, -1, 0.0009, float("nan"), float("inf"), float("-inf"), 180.001, [], {}):
            with self.subTest(duration=duration), self.assertRaisesRegex(BenchmarkSourceProviderResponseError, "duration is invalid"):
                self._resolve_tiktok([{"videoMeta": {"downloadAddr": "https://api.apify.com/v2/key-value-stores/S/records/a.mp4", "duration": duration}, "song": {"duration": 12}}])

    def test_tiktok_invalid_duration_cleans_known_kvs_with_dedicated_token(self):
        for duration in (None, True, "12", 0, float("nan"), 180.001):
            for field in ("downloadAddr", "mediaUrls"):
                with self.subTest(duration=duration, field=field), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "instagram-token"), patch("src.platform.benchmark.apify_social_video_uri.settings.apify_tiktok_token", "tiktok-token"), patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post, patch("src.platform.benchmark.apify_social_video_uri.requests.delete") as delete:
                    item = {"videoMeta": {"duration": duration}}
                    uri = "https://api.apify.com/v2/key-value-stores/STORE1/records/a%20b.mp4"
                    if field == "downloadAddr":
                        item["videoMeta"]["downloadAddr"] = uri
                    else:
                        item["mediaUrls"] = [uri]
                    post.return_value.json.return_value = [item]
                    delete.return_value.status_code = 204
                    with self.assertRaisesRegex(BenchmarkSourceProviderResponseError, "duration is invalid"):
                        resolve_apify_external_video_uri(platform_type="TIKTOK", source_url="https://www.tiktok.com/@a/video/1")
                    delete.assert_called_once_with(uri, headers={"Authorization": "Bearer tiktok-token"}, timeout=15.0)

    def test_tiktok_normalizes_numeric_video_duration(self):
        for raw, canonical in ((12, 12.0), (12.3459, 12.345), (180.0009, 180.0)):
            with self.subTest(raw=raw):
                selected, _ = self._resolve_tiktok([{"videoMeta": {"downloadAddr": "https://api.apify.com/v2/key-value-stores/S/records/a.mp4", "duration": raw}}])
                self.assertEqual(selected.duration_seconds, canonical)

    def test_tiktok_rejects_non_public_kvs_video_urls(self):
        for url in (None, "", " ", 1, "http://api.apify.com/v2/key-value-stores/S/records/a.mp4", "https:///v.mp4", "https://[invalid/v.mp4", "https://cdn.example/v.mp4", "https://api.apify.com/v2/key-value-stores/S/records/a.mp4?token=secret", "https://api.apify.com:bad/v2/key-value-stores/S/records/a.mp4"):
            with self.subTest(url=url), self.assertRaises(BenchmarkSourceProviderResponseError):
                self._resolve_tiktok([{"videoMeta": {"downloadAddr": url, "duration": 12}, "mediaUrls": [url]}])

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
