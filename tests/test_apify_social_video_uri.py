import unittest
from unittest.mock import patch

from src.platform.benchmark.apify_social_video_uri import (
    cleanup_tiktok_kvs_record,
    parse_tiktok_kvs_download_addr,
    resolve_apify_external_video_uri,
)


class TikTokKvsUriTest(unittest.TestCase):
    def test_resolver_sends_exact_platform_payloads(self):
        class Response:
            def raise_for_status(self): pass
            def json(self): return [{"videoUrl": "https://cdn.example/v.mp4", "videoDuration": 12.345}]
        with patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.requests.post", return_value=Response()) as post:
            selected = resolve_apify_external_video_uri(platform_type="INSTAGRAM", source_url="https://www.instagram.com/reel/x")
        self.assertEqual(selected.selected_field, "videoUrl")
        self.assertFalse(post.call_args.kwargs["json"]["includeDownloadedVideo"])
        self.assertEqual(post.call_args.kwargs["params"], {"maxItems": "1", "clean": "true"})
        self.assertEqual(
            post.call_args.kwargs["headers"],
            {"Content-Type": "application/json", "Authorization": "Bearer token"},
        )

    def test_tiktok_prefers_kvs_download_addr(self):
        class Response:
            def raise_for_status(self): pass
            def json(self): return [{"videoMeta": {"downloadAddr": "https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4", "duration": 12.0}, "mediaUrls": ["https://cdn.example/fallback.mp4"]}]
        with patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "token"), patch("src.platform.benchmark.apify_social_video_uri.requests.post", return_value=Response()) as post:
            selected = resolve_apify_external_video_uri(platform_type="TIKTOK", source_url="https://www.tiktok.com/@a/video/1")
        self.assertEqual((selected.selected_field, selected.kvs_store_id), ("videoMeta.downloadAddr", "STORE1"))
        self.assertTrue(post.call_args.kwargs["json"]["shouldDownloadVideos"])
        self.assertNotIn("videoKvStoreIdOrName", post.call_args.kwargs["json"])
        self.assertEqual(post.call_args.kwargs["params"], {"maxItems": "1", "clean": "true"})
        self.assertEqual(
            post.call_args.kwargs["headers"],
            {"Content-Type": "application/json", "Authorization": "Bearer token"},
        )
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
