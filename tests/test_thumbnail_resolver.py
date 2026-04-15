import unittest
from unittest.mock import Mock, patch

from src.pipeline.thumbnail_resolver import (
    extract_gallery_dl_thumbnail_candidates,
    extract_page_meta_image_candidates,
    extract_ytdlp_thumbnail_candidates,
)


class ThumbnailResolverTest(unittest.TestCase):
    def test_extract_ytdlp_thumbnail_candidates_preserves_direct_first(self):
        candidates = extract_ytdlp_thumbnail_candidates(
            {
                "thumbnail": "https://cdn.example/direct.jpg",
                "thumbnails": [
                    {"url": "https://cdn.example/small.webp", "width": 160, "height": 160},
                    {"url": "https://cdn.example/large.jpg", "width": 1280, "height": 720, "preference": 10},
                ],
            },
            platform="YouTube",
        )

        self.assertEqual(candidates[0].source, "ytdlp_thumbnail")
        self.assertEqual(candidates[0].url, "https://cdn.example/direct.jpg")
        self.assertIn("https://cdn.example/large.jpg", [candidate.url for candidate in candidates])

    def test_extract_ytdlp_thumbnail_candidates_dedupes_urls(self):
        candidates = extract_ytdlp_thumbnail_candidates(
            {
                "thumbnail": "https://cdn.example/same.jpg",
                "thumbnails": [{"url": "https://cdn.example/same.jpg", "width": 1000, "height": 1000}],
            },
            platform="TikTok",
        )

        self.assertEqual(len(candidates), 1)

    def test_extract_page_meta_image_candidates_reads_og_and_twitter_images(self):
        response = Mock()
        response.url = "https://example.com/post"
        response.text = """
            <html><head>
                <meta property="og:image" content="/og.jpg">
                <meta name="twitter:image" content="https://cdn.example/twitter.jpg">
            </head></html>
        """
        response.raise_for_status.return_value = None

        with patch("src.pipeline.thumbnail_resolver.requests.Session") as session_cls:
            session = session_cls.return_value
            session.get.return_value = response
            candidates = extract_page_meta_image_candidates("https://example.com/post", platform="Instagram")

        self.assertEqual(candidates[0].url, "https://example.com/og.jpg")
        self.assertEqual(candidates[1].url, "https://cdn.example/twitter.jpg")

    def test_extract_gallery_dl_thumbnail_candidates_reads_image_urls_from_json_dump(self):
        completed = Mock(
            returncode=0,
            stdout='{"display_url":"https://cdn.example/display.jpg","video_url":"https://cdn.example/video.mp4"}\n',
            stderr="",
        )
        with patch("src.pipeline.thumbnail_resolver.shutil.which", return_value="/usr/bin/gallery-dl"), \
             patch("src.pipeline.thumbnail_resolver.subprocess.run", return_value=completed):
            candidates = extract_gallery_dl_thumbnail_candidates(
                "https://www.instagram.com/reel/demo",
                platform="Instagram",
            )

        self.assertEqual(candidates[0].source, "gallery_dl_metadata")
        self.assertEqual(candidates[0].url, "https://cdn.example/display.jpg")


if __name__ == "__main__":
    unittest.main()
