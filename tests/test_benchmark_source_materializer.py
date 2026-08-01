import asyncio
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from src.platform.benchmark.apify_instagram_source import (
    BenchmarkSourceProviderAuthenticationError,
    BenchmarkSourceProviderBillingError,
)
from src.platform.benchmark.engines.base import BenchmarkAnalysisEngineContext
from src.platform.benchmark.engines.gemini_direct_engine import (
    GeminiDirectAnalysisResponseError,
    GeminiDirectBenchmarkAnalysisEngine,
    _benchmark_analysis_thinking_config,
)
from src.platform.benchmark.engines.gemini_transcript_extraction_runner import transcript_failure_status
from src.platform.benchmark.source_materializer import (
    BENCHMARK_SOURCE_TOO_LONG_MESSAGE,
    BenchmarkSourceAuthenticationError,
    BenchmarkSourceDownloadTimeoutError,
    BenchmarkSourceDurationExceededError,
    BenchmarkSourceProbeTimeoutError,
    BenchmarkSourceUnsupportedUrlError,
    PreparedBenchmarkSource,
    _validate_single_content_url,
    build_gallery_dl_command,
    build_yt_dlp_download_command,
    prepare_benchmark_source,
    requires_local_video_upload,
)
from src.platform.benchmark.source_video_assets import BenchmarkSourceVideoAsset


