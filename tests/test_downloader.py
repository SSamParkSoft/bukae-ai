import tempfile
import unittest
import json
from pathlib import Path
from unittest.mock import Mock, patch

from src.pipeline import downloader


class DownloaderTest(unittest.TestCase):
    def test_platform_for_url_detects_supported_platforms(self):
        self.assertEqual(downloader._platform_for_url("https://www.instagram.com/reel/abc"), "Instagram")
        self.assertEqual(downloader._platform_for_url("https://www.tiktok.com/@demo/video/1"), "TikTok")
        self.assertEqual(downloader._platform_for_url("https://www.youtube.com/watch?v=abc"), "YouTube")

    def test_resolve_gallery_dl_cookies_prefers_existing_file(self):
        with tempfile.NamedTemporaryFile() as temp_file:
            with patch.object(downloader.settings, "instagram_cookies_file", temp_file.name):
                self.assertEqual(downloader._resolve_gallery_dl_cookies_file("Instagram"), temp_file.name)

    def test_resolve_youtube_cookies_prefers_existing_file(self):
        with tempfile.NamedTemporaryFile() as temp_file:
            with patch.object(downloader.settings, "youtube_cookies_file", temp_file.name):
                self.assertEqual(downloader._resolve_youtube_cookies_file(), temp_file.name)

    def test_discover_downloaded_gallery_file_from_stdout(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            video_path = Path(temp_dir) / "clip.mp4"
            video_path.write_bytes(b"video")
            discovered = downloader._discover_downloaded_gallery_file(temp_dir, "clip", f"{video_path}\n")
        self.assertEqual(discovered, str(video_path))

    def test_discover_downloaded_gallery_file_falls_back_to_directory_scan(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            nested_dir = Path(temp_dir) / "nested"
            nested_dir.mkdir()
            video_path = nested_dir / "clip.webm"
            video_path.write_bytes(b"video")
            discovered = downloader._discover_downloaded_gallery_file(temp_dir, "clip", "")
        self.assertEqual(discovered, str(video_path))

    def test_download_video_routes_instagram_to_gallery_dl(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = str(Path(temp_dir) / "video.mp4")
            with patch("src.pipeline.downloader._handle_gallery_dl") as gallery_mock, \
                 patch("src.pipeline.downloader._normalize_video_format", side_effect=lambda path: path):
                gallery_mock.side_effect = lambda url, path, platform: Path(path).write_bytes(b"video")
                result = downloader.download_video("https://www.instagram.com/reel/demo", output_path)

        gallery_mock.assert_called_once()
        self.assertEqual(result, output_path)

    def test_download_video_routes_youtube_to_ytdlp(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = str(Path(temp_dir) / "video.mp4")
            with patch("src.pipeline.downloader._download_with_ytdlp") as ytdlp_mock, \
                 patch("src.pipeline.downloader._normalize_video_format", side_effect=lambda path: path):
                ytdlp_mock.side_effect = lambda url, path: Path(path).write_bytes(b"video")
                result = downloader.download_video("https://www.youtube.com/watch?v=demo", output_path)

        ytdlp_mock.assert_called_once()
        self.assertEqual(result, output_path)

    def test_normalize_video_format_returns_original_when_ffmpeg_fails(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "source.mp4"
            input_path.write_bytes(b"video")
            with patch("src.pipeline.downloader.subprocess.run", side_effect=downloader.subprocess.CalledProcessError(1, ["ffmpeg"])):
                normalized = downloader._normalize_video_format(str(input_path))
        self.assertEqual(normalized, str(input_path))

    def test_download_with_ytdlp_configures_expected_format(self):
        completed = Mock(returncode=0, stdout="", stderr="")
        with patch("src.pipeline.downloader.subprocess.run", return_value=completed) as run_mock, \
             patch("src.pipeline.downloader.shutil.which", return_value=None):
            downloader._download_with_ytdlp("https://www.youtube.com/watch?v=demo", "/tmp/demo.mp4")

        cmd = run_mock.call_args.args[0]
        self.assertIn("--format", cmd)
        self.assertIn(downloader.YTDLP_SAFE_YOUTUBE_FORMAT, cmd)
        self.assertIn("https://www.youtube.com/watch?v=demo", cmd)

    def test_extract_metadata_with_ytdlp_parses_source_metadata(self):
        completed = Mock(
            returncode=0,
            stdout=json.dumps(
                {
                    "title": "Demo reel",
                    "uploader": "creator",
                    "duration": 28.7,
                    "thumbnail": "https://cdn.example/thumb.jpg",
                    "like_count": 10,
                    "comment_count": 3,
                    "view_count": 99,
                    "extractor": "Instagram",
                }
            ),
            stderr="",
        )

        with patch("src.pipeline.downloader.subprocess.run", return_value=completed), \
             patch("src.pipeline.downloader.shutil.which", return_value=None):
            metadata = downloader._extract_metadata_with_ytdlp(
                "https://www.instagram.com/reel/demo",
                platform="Instagram",
            )
            result = downloader._source_download_result_from_metadata(
                url="https://www.instagram.com/reel/demo",
                platform="Instagram",
                output_path="/tmp/demo.mp4",
                metadata=metadata,
            )

        self.assertEqual(result.title, "Demo reel")
        self.assertEqual(result.thumbnail_url, "https://cdn.example/thumb.jpg")
        self.assertEqual(result.thumbnail_candidates[0]["source"], "ytdlp_thumbnail")
        self.assertEqual(result.comment_count, 3)

    def test_download_video_with_metadata_keeps_download_success_when_metadata_is_empty(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = str(Path(temp_dir) / "video.mp4")
            with patch("src.pipeline.downloader._extract_metadata_with_ytdlp", return_value={}), \
                 patch("src.pipeline.downloader.resolve_thumbnail_candidates", return_value=[]), \
                 patch("src.pipeline.downloader.download_video") as download_mock:
                def fake_download(url, path):
                    Path(path).write_bytes(b"video")
                    return path

                download_mock.side_effect = fake_download
                result = downloader.download_video_with_metadata("https://www.youtube.com/watch?v=demo", output_path)

        self.assertEqual(result.local_video_path, output_path)
        self.assertEqual(result.title, "")

    def test_source_download_result_public_dict_omits_thumbnail_candidate_local_paths(self):
        result = downloader.SourceDownloadResult(
            source_url="https://example.com/video",
            platform_type="YouTube",
            local_video_path="/tmp/video.mp4",
            thumbnail_candidates=[
                {
                    "source": "ytdlp_written_thumbnail",
                    "local_path": "/tmp/private-thumb.jpg",
                    "priority": 45,
                }
            ],
        )

        public = result.to_public_dict()

        self.assertNotIn("local_path", public["thumbnail_candidates"][0])

    def test_download_with_ytdlp_applies_cookiefile_when_available(self):
        completed = Mock(returncode=0, stdout="", stderr="")
        with tempfile.NamedTemporaryFile() as temp_file:
            with patch("src.pipeline.downloader.subprocess.run", return_value=completed) as run_mock, \
                 patch.object(downloader.settings, "youtube_cookies_file", temp_file.name), \
                 patch("src.pipeline.downloader.shutil.which", return_value=None):
                downloader._download_with_ytdlp("https://www.youtube.com/watch?v=demo", "/tmp/demo.mp4")

        cmd = run_mock.call_args.args[0]
        self.assertIn("--cookies", cmd)
        self.assertIn(temp_file.name, cmd)

    def test_download_with_ytdlp_enables_js_runtime_when_node_exists(self):
        completed = Mock(returncode=0, stdout="", stderr="")
        with patch("src.pipeline.downloader.subprocess.run", return_value=completed) as run_mock, \
             patch("src.pipeline.downloader.shutil.which", return_value="/opt/node/bin/node"):
            downloader._download_with_ytdlp("https://www.youtube.com/watch?v=demo", "/tmp/demo.mp4")

        cmd = run_mock.call_args.args[0]
        self.assertIn("--js-runtimes", cmd)
        self.assertIn("node:/opt/node/bin/node", cmd)
        self.assertIn("--remote-components", cmd)
        self.assertIn("ejs:github", cmd)

    def test_download_with_ytdlp_raises_authentication_required_error_for_youtube_bot_block(self):
        completed = Mock(
            returncode=1,
            stdout="",
            stderr=(
                "ERROR: [youtube] demo: Sign in to confirm you're not a bot. "
                "Use --cookies-from-browser or --cookies for the authentication."
            ),
        )
        with patch("src.pipeline.downloader.subprocess.run", return_value=completed), \
             patch("src.pipeline.downloader.shutil.which", return_value=None):
            with self.assertRaises(downloader.DownloadAuthenticationRequiredError):
                downloader._download_with_ytdlp("https://www.youtube.com/watch?v=demo", "/tmp/demo.mp4")

    def test_download_with_ytdlp_raises_authentication_required_error_for_reload_block(self):
        completed = Mock(
            returncode=1,
            stdout="",
            stderr="ERROR: [youtube] demo: The page needs to be reloaded.",
        )
        with patch("src.pipeline.downloader.subprocess.run", return_value=completed), \
             patch("src.pipeline.downloader.shutil.which", return_value=None):
            with self.assertRaises(downloader.DownloadAuthenticationRequiredError):
                downloader._download_with_ytdlp("https://www.youtube.com/watch?v=demo", "/tmp/demo.mp4")

    def test_handle_gallery_dl_raises_authentication_required_error_for_instagram_login_redirect(self):
        completed = Mock(
            returncode=4,
            stdout="",
            stderr="[instagram][error] HTTP redirect to login page (https://www.instagram.com/accounts/login/)",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = str(Path(temp_dir) / "video.mp4")
            with patch("src.pipeline.downloader.subprocess.run", return_value=completed):
                with self.assertRaises(downloader.DownloadAuthenticationRequiredError):
                    downloader._handle_gallery_dl(
                        "https://www.instagram.com/reel/demo",
                        output_path,
                        platform="Instagram",
                    )


if __name__ == "__main__":
    unittest.main()