class FakeResponse:
    def __init__(self, status_code=200, payload=None, chunks=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self._chunks = chunks or []
        self.text = text

    def json(self):
        if isinstance(self._payload, BaseException):
            raise self._payload
        return self._payload

    def iter_content(self, chunk_size=1024):
        yield from self._chunks

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False


class BenchmarkSourceMaterializerTest(unittest.TestCase):
    def test_requires_local_video_upload_for_instagram_and_tiktok(self):
        self.assertTrue(
            requires_local_video_upload(
                source_url="https://www.instagram.com/reel/demo/",
                platform_type="",
            )
        )
        self.assertTrue(
            requires_local_video_upload(
                source_url="https://www.tiktok.com/@demo/video/1",
                platform_type="TIKTOK",
            )
        )
        self.assertFalse(
            requires_local_video_upload(
                source_url="https://www.youtube.com/shorts/demo",
                platform_type="YOUTUBE",
            )
        )

    def test_prepare_youtube_channel_url_fails_before_ytdlp_probe(self):
        with patch("src.platform.benchmark.source_materializer.subprocess.run") as run:
            with self.assertRaisesRegex(BenchmarkSourceUnsupportedUrlError, "benchmark_source_invalid_url_type"):
                prepare_benchmark_source(
                    source_url="https://www.youtube.com/@gugugaga-0oo0",
                    platform_type="YOUTUBE",
                    project_id="project",
                    benchmark_submission_id="submission",
                )

        run.assert_not_called()

    def test_prepare_youtube_lookalike_host_fails_before_ytdlp_probe(self):
        with patch("src.platform.benchmark.source_materializer.subprocess.run") as run:
            with self.assertRaisesRegex(BenchmarkSourceUnsupportedUrlError, "benchmark_source_invalid_url_type"):
                prepare_benchmark_source(
                    source_url="https://notyoutube.com/watch?v=abcd1234",
                    platform_type="YOUTUBE",
                    project_id="project",
                    benchmark_submission_id="submission",
                )

        run.assert_not_called()

    def test_instagram_reels_url_is_accepted_as_single_content_url(self):
        _validate_single_content_url(
            "https://www.instagram.com/reels/DZKc-i7xxw8/",
            platform_type="INSTAGRAM",
        )

    def test_instagram_profile_reels_tab_is_rejected_as_channel_url(self):
        with self.assertRaisesRegex(BenchmarkSourceUnsupportedUrlError, "benchmark_source_invalid_url_type"):
            _validate_single_content_url(
                "https://www.instagram.com/iowe.uu/reels/",
                platform_type="INSTAGRAM",
            )

    def test_build_gallery_dl_command_includes_platform_cookie_file(self):
        with patch(
            "src.platform.benchmark.source_materializer.settings.instagram_cookies_file",
            "/tmp/instagram-cookies.txt",
        ):
            command = build_gallery_dl_command(
                source_url="https://www.instagram.com/reel/demo/",
                platform_type="INSTAGRAM",
                output_dir=Path("/tmp/out"),
            )

        self.assertEqual(command[:5], ["gallery-dl", "--dest", "/tmp/out", "--filename", "source.{extension}"])
        self.assertIn("--cookies", command)
        self.assertIn("/tmp/instagram-cookies.txt", command)

    def test_build_gallery_dl_command_accepts_explicit_no_cookie_override(self):
        with patch(
            "src.platform.benchmark.source_materializer.settings.tiktok_cookies_file",
            "/tmp/tiktok-cookies.txt",
        ):
            command = build_gallery_dl_command(
                source_url="https://www.tiktok.com/@demo/video/1",
                platform_type="TIKTOK",
                output_dir=Path("/tmp/out"),
                cookies_file="",
            )

        self.assertNotIn("--cookies", command)
        self.assertNotIn("/tmp/tiktok-cookies.txt", command)

    def test_build_yt_dlp_download_command_includes_platform_cookie_file(self):
        with patch(
            "src.platform.benchmark.source_materializer.settings.instagram_cookies_file",
            "/tmp/instagram-cookies.txt",
        ):
            command = build_yt_dlp_download_command(
                source_url="https://www.instagram.com/reel/demo/",
                platform_type="INSTAGRAM",
                output_dir=Path("/tmp/out"),
            )

        self.assertEqual(command[:5], ["yt-dlp", "--no-playlist", "--paths", "/tmp/out", "--output"])
        self.assertIn("--cookies", command)
        self.assertIn("/tmp/instagram-cookies.txt", command)

    def test_build_yt_dlp_download_command_accepts_explicit_no_cookie_override(self):
        with patch(
            "src.platform.benchmark.source_materializer.settings.tiktok_cookies_file",
            "/tmp/tiktok-cookies.txt",
        ):
            command = build_yt_dlp_download_command(
                source_url="https://www.tiktok.com/@demo/video/1",
                platform_type="TIKTOK",
                output_dir=Path("/tmp/out"),
                cookies_file="",
            )

        self.assertNotIn("--cookies", command)
        self.assertNotIn("/tmp/tiktok-cookies.txt", command)

    def test_prepare_instagram_source_downloads_video_file(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            def fake_run(*args, **kwargs):
                command = args[0]
                if command[0] == "ffprobe":
                    return SimpleNamespace(returncode=0, stdout='{"format":{"duration":"42.5"}}')
                output_file = Path(tmp_dir) / "benchmark_sources" / "project" / "submission" / "source.mp4"
                output_file.parent.mkdir(parents=True, exist_ok=True)
                output_file.write_bytes(b"video")
                return SimpleNamespace(returncode=0)

            with patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.instagram_source_provider", "local"), \
                 patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run):
                prepared = prepare_benchmark_source(
                    source_url="https://www.instagram.com/reel/demo/",
                    platform_type="INSTAGRAM",
                    project_id="project",
                    benchmark_submission_id="submission",
                )

        self.assertEqual(prepared.mode, "downloaded-video")
        self.assertEqual(prepared.mime_type, "video/mp4")
        self.assertEqual(prepared.duration_sec, 42.5)
        self.assertTrue(str(prepared.file_uri).endswith("source.mp4"))

    def test_prepare_instagram_source_falls_back_to_yt_dlp_when_gallery_dl_fails(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            work_dir = Path(tmp_dir) / "benchmark_sources" / "project" / "submission"
            commands: list[str] = []

            def fake_run(*args, **kwargs):
                command = args[0]
                commands.append(command[0])
                if command[0] == "gallery-dl":
                    raise subprocess.CalledProcessError(4, command, stderr="[instagram][error] transient extractor error")
                if command[0] == "yt-dlp":
                    output_file = work_dir / "source.mp4"
                    output_file.parent.mkdir(parents=True, exist_ok=True)
                    output_file.write_bytes(b"video")
                    return SimpleNamespace(returncode=0, stdout="")
                if command[0] == "ffprobe":
                    return SimpleNamespace(returncode=0, stdout='{"format":{"duration":"12.0"}}')
                raise AssertionError(command)

            with patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.instagram_source_provider", "local"), \
                 patch("src.platform.benchmark.source_materializer.settings.benchmark_local_download_providers", "gallery-dl,yt-dlp"), \
                 patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run):
                prepared = prepare_benchmark_source(
                    source_url="https://www.instagram.com/reel/demo/",
                    platform_type="INSTAGRAM",
                    project_id="project",
                    benchmark_submission_id="submission",
                )

        self.assertEqual(commands[:3], ["gallery-dl", "yt-dlp", "ffprobe"])
        self.assertEqual(prepared.mode, "downloaded-video")
        self.assertEqual(prepared.duration_sec, 12.0)

    def test_prepare_tiktok_source_tries_without_cookies_before_cookie_retry(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            work_dir = Path(tmp_dir) / "benchmark_sources" / "project" / "submission"
            cookie_file = Path(tmp_dir) / "tiktok_cookies.txt"
            cookie_file.write_text("# Netscape HTTP Cookie File\n.tiktok.com\tTRUE\t/\tTRUE\t1\tsid_tt\tabc\n")
            commands: list[list[str]] = []

            def fake_run(*args, **kwargs):
                command = args[0]
                commands.append(command)
                if command[0] == "gallery-dl" and "--cookies" not in command:
                    raise subprocess.CalledProcessError(
                        4,
                        command,
                        stderr="[tiktok][error] authentication required",
                    )
                if command[0] == "gallery-dl":
                    output_file = work_dir / "source.mp4"
                    output_file.parent.mkdir(parents=True, exist_ok=True)
                    output_file.write_bytes(b"video")
                    return SimpleNamespace(returncode=0, stdout="")
                if command[0] == "ffprobe":
                    return SimpleNamespace(returncode=0, stdout='{"format":{"duration":"8.5"}}')
                raise AssertionError(command)

            with patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.benchmark_local_download_providers", "gallery-dl"), \
                 patch("src.platform.benchmark.source_materializer.settings.tiktok_cookies_file", str(cookie_file)), \
                 patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run):
                prepared = prepare_benchmark_source(
                    source_url="https://www.tiktok.com/@demo/video/1",
                    platform_type="TIKTOK",
                    project_id="project",
                    benchmark_submission_id="submission",
                )

        self.assertEqual([command[0] for command in commands], ["gallery-dl", "gallery-dl", "ffprobe"])
        self.assertNotIn("--cookies", commands[0])
        self.assertIn("--cookies", commands[1])
        self.assertIn(str(cookie_file), commands[1])
        self.assertEqual(prepared.mode, "downloaded-video")
        self.assertEqual(prepared.duration_sec, 8.5)

    def test_prepare_tiktok_source_exhausts_no_cookie_providers_before_cookie_retry(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            work_dir = Path(tmp_dir) / "benchmark_sources" / "project" / "submission"
            cookie_file = Path(tmp_dir) / "tiktok_cookies.txt"
            cookie_file.write_text("# Netscape HTTP Cookie File\n.tiktok.com\tTRUE\t/\tTRUE\t1\tsid_tt\tabc\n")
            commands: list[list[str]] = []

            def fake_run(*args, **kwargs):
                command = args[0]
                commands.append(command)
                if command[0] in {"gallery-dl", "yt-dlp"} and "--cookies" not in command:
                    raise subprocess.CalledProcessError(
                        4,
                        command,
                        stderr="[tiktok][error] authentication required",
                    )
                if command[0] == "gallery-dl":
                    output_file = work_dir / "source.mp4"
                    output_file.parent.mkdir(parents=True, exist_ok=True)
                    output_file.write_bytes(b"video")
                    return SimpleNamespace(returncode=0, stdout="")
                if command[0] == "ffprobe":
                    return SimpleNamespace(returncode=0, stdout='{"format":{"duration":"8.5"}}')
                raise AssertionError(command)

            with patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.benchmark_local_download_providers", "gallery-dl,yt-dlp"), \
                 patch("src.platform.benchmark.source_materializer.settings.tiktok_cookies_file", str(cookie_file)), \
                 patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run):
                prepared = prepare_benchmark_source(
                    source_url="https://www.tiktok.com/@demo/video/1",
                    platform_type="TIKTOK",
                    project_id="project",
                    benchmark_submission_id="submission",
                )

        self.assertEqual([command[0] for command in commands], ["gallery-dl", "yt-dlp", "gallery-dl", "ffprobe"])
        self.assertNotIn("--cookies", commands[0])
        self.assertNotIn("--cookies", commands[1])
        self.assertIn("--cookies", commands[2])
        self.assertEqual(prepared.mode, "downloaded-video")

    def test_prepare_tiktok_source_does_not_mask_cookie_retry_timeout_with_no_cookie_auth(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            cookie_file = Path(tmp_dir) / "tiktok_cookies.txt"
            cookie_file.write_text("# Netscape HTTP Cookie File\n.tiktok.com\tTRUE\t/\tTRUE\t1\tsid_tt\tabc\n")
            commands: list[list[str]] = []

            def fake_run(*args, **kwargs):
                command = args[0]
                commands.append(command)
                if "--cookies" not in command:
                    raise subprocess.CalledProcessError(
                        4,
                        command,
                        stderr="[tiktok][error] authentication required",
                    )
                raise subprocess.TimeoutExpired(command, timeout=180)

            with patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.benchmark_local_download_providers", "gallery-dl"), \
                 patch("src.platform.benchmark.source_materializer.settings.tiktok_cookies_file", str(cookie_file)), \
                 patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run):
                with self.assertRaisesRegex(BenchmarkSourceDownloadTimeoutError, "timed out while downloading"):
                    prepare_benchmark_source(
                        source_url="https://www.tiktok.com/@demo/video/1",
                        platform_type="TIKTOK",
                        project_id="project",
                        benchmark_submission_id="submission",
                    )

        self.assertNotIn("--cookies", commands[0])
        self.assertIn("--cookies", commands[1])

    def test_prepare_tiktok_source_accepts_no_cookie_success_even_when_cookie_path_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            work_dir = Path(tmp_dir) / "benchmark_sources" / "project" / "submission"
            commands: list[list[str]] = []

            def fake_run(*args, **kwargs):
                command = args[0]
                commands.append(command)
                if command[0] == "gallery-dl":
                    output_file = work_dir / "source.mp4"
                    output_file.parent.mkdir(parents=True, exist_ok=True)
                    output_file.write_bytes(b"video")
                    return SimpleNamespace(returncode=0, stdout="")
                if command[0] == "ffprobe":
                    return SimpleNamespace(returncode=0, stdout='{"format":{"duration":"8.5"}}')
                raise AssertionError(command)

            with patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.benchmark_local_download_providers", "gallery-dl"), \
                 patch("src.platform.benchmark.source_materializer.settings.tiktok_cookies_file", str(Path(tmp_dir) / "missing.txt")), \
                 patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run):
                prepared = prepare_benchmark_source(
                    source_url="https://www.tiktok.com/@demo/video/1",
                    platform_type="TIKTOK",
                    project_id="project",
                    benchmark_submission_id="submission",
                )

        self.assertEqual([command[0] for command in commands], ["gallery-dl", "ffprobe"])
        self.assertNotIn("--cookies", commands[0])
        self.assertEqual(prepared.mode, "downloaded-video")
        self.assertEqual(prepared.duration_sec, 8.5)

    def test_prepare_tiktok_source_reports_missing_cookie_file_only_after_no_cookie_failure(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            commands: list[list[str]] = []

            def fake_run(*args, **kwargs):
                command = args[0]
                commands.append(command)
                raise subprocess.CalledProcessError(
                    4,
                    command,
                    stderr="[tiktok][error] authentication required",
                )

            with patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.benchmark_local_download_providers", "gallery-dl"), \
                 patch("src.platform.benchmark.source_materializer.settings.tiktok_cookies_file", str(Path(tmp_dir) / "missing.txt")), \
                 patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run):
                with self.assertRaisesRegex(BenchmarkSourceAuthenticationError, "platform cookies file does not exist"):
                    prepare_benchmark_source(
                        source_url="https://www.tiktok.com/@demo/video/1",
                        platform_type="TIKTOK",
                        project_id="project",
                        benchmark_submission_id="submission",
                    )

        self.assertEqual([command[0] for command in commands], ["gallery-dl"])
        self.assertNotIn("--cookies", commands[0])

    def test_prepare_instagram_source_raises_auth_error_for_login_redirect(self):
        def fake_run(*args, **kwargs):
            command = args[0]
            raise subprocess.CalledProcessError(
                4,
                command,
                stderr="[instagram][error] HTTP redirect to login page (https://www.instagram.com/accounts/login/)",
            )

        with tempfile.TemporaryDirectory() as tmp_dir, \
             patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
             patch("src.platform.benchmark.source_materializer.settings.instagram_source_provider", "local"), \
             patch("src.platform.benchmark.source_materializer.settings.benchmark_local_download_providers", "gallery-dl"), \
             patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run):
            with self.assertRaisesRegex(BenchmarkSourceAuthenticationError, "platform session is not valid"):
                prepare_benchmark_source(
                    source_url="https://www.instagram.com/reel/demo/",
                    platform_type="INSTAGRAM",
                    project_id="project",
                    benchmark_submission_id="submission",
                )

    def test_prepare_instagram_source_raises_download_timeout_error(self):
        def fake_run(*args, **kwargs):
            command = args[0]
            raise subprocess.TimeoutExpired(command, timeout=180)

        with tempfile.TemporaryDirectory() as tmp_dir, \
             patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
             patch("src.platform.benchmark.source_materializer.settings.instagram_source_provider", "local"), \
             patch("src.platform.benchmark.source_materializer.settings.benchmark_local_download_providers", "gallery-dl"), \
             patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run):
            with self.assertRaisesRegex(BenchmarkSourceDownloadTimeoutError, "timed out while downloading"):
                prepare_benchmark_source(
                    source_url="https://www.instagram.com/reel/demo/",
                    platform_type="INSTAGRAM",
                    project_id="project",
                    benchmark_submission_id="submission",
                )

    def test_prepare_instagram_source_rejects_configured_cookie_file_without_sessionid(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            cookie_file = Path(tmp_dir) / "instagram_cookies.txt"
            cookie_file.write_text("# Netscape HTTP Cookie File\n.instagram.com\tTRUE\t/\tTRUE\t1\tcsrftoken\tabc\n")

            with patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.instagram_source_provider", "local"), \
                 patch("src.platform.benchmark.source_materializer.settings.instagram_cookies_file", str(cookie_file)):
                with self.assertRaisesRegex(BenchmarkSourceAuthenticationError, "does not contain sessionid"):
                    prepare_benchmark_source(
                        source_url="https://www.instagram.com/reel/demo/",
                        platform_type="INSTAGRAM",
                        project_id="project",
                        benchmark_submission_id="submission",
                    )

    def test_prepare_youtube_source_rejects_video_longer_than_limit(self):
        def fake_run(*args, **kwargs):
            command = args[0]
            self.assertEqual(command[0], "yt-dlp")
            return SimpleNamespace(returncode=0, stdout='{"duration":91.1}')

        with patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run), \
             patch("src.platform.benchmark.source_materializer.settings.benchmark_source_max_duration_seconds", 90):
            with self.assertRaisesRegex(BenchmarkSourceDurationExceededError, BENCHMARK_SOURCE_TOO_LONG_MESSAGE):
                prepare_benchmark_source(
                    source_url="https://www.youtube.com/shorts/demo",
                    platform_type="YOUTUBE",
                    project_id="project",
                    benchmark_submission_id="submission",
                )

    def test_prepare_youtube_source_raises_probe_timeout_error(self):
        def fake_run(*args, **kwargs):
            command = args[0]
            self.assertEqual(command[0], "yt-dlp")
            raise subprocess.TimeoutExpired(command, timeout=30)

        with patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run):
            with self.assertRaisesRegex(BenchmarkSourceProbeTimeoutError, "timed out while verifying"):
                prepare_benchmark_source(
                    source_url="https://www.youtube.com/shorts/demo",
                    platform_type="YOUTUBE",
                    project_id="project",
                    benchmark_submission_id="submission",
                )

    def test_prepare_youtube_source_accepts_video_at_limit(self):
        def fake_run(*args, **kwargs):
            command = args[0]
            self.assertEqual(command[0], "yt-dlp")
            return SimpleNamespace(returncode=0, stdout='{"duration":180,"thumbnail":"https://img.youtube.com/demo.jpg"}')

        with patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run), \
             patch("src.platform.benchmark.source_materializer.settings.benchmark_source_max_duration_seconds", 180):
            prepared = prepare_benchmark_source(
                source_url="https://www.youtube.com/shorts/demo",
                platform_type="YOUTUBE",
                project_id="project",
                benchmark_submission_id="submission",
            )

        self.assertEqual(prepared.mode, "direct-url")
        self.assertEqual(prepared.duration_sec, 180.0)
        self.assertEqual(prepared.thumbnail_url, "https://img.youtube.com/demo.jpg")

    def test_prepare_youtube_source_accepts_video_with_limit_tolerance(self):
        def fake_run(*args, **kwargs):
            command = args[0]
            self.assertEqual(command[0], "yt-dlp")
            return SimpleNamespace(returncode=0, stdout='{"duration":180.5,"thumbnail":"https://img.youtube.com/demo.jpg"}')

        with patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run), \
             patch("src.platform.benchmark.source_materializer.settings.benchmark_source_max_duration_seconds", 180), \
             patch("src.platform.benchmark.source_materializer.settings.benchmark_source_duration_limit_tolerance_seconds", 1):
            prepared = prepare_benchmark_source(
                source_url="https://www.youtube.com/shorts/demo",
                platform_type="YOUTUBE",
                project_id="project",
                benchmark_submission_id="submission",
            )

        self.assertEqual(prepared.mode, "direct-url")
        self.assertEqual(prepared.duration_sec, 180.5)

    def test_prepare_downloaded_source_rejects_video_longer_than_limit_and_cleans_up(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            work_dir = Path(tmp_dir) / "benchmark_sources" / "project" / "submission"

            def fake_run(*args, **kwargs):
                command = args[0]
                if command[0] == "ffprobe":
                    return SimpleNamespace(returncode=0, stdout='{"format":{"duration":"91.1"}}')
                output_file = work_dir / "source.mp4"
                output_file.parent.mkdir(parents=True, exist_ok=True)
                output_file.write_bytes(b"video")
                return SimpleNamespace(returncode=0, stdout="")

            with patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.instagram_source_provider", "local"), \
                 patch("src.platform.benchmark.source_materializer.settings.benchmark_source_max_duration_seconds", 90), \
                 patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run):
                with self.assertRaisesRegex(BenchmarkSourceDurationExceededError, BENCHMARK_SOURCE_TOO_LONG_MESSAGE):
                    prepare_benchmark_source(
                        source_url="https://www.instagram.com/reel/demo/",
                        platform_type="INSTAGRAM",
                        project_id="project",
                        benchmark_submission_id="submission",
                    )

            self.assertFalse(work_dir.exists())

    def test_prepare_instagram_source_uses_apify_video_url_without_cookie_file(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            commands: list[list[str]] = []

            def fake_run(*args, **kwargs):
                command = args[0]
                commands.append(command)
                if command[0] == "ffprobe":
                    return SimpleNamespace(returncode=0, stdout='{"format":{"duration":"25.9"}}')
                raise AssertionError(command)

            with patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.instagram_source_provider", "apify"), \
                 patch("src.platform.benchmark.apify_instagram_source.settings.apify_token", "token"), \
                 patch(
                     "src.platform.benchmark.apify_instagram_source.requests.post",
                     return_value=FakeResponse(
                         payload=[
                             {
                                 "shortCode": "demo",
                                 "ownerUsername": "owner",
                                 "videoDuration": 25.9,
                                 "videoUrl": "https://cdn.example/source.mp4",
                             }
                         ],
                     ),
                 ) as post_mock, \
                 patch(
                     "src.platform.benchmark.apify_instagram_source.requests.get",
                     return_value=FakeResponse(chunks=[b"video"]),
                 ) as get_mock, \
                 patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run):
                prepared = prepare_benchmark_source(
                    source_url="https://www.instagram.com/reel/demo/",
                    platform_type="INSTAGRAM",
                    project_id="project",
                    benchmark_submission_id="submission",
                )

        post_mock.assert_called_once()
        get_mock.assert_called_once()
        self.assertEqual(commands[0][0], "ffprobe")
        self.assertEqual(prepared.mode, "downloaded-video")
        self.assertEqual(prepared.duration_sec, 25.9)
        self.assertTrue(prepared.local_path and prepared.local_path.name == "source.mp4")

    def test_prepare_instagram_source_prefers_apify_downloaded_video_url(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            def fake_run(*args, **kwargs):
                return SimpleNamespace(returncode=0, stdout='{"format":{"duration":"12.0"}}')

            with patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.instagram_source_provider", "apify"), \
                 patch("src.platform.benchmark.apify_instagram_source.settings.apify_token", "token"), \
                 patch(
                     "src.platform.benchmark.apify_instagram_source.requests.post",
                     return_value=FakeResponse(
                         payload=[
                             {
                                 "downloadedVideo": "https://api.apify.com/video.mp4",
                                 "videoUrl": "https://cdn.example/source.mp4",
                             }
                         ],
                     ),
                 ), \
                 patch(
                     "src.platform.benchmark.apify_instagram_source.requests.get",
                     return_value=FakeResponse(chunks=[b"video"]),
                 ) as get_mock, \
                 patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run):
                prepare_benchmark_source(
                    source_url="https://www.instagram.com/reel/demo/",
                    platform_type="INSTAGRAM",
                    project_id="project",
                    benchmark_submission_id="submission",
                )

        self.assertEqual(get_mock.call_args.args[0], "https://api.apify.com/video.mp4")

    def test_prepare_instagram_source_reports_apify_billing_failure(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.instagram_source_provider", "apify"), \
                 patch("src.platform.benchmark.apify_instagram_source.settings.apify_token", "token"), \
                 patch(
                     "src.platform.benchmark.apify_instagram_source.requests.post",
                     return_value=FakeResponse(
                         status_code=402,
                         payload={
                             "error": {
                                 "type": "x402-payment-required",
                                 "message": "payment header missing",
                             }
                         },
                     ),
                 ):
                with self.assertRaisesRegex(BenchmarkSourceProviderBillingError, "billing"):
                    prepare_benchmark_source(
                        source_url="https://www.instagram.com/reel/demo/",
                        platform_type="INSTAGRAM",
                        project_id="project",
                        benchmark_submission_id="submission",
                    )

    def test_prepare_instagram_source_reports_missing_apify_token(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.instagram_source_provider", "apify"), \
                 patch("src.platform.benchmark.apify_instagram_source.settings.apify_token", ""):
                with self.assertRaisesRegex(BenchmarkSourceProviderAuthenticationError, "token is not configured"):
                    prepare_benchmark_source(
                        source_url="https://www.instagram.com/reel/demo/",
                        platform_type="INSTAGRAM",
                        project_id="project",
                        benchmark_submission_id="submission",
                    )

    def test_prepare_instagram_source_can_fallback_to_local_after_apify_failure(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            work_dir = Path(tmp_dir) / "benchmark_sources" / "project" / "submission"
            commands: list[list[str]] = []

            def fake_run(*args, **kwargs):
                command = args[0]
                commands.append(command)
                if command[0] == "gallery-dl":
                    output_file = work_dir / "source.mp4"
                    output_file.parent.mkdir(parents=True, exist_ok=True)
                    output_file.write_bytes(b"video")
                    return SimpleNamespace(returncode=0, stdout="")
                if command[0] == "ffprobe":
                    return SimpleNamespace(returncode=0, stdout='{"format":{"duration":"10.0"}}')
                raise AssertionError(command)

            with patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.instagram_source_provider", "apify,local"), \
                 patch("src.platform.benchmark.apify_instagram_source.settings.apify_token", "token"), \
                 patch(
                     "src.platform.benchmark.apify_instagram_source.requests.post",
                     return_value=FakeResponse(payload=[]),
                 ), \
                 patch("src.platform.benchmark.source_materializer.settings.benchmark_local_download_providers", "gallery-dl"), \
                 patch("src.platform.benchmark.source_materializer.subprocess.run", side_effect=fake_run):
                prepared = prepare_benchmark_source(
                    source_url="https://www.instagram.com/reel/demo/",
                    platform_type="INSTAGRAM",
                    project_id="project",
                    benchmark_submission_id="submission",
                )

        self.assertEqual([command[0] for command in commands], ["gallery-dl", "ffprobe"])
        self.assertEqual(prepared.mode, "downloaded-video")


class GeminiDirectEngineSourceUploadTest(unittest.TestCase):
    def test_gemini_3_benchmark_uses_thinking_level(self):
        with patch(
            "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_analysis_thinking_level",
            "low",
        ):
            thinking_config, trace = _benchmark_analysis_thinking_config("gemini-3.1-flash-lite")

        self.assertIsNotNone(thinking_config)
        self.assertEqual(trace["thinking_level"], "low")
        self.assertIsNone(trace["thinking_budget"])
        self.assertEqual(getattr(getattr(thinking_config, "thinking_level", None), "value", None), "LOW")
        self.assertIsNone(getattr(thinking_config, "thinking_budget", None))

    def test_non_gemini_3_benchmark_keeps_thinking_budget(self):
        with patch(
            "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_analysis_thinking_budget",
            1024,
        ):
            thinking_config, trace = _benchmark_analysis_thinking_config("gemini-2.5-flash")

        self.assertIsNotNone(thinking_config)
        self.assertIsNone(trace["thinking_level"])
        self.assertEqual(trace["thinking_budget"], 1024)
        self.assertEqual(getattr(thinking_config, "thinking_budget", None), 1024)

    def test_instagram_source_uses_inline_input_without_gemini_file_api(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as local_file:
            local_path = Path(local_file.name)
            local_file.write(b"video")
            local_file.flush()

            fake_client = Mock()
            fake_client.models.count_tokens.return_value = SimpleNamespace(total_tokens=123)
            fake_client.models.generate_content.return_value = SimpleNamespace(
                text='{"analysisVersion":"gemini_direct_frontend_analysis.v1"}',
                usage_metadata=SimpleNamespace(
                    prompt_token_count=10,
                    candidates_token_count=5,
                    thoughts_token_count=None,
                    total_token_count=15,
                ),
            )

            engine = GeminiDirectBenchmarkAnalysisEngine()
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(local_path),
                mime_type="video/mp4",
                local_path=local_path,
                cleanup_dir=None,
            )

            with patch.object(engine, "_create_client", return_value=fake_client), \
                 patch("src.platform.benchmark.engines.gemini_direct_engine.settings.gemini_api_key", "test-key"), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.prepare_benchmark_source",
                     return_value=prepared_source,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.create_benchmark_thumbnail_asset",
                     return_value=None,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.create_benchmark_source_video_asset",
                     return_value=None,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_analysis_max_output_tokens",
                     16000,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_analysis_thinking_budget",
                     1024,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_transcript_extraction_enabled",
                     False,
                 ), \
                 patch("src.platform.benchmark.engines.gemini_direct_engine.cleanup_prepared_benchmark_source"):
                raw_payload, token_probe = engine._analyze_sync(
                    context=BenchmarkAnalysisEngineContext(
                        project_id="project",
                        benchmark_submission_id="submission",
                        source_url="https://www.instagram.com/reel/demo/",
                        platform_type="INSTAGRAM",
                    ),
                    model_name="gemini-test",
                )

        fake_client.files.upload.assert_not_called()
        generate_config = fake_client.models.generate_content.call_args.kwargs["config"]
        thinking_config = getattr(generate_config, "thinking_config", None)
        self.assertEqual(getattr(generate_config, "max_output_tokens", None), 16000)
        self.assertIsNotNone(thinking_config)
        self.assertEqual(getattr(thinking_config, "thinking_budget", None), 1024)
        self.assertEqual(token_probe["mode"], "downloaded-video")
        self.assertEqual(token_probe["input_token_count"], 123)
        self.assertEqual(token_probe["max_output_tokens"], 16000)
        self.assertEqual(token_probe["thinking_budget"], 1024)
        self.assertEqual(token_probe["gemini_input_method"], "inline_data")
        self.assertEqual(raw_payload["analysisVersion"], "gemini_direct_frontend_analysis.v1")

    def test_reference_v1_skips_persistent_asset_builders_and_keeps_transient_inline_input(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            cleanup_dir = Path(tmp_dir) / "benchmark_sources" / "reference-analysis" / "reference-analysis"
            cleanup_dir.mkdir(parents=True, exist_ok=True)
            local_path = cleanup_dir / "source.mp4"
            local_path.write_bytes(b"video")

            fake_client = Mock()
            fake_client.models.count_tokens.return_value = SimpleNamespace(total_tokens=123)
            fake_client.models.generate_content.return_value = SimpleNamespace(
                text='{"analysisVersion":"gemini_direct_frontend_analysis.v1"}',
                usage_metadata=SimpleNamespace(
                    prompt_token_count=10,
                    candidates_token_count=5,
                    thoughts_token_count=None,
                    total_token_count=15,
                ),
            )
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(local_path),
                mime_type="video/mp4",
                local_path=local_path,
                cleanup_dir=cleanup_dir,
            )
            engine = GeminiDirectBenchmarkAnalysisEngine()

            with patch.object(engine, "_create_client", return_value=fake_client), \
                 patch("src.platform.benchmark.engines.gemini_direct_engine.settings.gemini_api_key", "test-key"), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.prepare_benchmark_source",
                     return_value=prepared_source,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.create_benchmark_source_video_asset"
                 ) as source_asset_builder, \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.create_benchmark_thumbnail_asset"
                 ) as thumbnail_asset_builder, \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_transcript_extraction_enabled",
                     False,
                 ), \
                 patch("src.platform.benchmark.engines.gemini_direct_engine.cleanup_prepared_benchmark_source") as cleanup:
                _, token_probe = engine._analyze_sync(
                    context=BenchmarkAnalysisEngineContext(
                        project_id="reference-analysis",
                        benchmark_submission_id="reference-analysis",
                        source_url="https://www.instagram.com/reel/demo/",
                        user_id="user-1",
                        platform_type="INSTAGRAM",
                        reference_mode="REFERENCE_V1",
                    ),
                    model_name="gemini-test",
                )

        source_asset_builder.assert_not_called()
        thumbnail_asset_builder.assert_not_called()
        cleanup.assert_called_once_with(prepared_source)
        self.assertEqual(token_probe["gemini_input_method"], "inline_data")
        fake_client.files.upload.assert_not_called()

    def test_reference_thumbnail_task_runs_with_analysis_and_joins_before_source_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            local_path = Path(tmp_dir) / "source.mp4"
            local_path.write_bytes(b"video")
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(local_path),
                mime_type="video/mp4",
                local_path=local_path,
                cleanup_dir=Path(tmp_dir) / "benchmark_sources" / "reference" / "reference",
            )
            thumbnail_started = asyncio.Event()
            thumbnail_release = asyncio.Event()
            analysis_started = Mock()
            analysis_finished = Mock()

            async def fake_thumbnail(**kwargs):
                thumbnail_started.set()
                await thumbnail_release.wait()
                return SimpleNamespace(storage_key="private/reference/thumbnail.jpg")

            def fake_analysis(**kwargs):
                analysis_started()
                import time

                time.sleep(0.03)
                analysis_finished()
                return {"analysisVersion": "test.v1"}, {"source_duration_sec": 10}

            async def run():
                engine = GeminiDirectBenchmarkAnalysisEngine()
                with patch(
                    "src.platform.benchmark.engines.gemini_direct_engine.prepare_benchmark_source",
                    return_value=prepared_source,
                ), patch(
                    "src.platform.benchmark.engines.gemini_direct_engine.GeminiDirectBenchmarkAnalysisEngine._analyze_sync_with_limiter",
                    side_effect=fake_analysis,
                ), patch(
                    "src.platform.benchmark.engines.gemini_direct_engine.create_benchmark_thumbnail_asset_opportunistic",
                    new=AsyncMock(side_effect=fake_thumbnail),
                ), patch(
                    "src.platform.benchmark.engines.gemini_direct_engine.cleanup_prepared_benchmark_source",
                ) as cleanup:
                    task = asyncio.create_task(
                        engine._analyze_reference_with_thumbnail(
                            context=BenchmarkAnalysisEngineContext(
                                project_id="reference-analysis",
                                benchmark_submission_id="reference-analysis",
                                source_url="https://www.instagram.com/reel/demo/",
                                user_id="user-1",
                                platform_type="INSTAGRAM",
                                reference_mode="REFERENCE_V1",
                            ),
                            model_name="gemini-test",
                        )
                    )
                    await asyncio.wait_for(thumbnail_started.wait(), timeout=1)
                    await asyncio.sleep(0.05)
                    analysis_started.assert_called_once()
                    analysis_finished.assert_called_once()
                    cleanup.assert_not_called()
                    thumbnail_release.set()
                    _, token_probe = await task

                cleanup.assert_called_once_with(prepared_source)
                self.assertEqual(
                    token_probe["thumbnail_asset"].storage_key,
                    "private/reference/thumbnail.jpg",
                )

            asyncio.run(run())

    def test_source_video_asset_upload_runs_before_prepared_source_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            cleanup_dir = Path(tmp_dir) / "benchmark_sources" / "project" / "submission"
            cleanup_dir.mkdir(parents=True, exist_ok=True)
            local_path = cleanup_dir / "source.mp4"
            local_path.write_bytes(b"video")

            fake_client = Mock()
            fake_client.models.count_tokens.return_value = SimpleNamespace(total_tokens=123)
            fake_client.models.generate_content.return_value = SimpleNamespace(
                text='{"analysisVersion":"gemini_direct_frontend_analysis.v1"}',
                usage_metadata=SimpleNamespace(
                    prompt_token_count=10,
                    candidates_token_count=5,
                    thoughts_token_count=None,
                    total_token_count=15,
                ),
            )

            engine = GeminiDirectBenchmarkAnalysisEngine()
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(local_path),
                mime_type="video/mp4",
                local_path=local_path,
                cleanup_dir=cleanup_dir,
            )
            call_order: list[str] = []

            def fake_create_source_video_asset(**kwargs):
                self.assertTrue(local_path.exists())
                call_order.append("source_video_asset")
                return BenchmarkSourceVideoAsset(
                    public_url="https://signed.example/source.webm",
                    storage_key="users/user-1/projects/project-1/benchmark/submissions/submission-1/video/source.webm",
                    bucket="bukae-project-artifacts",
                    content_type="video/webm",
                    status="ready",
                    muted_ocr_public_url="https://signed.example/muted_ocr.webm",
                    muted_ocr_storage_key="users/user-1/projects/project-1/benchmark/submissions/submission-1/video/muted_ocr.webm",
                    muted_ocr_content_type="video/webm",
                )

            def fake_cleanup(source):
                self.assertEqual(source, prepared_source)
                call_order.append("cleanup")

            with patch.object(engine, "_create_client", return_value=fake_client), \
                 patch("src.platform.benchmark.engines.gemini_direct_engine.settings.gemini_api_key", "test-key"), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.prepare_benchmark_source",
                     return_value=prepared_source,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.create_benchmark_source_video_asset",
                     side_effect=fake_create_source_video_asset,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.create_benchmark_thumbnail_asset",
                     return_value=None,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_analysis_max_output_tokens",
                     16000,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_analysis_thinking_budget",
                     1024,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_transcript_extraction_enabled",
                     False,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.cleanup_prepared_benchmark_source",
                     side_effect=fake_cleanup,
                 ):
                _, token_probe = engine._analyze_sync(
                    context=BenchmarkAnalysisEngineContext(
                        project_id="project",
                        benchmark_submission_id="submission",
                        source_url="https://www.instagram.com/reel/demo/",
                        user_id="user-1",
                        platform_type="INSTAGRAM",
                    ),
                    model_name="gemini-test",
                )

        self.assertEqual(call_order, ["source_video_asset", "cleanup"])
        fake_client.files.upload.assert_not_called()
        self.assertEqual(token_probe["gemini_input_method"], "inline_data")
        self.assertEqual(
            token_probe["source_video_asset"].storage_key,
            "users/user-1/projects/project-1/benchmark/submissions/submission-1/video/source.webm",
        )

    def test_inline_count_tokens_retries_without_signed_url_fallback(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            cleanup_dir = Path(tmp_dir) / "benchmark_sources" / "project" / "submission"
            cleanup_dir.mkdir(parents=True, exist_ok=True)
            local_path = cleanup_dir / "source.mp4"
            local_path.write_bytes(b"video")

            fake_client = Mock()
            fake_client.models.count_tokens.side_effect = [
                RuntimeError("timeout while reading inline video input"),
                SimpleNamespace(total_tokens=123),
            ]
            fake_client.models.generate_content.return_value = SimpleNamespace(
                text='{"analysisVersion":"gemini_direct_frontend_analysis.v1"}',
                usage_metadata=SimpleNamespace(
                    prompt_token_count=10,
                    candidates_token_count=5,
                    thoughts_token_count=None,
                    total_token_count=15,
                ),
            )
            source_video_asset = BenchmarkSourceVideoAsset(
                public_url="https://signed.example/source.webm",
                storage_key="users/user-1/projects/project-1/benchmark/submissions/submission-1/video/source.webm",
                bucket="bukae-project-artifacts",
                content_type="video/webm",
                status="ready",
                muted_ocr_public_url="https://signed.example/muted_ocr.webm",
                muted_ocr_storage_key="users/user-1/projects/project-1/benchmark/submissions/submission-1/video/muted_ocr.webm",
                muted_ocr_content_type="video/webm",
            )

            engine = GeminiDirectBenchmarkAnalysisEngine()
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(local_path),
                mime_type="video/mp4",
                local_path=local_path,
                cleanup_dir=cleanup_dir,
            )

            with patch.object(engine, "_create_client", return_value=fake_client), \
                 patch("src.platform.benchmark.engines.gemini_direct_engine.settings.gemini_api_key", "test-key"), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.prepare_benchmark_source",
                     return_value=prepared_source,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.create_benchmark_source_video_asset",
                     return_value=source_video_asset,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.create_benchmark_thumbnail_asset",
                     return_value=None,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_transcript_extraction_enabled",
                     False,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.gemini_inline_video_max_bytes",
                     1024,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_analysis_generate_max_attempts",
                     2,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_analysis_generate_retry_delay_seconds",
                     0,
                 ), \
                 patch("src.platform.benchmark.engines.gemini_direct_engine.cleanup_prepared_benchmark_source"):
                _, token_probe = engine._analyze_sync(
                    context=BenchmarkAnalysisEngineContext(
                        project_id="project",
                        benchmark_submission_id="submission",
                        source_url="https://www.instagram.com/reel/demo/",
                        user_id="user-1",
                        platform_type="INSTAGRAM",
                    ),
                    model_name="gemini-test",
                )

        fake_client.files.upload.assert_not_called()
        self.assertEqual(fake_client.models.count_tokens.call_count, 2)
        self.assertEqual(token_probe["gemini_input_method"], "inline_data")
        first_contents = fake_client.models.count_tokens.call_args_list[0].kwargs["contents"]
        second_contents = fake_client.models.count_tokens.call_args_list[1].kwargs["contents"]
        self.assertIsNotNone(first_contents.parts[0].inline_data)
        self.assertIsNotNone(second_contents.parts[0].inline_data)

    def test_inline_generate_content_retries_without_signed_url_fallback(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            cleanup_dir = Path(tmp_dir) / "benchmark_sources" / "project" / "submission"
            cleanup_dir.mkdir(parents=True, exist_ok=True)
            local_path = cleanup_dir / "source.mp4"
            local_path.write_bytes(b"video")

            fake_client = Mock()
            fake_client.models.count_tokens.return_value = SimpleNamespace(total_tokens=123)
            fake_client.models.generate_content.side_effect = [
                RuntimeError("502 Bad Gateway while generating benchmark"),
                SimpleNamespace(
                    text='{"analysisVersion":"gemini_direct_frontend_analysis.v1"}',
                    usage_metadata=SimpleNamespace(
                        prompt_token_count=10,
                        candidates_token_count=5,
                        thoughts_token_count=None,
                        total_token_count=15,
                    ),
                ),
            ]
            source_video_asset = BenchmarkSourceVideoAsset(
                public_url="https://signed.example/source.webm",
                storage_key="users/user-1/projects/project-1/benchmark/submissions/submission-1/video/source.webm",
                bucket="bukae-project-artifacts",
                content_type="video/webm",
                status="ready",
                muted_ocr_public_url="https://signed.example/muted_ocr.webm",
                muted_ocr_storage_key="users/user-1/projects/project-1/benchmark/submissions/submission-1/video/muted_ocr.webm",
                muted_ocr_content_type="video/webm",
            )

            engine = GeminiDirectBenchmarkAnalysisEngine()
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(local_path),
                mime_type="video/mp4",
                local_path=local_path,
                cleanup_dir=cleanup_dir,
            )

            with patch.object(engine, "_create_client", return_value=fake_client), \
                 patch("src.platform.benchmark.engines.gemini_direct_engine.settings.gemini_api_key", "test-key"), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.prepare_benchmark_source",
                     return_value=prepared_source,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.create_benchmark_source_video_asset",
                     return_value=source_video_asset,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.create_benchmark_thumbnail_asset",
                     return_value=None,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_transcript_extraction_enabled",
                     False,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.gemini_inline_video_max_bytes",
                     1024,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_analysis_generate_max_attempts",
                     2,
                 ), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.settings.benchmark_analysis_generate_retry_delay_seconds",
                     0,
                 ), \
                 patch("src.platform.benchmark.engines.gemini_direct_engine.cleanup_prepared_benchmark_source"):
                _, token_probe = engine._analyze_sync(
                    context=BenchmarkAnalysisEngineContext(
                        project_id="project",
                        benchmark_submission_id="submission",
                        source_url="https://www.instagram.com/reel/demo/",
                        user_id="user-1",
                        platform_type="INSTAGRAM",
                    ),
                    model_name="gemini-test",
                )

        fake_client.files.upload.assert_not_called()
        self.assertEqual(fake_client.models.generate_content.call_count, 2)
        self.assertEqual(token_probe["gemini_input_method"], "inline_data")

    def test_analyze_filters_internal_asset_handles_from_public_token_probe(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        source_video_asset = BenchmarkSourceVideoAsset(
            public_url="https://signed.example/source.webm",
            storage_key="users/user-1/projects/project-1/benchmark/submissions/submission-1/video/source.webm",
            bucket="bukae-project-artifacts",
            content_type="video/webm",
            status="ready",
            muted_ocr_public_url="https://signed.example/muted_ocr.webm",
            muted_ocr_storage_key="users/user-1/projects/project-1/benchmark/submissions/submission-1/video/muted_ocr.webm",
            muted_ocr_content_type="video/webm",
        )

        with patch.object(
            engine,
            "_analyze_sync_with_limiter",
            return_value=(
                {"analysisVersion": "temporal.benchmark.v3"},
                {
                    "mode": "downloaded-video",
                    "input_token_count": 123,
                    "thumbnail_asset": object(),
                    "source_video_asset": source_video_asset,
                    "benchmark_transcript": {"segments": []},
                    "transcript_extraction": {
                        "status": "success",
                        "subtitle_extraction": {
                            "status": "success",
                            "raw_payload": {
                                "full_on_screen_text": ["원본 OCR"],
                                "segments": [{"type": "ON_SCREEN_TEXT", "text": "원본 OCR"}],
                            },
                        },
                    },
                },
            ),
        ), patch(
            "src.platform.benchmark.engines.gemini_direct_engine.normalize_gemini_frontend_analysis",
            return_value={"analysisVersion": "temporal.benchmark.v3"},
        ), patch(
            "src.platform.benchmark.engines.gemini_direct_engine.build_gemini_direct_analysis_raw_payload",
            return_value={},
        ) as build_raw_payload, patch(
            "src.platform.benchmark.engines.gemini_direct_engine.attach_source_video_asset_to_analysis_raw_payload",
            side_effect=lambda payload, asset: payload,
        ), patch(
            "src.platform.benchmark.engines.gemini_direct_engine.attach_thumbnail_asset_to_analysis_raw_payload",
            side_effect=lambda payload, asset: payload,
        ):
            result = asyncio.run(
                engine.analyze(
                    BenchmarkAnalysisEngineContext(
                        project_id="project",
                        benchmark_submission_id="submission",
                        source_url="https://www.instagram.com/reel/demo/",
                    )
                )
            )

        self.assertEqual(
            build_raw_payload.call_args.kwargs["token_probe"],
            {
                "mode": "downloaded-video",
                "input_token_count": 123,
                "transcript_extraction": {"status": "success", "subtitle_extraction": {"status": "success"}},
            },
        )
        self.assertEqual(
            result.analysis_raw_payload["benchmark_subtitle_ocr_raw_payload"],
            {
                "full_on_screen_text": ["원본 OCR"],
                "segments": [{"type": "ON_SCREEN_TEXT", "text": "원본 OCR"}],
            },
        )
        self.assertEqual(result.analysis_version, "temporal.benchmark.v3")

    def test_analyze_preserves_chunked_subtitle_ocr_raw_payload_outside_public_token_probe(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        source_video_asset = BenchmarkSourceVideoAsset(
            public_url="https://signed.example/source.webm",
            storage_key="users/user-1/projects/project-1/benchmark/submissions/submission-1/video/source.webm",
            bucket="bukae-project-artifacts",
            content_type="video/webm",
            status="ready",
            muted_ocr_public_url="https://signed.example/muted_ocr.webm",
            muted_ocr_storage_key="users/user-1/projects/project-1/benchmark/submissions/submission-1/video/muted_ocr.webm",
            muted_ocr_content_type="video/webm",
        )

        with patch.object(
            engine,
            "_analyze_sync_with_limiter",
            return_value=(
                {"analysisVersion": "temporal.benchmark.v3"},
                {
                    "mode": "downloaded-video",
                    "input_token_count": 123,
                    "thumbnail_asset": object(),
                    "source_video_asset": source_video_asset,
                    "benchmark_transcript": {"segments": []},
                    "transcript_extraction": {
                        "status": "success",
                        "subtitle_extraction": {
                            "status": "success",
                            "chunked": True,
                            "chunks": [
                                {
                                    "chunk_index": 1,
                                    "start_time_sec": 0.0,
                                    "end_time_sec": 20.0,
                                    "raw_payload": {
                                        "full_on_screen_text": ["<고정자막>"],
                                        "segments": [
                                            {
                                                "index": 1,
                                                "type": "ON_SCREEN_TEXT",
                                                "text": "<고정자막>",
                                            }
                                        ],
                                    },
                                }
                            ],
                        },
                    },
                },
            ),
        ), patch(
            "src.platform.benchmark.engines.gemini_direct_engine.normalize_gemini_frontend_analysis",
            return_value={"analysisVersion": "temporal.benchmark.v3"},
        ), patch(
            "src.platform.benchmark.engines.gemini_direct_engine.build_gemini_direct_analysis_raw_payload",
            return_value={},
        ) as build_raw_payload, patch(
            "src.platform.benchmark.engines.gemini_direct_engine.attach_source_video_asset_to_analysis_raw_payload",
            side_effect=lambda payload, asset: payload,
        ), patch(
            "src.platform.benchmark.engines.gemini_direct_engine.attach_thumbnail_asset_to_analysis_raw_payload",
            side_effect=lambda payload, asset: payload,
        ):
            result = asyncio.run(
                engine.analyze(
                    BenchmarkAnalysisEngineContext(
                        project_id="project",
                        benchmark_submission_id="submission",
                        source_url="https://www.instagram.com/reel/demo/",
                    )
                )
            )

        self.assertEqual(
            build_raw_payload.call_args.kwargs["token_probe"],
            {
                "mode": "downloaded-video",
                "input_token_count": 123,
                "transcript_extraction": {
                    "status": "success",
                    "subtitle_extraction": {
                        "status": "success",
                        "chunked": True,
                        "chunks": [
                            {
                                "chunk_index": 1,
                                "start_time_sec": 0.0,
                                "end_time_sec": 20.0,
                            }
                        ],
                    },
                },
            },
        )
        raw_payload = result.analysis_raw_payload["benchmark_subtitle_ocr_raw_payload"]
        self.assertEqual(
            raw_payload["segments"],
            [
                {
                    "chunk_index": 1,
                    "index": 1,
                    "type": "ON_SCREEN_TEXT",
                    "text": "<고정자막>",
                }
            ],
        )
        self.assertEqual(raw_payload["chunks"][0]["raw_payload"]["full_on_screen_text"], ["<고정자막>"])

    def test_parse_response_payload_prefers_sdk_parsed_dict(self):
        response = SimpleNamespace(
            parsed={"analysisVersion": "gemini_direct_frontend_analysis.v1"},
            text='{"broken":',
        )

        parsed = GeminiDirectBenchmarkAnalysisEngine._parse_response_payload(response)

        self.assertEqual(parsed["analysisVersion"], "gemini_direct_frontend_analysis.v1")

    def test_parse_response_payload_reports_malformed_json_without_fallback(self):
        response = SimpleNamespace(
            text='{"analysisVersion":"gemini_direct_frontend_analysis.v1","directorComment":"unfinished',
            usage_metadata=SimpleNamespace(
                prompt_token_count=100,
                candidates_token_count=50,
                thoughts_token_count=10,
                total_token_count=160,
            ),
            candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="MAX_TOKENS"))],
        )

        with self.assertRaisesRegex(
            GeminiDirectAnalysisResponseError,
            "truncated before valid JSON: line=1 column=",
        ) as context:
            GeminiDirectBenchmarkAnalysisEngine._parse_response_payload(response)

        message = str(context.exception)
        self.assertIn("finish_reason=MAX_TOKENS", message)
        self.assertIn("response_chars=", message)
        self.assertIn("usage=", message)

    def test_transcript_failure_status_detects_max_tokens(self):
        status = transcript_failure_status(
            GeminiDirectAnalysisResponseError(
                "Gemini direct benchmark analysis was truncated before valid JSON: finish_reason=MAX_TOKENS"
            )
        )

        self.assertEqual(status, "max_tokens")

if __name__ == "__main__":
    unittest.main()
