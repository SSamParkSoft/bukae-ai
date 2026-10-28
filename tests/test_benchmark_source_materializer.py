from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
import threading
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.platform.benchmark.apify_instagram_source import (
    BenchmarkSourceProviderAuthenticationError,
    BenchmarkSourceProviderBillingError,
)
from src.platform.benchmark.source_materializer import (
    BENCHMARK_SOURCE_TOO_LONG_MESSAGE,
    BenchmarkSourceAuthenticationError,
    BenchmarkSourceDownloadTimeoutError,
    BenchmarkSourceDurationExceededError,
    BenchmarkSourceMaterializationError,
    BenchmarkSourceProbeTimeoutError,
    BenchmarkSourceUnsupportedUrlError,
    PreparedBenchmarkSource,
    prepared_source_from_payload,
    prepared_source_to_payload,
    normalize_duration_sec,
    _validate_single_content_url,
    build_gallery_dl_command,
    build_yt_dlp_download_command,
    prepare_benchmark_source,
    requires_local_video_upload,
)
from src.platform.reference_intelligence.youtube_data_api import YouTubeDataApiError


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
    def test_social_source_limits_are_independent_ten_instagram_four_tiktok(self):
        current = {"INSTAGRAM": 0, "TIKTOK": 0}
        peak = dict(current)
        lock, full, release = threading.Lock(), threading.Event(), threading.Event()
        def prepare(**kwargs):
            platform = kwargs["platform_type"]
            with lock:
                current[platform] += 1
                peak[platform] = max(peak[platform], current[platform])
                if current == {"INSTAGRAM": 10, "TIKTOK": 4}:
                    full.set()
            try:
                if not release.wait(4):
                    raise RuntimeError("source concurrency test was not released")
                return None
            finally:
                with lock:
                    current[platform] -= 1
        with patch("src.platform.benchmark.source_materializer._prepare_benchmark_source_unlimited", side_effect=prepare), \
             patch("src.platform.benchmark.source_materializer.settings.source_materialization_concurrency", 2), \
             ThreadPoolExecutor(max_workers=16) as pool:
            futures = [pool.submit(prepare_benchmark_source, source_url=url, platform_type=platform,
                                   project_id="p", benchmark_submission_id="s")
                for platform, url, count in (("INSTAGRAM", "https://www.instagram.com/reel/demo/", 11),
                                             ("TIKTOK", "https://www.tiktok.com/@demo/video/1", 5))
                for _ in range(count)]
            try:
                self.assertTrue(full.wait(3), f"platforms did not reach independent limits: {peak}")
                self.assertEqual(peak, {"INSTAGRAM": 10, "TIKTOK": 4})
            finally:
                release.set()
            for future in futures:
                future.result(timeout=2)
        self.assertEqual(peak, {"INSTAGRAM": 10, "TIKTOK": 4})

    def test_prepared_source_round_trip_binds_artifact_to_analysis_and_source(self):
        source = PreparedBenchmarkSource(
            mode="apify_external_uri", file_uri="https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4",
            mime_type="video/mp4", duration_sec=12.345, external_uri_platform="TIKTOK",
            external_uri_selected_field="videoMeta.downloadAddr", apify_kvs_store_id="STORE1", apify_kvs_record_key="a.mp4",
        )
        identity = dict(reference_analysis_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                        source_id="11111111-1111-4111-8111-111111111111", source_url="https://www.tiktok.com/@demo/video/1")
        payload = prepared_source_to_payload(source, **identity)
        restored = prepared_source_from_payload(payload, **identity, platform_type="TIKTOK", duration_sec=12.345)
        self.assertEqual(restored, source)
        self.assertNotIn("token", str(payload).lower())
        for change in ({"sourceId": "22222222-2222-4222-8222-222222222222"},
                       {"referenceAnalysisId": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"},
                       {"originalUrl": "https://www.tiktok.com/@other/video/2"},
                       {"durationSec": 13}, {"kvsStoreId": "OTHER"},
                       {"fileUri": "http://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4"},
                       {"fileUri": source.file_uri + "?token=secret"}, {"token": "secret"}):
            with self.subTest(change=change), self.assertRaises(BenchmarkSourceMaterializationError):
                prepared_source_from_payload(payload | change, **identity, platform_type="TIKTOK", duration_sec=12.345)

    def test_prepared_source_keeps_original_exact_keys_despite_in_process_snapshot(self):
        from src.platform.reference_intelligence.source_metadata import collect_source_metadata
        snapshot = collect_source_metadata("TIKTOK", {"playCount": 0}, collected_at="2026-10-27T00:00:00Z")
        source = PreparedBenchmarkSource(mode="apify_external_uri", file_uri="https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4",
            mime_type="video/mp4", duration_sec=12, external_uri_platform="TIKTOK",
            external_uri_selected_field="videoMeta.downloadAddr", apify_kvs_store_id="STORE1", apify_kvs_record_key="a.mp4", source_metadata=snapshot)
        identity = dict(reference_analysis_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                        source_id="11111111-1111-4111-8111-111111111111", source_url="https://www.tiktok.com/@demo/video/1")
        payload = prepared_source_to_payload(source, **identity)
        restored = prepared_source_from_payload(payload, **identity, platform_type="TIKTOK")
        self.assertIsNone(restored.source_metadata)
        self.assertNotIn("sourceMetadata", payload)
        self.assertEqual(set(payload), {"mode", "schemaVersion", "referenceAnalysisId", "sourceId", "originalUrl", "platform", "fileUri", "mimeType", "durationSec", "selectedField", "kvsStoreId", "kvsRecordKey"})
        with self.assertRaises(BenchmarkSourceMaterializationError):
            prepared_source_from_payload(payload | {"sourceMetadata": snapshot}, **identity, platform_type="TIKTOK")

    def test_prepared_source_schema_omits_transient_text(self):
        source = PreparedBenchmarkSource(
            mode="apify_external_uri", file_uri="https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4",
            mime_type="video/mp4", duration_sec=12, external_uri_platform="TIKTOK",
            external_uri_selected_field="videoMeta.downloadAddr", apify_kvs_store_id="STORE1", apify_kvs_record_key="a.mp4",
            source_text="  원문\n#태그  ",
        )
        identity = dict(reference_analysis_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                        source_id="11111111-1111-4111-8111-111111111111", source_url="https://www.tiktok.com/@demo/video/1")
        payload = prepared_source_to_payload(source, **identity)
        self.assertEqual(set(payload), {"mode", "schemaVersion", "referenceAnalysisId", "sourceId", "originalUrl", "platform", "fileUri", "mimeType", "durationSec", "selectedField", "kvsStoreId", "kvsRecordKey"})
        self.assertIsNone(prepared_source_from_payload(payload, **identity, platform_type="TIKTOK").source_text)

    def test_enabled_social_sources_return_external_uri_without_work_dir(self):
        for platform, url in (("INSTAGRAM", "https://www.instagram.com/reel/demo/"), ("TIKTOK", "https://www.tiktok.com/@demo/video/1")):
            with patch("src.platform.benchmark.source_materializer.settings.social_external_uri_instagram_enabled", platform == "INSTAGRAM"), \
                 patch("src.platform.benchmark.source_materializer.settings.social_external_uri_tiktok_enabled", platform == "TIKTOK"), \
                 patch("src.platform.benchmark.apify_social_video_uri.resolve_apify_external_video_uri", return_value=SimpleNamespace(uri="https://cdn.example/video.mp4", duration_seconds=12.0, source_text="  원문\n#태그  ", platform=platform, selected_field="videoUrl", kvs_store_id="STORE" if platform == "TIKTOK" else "", kvs_record_key="video.mp4" if platform == "TIKTOK" else "")) as resolve_uri, \
                 patch("src.platform.benchmark.source_materializer._download_local_video_source") as download:
                prepared = prepare_benchmark_source(source_url=url, platform_type=platform, project_id="p", benchmark_submission_id="s")
            resolve_uri.assert_called_once_with(platform_type=platform, source_url=url, project_id="p", benchmark_submission_id="s")
            self.assertEqual(prepared.mode, "apify_external_uri")
            self.assertEqual(prepared.source_text, "  원문\n#태그  ")
            self.assertIsNone(prepared.local_path)
            self.assertEqual(prepared.external_uri_platform, platform)
            self.assertEqual(prepared.apify_kvs_store_id, "STORE" if platform == "TIKTOK" else None)
            download.assert_not_called()
    def test_reference_duration_normalization_rounds_down_without_changing_shared_source_type(self):
        self.assertEqual(normalize_duration_sec(84.1239), Decimal("84.123"))
        self.assertEqual(normalize_duration_sec(180.0009), Decimal("180.000"))
        with self.assertRaises(BenchmarkSourceMaterializationError):
            normalize_duration_sec(180.001)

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

    def test_prepare_youtube_uses_supplied_duration_without_any_subprocess(self):
        with patch("src.platform.benchmark.source_materializer.subprocess.run") as run, \
             patch("src.platform.benchmark.source_materializer.fetch_youtube_video_duration") as api, \
             patch("src.platform.benchmark.source_materializer._download_local_video_source") as download:
            prepared = prepare_benchmark_source(
                source_url="https://www.youtube.com/watch?v=abc123",
                platform_type="YOUTUBE",
                project_id="project",
                benchmark_submission_id="submission",
                duration_sec=84.5129,
            )
        self.assertEqual(prepared.mode, "direct-url")
        self.assertEqual(prepared.duration_sec, 84.512)
        run.assert_not_called()
        api.assert_not_called()
        download.assert_not_called()

    def test_prepare_youtube_without_supplied_duration_uses_data_api_not_subprocess(self):
        with patch("src.platform.benchmark.source_materializer.subprocess.run") as run, \
             patch("src.platform.benchmark.source_materializer.fetch_youtube_video_duration", return_value=84.5) as api:
            prepared = prepare_benchmark_source(
                source_url="https://www.youtube.com/watch?v=abc123",
                platform_type="YOUTUBE",
                project_id="project",
                benchmark_submission_id="submission",
            )
        self.assertEqual(prepared.duration_sec, 84.5)
        api.assert_called_once_with(video_id="abc123", project_id="project", benchmark_submission_id="submission")
        run.assert_not_called()

    def test_prepare_instagram_uses_exact_downloaded_media_for_ffprobe_duration(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            local_path = Path(temp_dir) / "source.mp4"
            local_path.write_bytes(b"fixture")
            with patch("src.platform.benchmark.source_materializer._download_local_video_source") as download, \
                 patch("src.platform.benchmark.source_materializer._find_downloaded_video", return_value=local_path), \
                 patch("src.platform.benchmark.source_materializer._probe_local_video_duration_sec", return_value=12.25) as ffprobe:
                prepared = prepare_benchmark_source(
                    source_url="https://www.instagram.com/reel/demo/",
                    platform_type="INSTAGRAM",
                    project_id="project",
                    benchmark_submission_id="submission",
                )
        download.assert_called_once()
        ffprobe.assert_called_once_with(local_path)
        self.assertEqual(prepared.mode, "downloaded-video")
        self.assertEqual(prepared.duration_sec, 12.25)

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

    def test_prepare_tiktok_source_tries_configured_cookie_before_public_fallback(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            work_dir = Path(tmp_dir) / "benchmark_sources" / "project" / "submission"
            cookie_file = Path(tmp_dir) / "tiktok_cookies.txt"
            cookie_file.write_text("# Netscape HTTP Cookie File\n.tiktok.com\tTRUE\t/\tTRUE\t1\tsid_tt\tabc\n")
            commands: list[list[str]] = []

            def fake_run(*args, **kwargs):
                command = args[0]
                commands.append(command)
                if command[0] == "gallery-dl" and "--cookies" in command:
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
        self.assertIn("--cookies", commands[0])
        self.assertIn(str(cookie_file), commands[0])
        self.assertNotIn("--cookies", commands[1])
        self.assertEqual(prepared.mode, "downloaded-video")
        self.assertEqual(prepared.duration_sec, 8.5)
        self.assertIsNone(prepared.source_metadata)
        self.assertIsNone(prepared.source_text)
        self.assertFalse(any("--write-info-json" in command for command in commands))

    def test_prepare_tiktok_source_exhausts_cookie_providers_before_public_fallback(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            work_dir = Path(tmp_dir) / "benchmark_sources" / "project" / "submission"
            cookie_file = Path(tmp_dir) / "tiktok_cookies.txt"
            cookie_file.write_text("# Netscape HTTP Cookie File\n.tiktok.com\tTRUE\t/\tTRUE\t1\tsid_tt\tabc\n")
            commands: list[list[str]] = []

            def fake_run(*args, **kwargs):
                command = args[0]
                commands.append(command)
                if command[0] in {"gallery-dl", "yt-dlp"} and "--cookies" in command:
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
        self.assertIn("--cookies", commands[0])
        self.assertIn("--cookies", commands[1])
        self.assertNotIn("--cookies", commands[2])
        self.assertEqual(prepared.mode, "downloaded-video")

    def test_prepare_tiktok_source_does_not_mask_public_fallback_timeout_with_cookie_auth(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            cookie_file = Path(tmp_dir) / "tiktok_cookies.txt"
            cookie_file.write_text("# Netscape HTTP Cookie File\n.tiktok.com\tTRUE\t/\tTRUE\t1\tsid_tt\tabc\n")
            commands: list[list[str]] = []

            def fake_run(*args, **kwargs):
                command = args[0]
                commands.append(command)
                if "--cookies" in command:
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

        self.assertIn("--cookies", commands[0])
        self.assertNotIn("--cookies", commands[1])

    def test_prepare_tiktok_source_rejects_missing_configured_cookie_before_download(self):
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
                with self.assertRaisesRegex(BenchmarkSourceAuthenticationError, "platform cookies file does not exist"):
                    prepare_benchmark_source(
                        source_url="https://www.tiktok.com/@demo/video/1",
                        platform_type="TIKTOK",
                        project_id="project",
                        benchmark_submission_id="submission",
                    )

        self.assertEqual(commands, [])

    def test_prepare_tiktok_source_reports_missing_cookie_file_before_public_fallback(self):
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

        self.assertEqual(commands, [])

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
        with patch("src.platform.benchmark.source_materializer.fetch_youtube_video_duration", return_value=181.0), \
             patch("src.platform.benchmark.source_materializer.subprocess.run") as run:
            with self.assertRaisesRegex(BenchmarkSourceDurationExceededError, BENCHMARK_SOURCE_TOO_LONG_MESSAGE):
                prepare_benchmark_source(
                    source_url="https://www.youtube.com/shorts/demo",
                    platform_type="YOUTUBE",
                    project_id="project",
                    benchmark_submission_id="submission",
                )
        run.assert_not_called()

    def test_prepare_youtube_source_fails_closed_when_data_api_is_unavailable(self):
        with patch(
            "src.platform.benchmark.source_materializer.fetch_youtube_video_duration",
            side_effect=YouTubeDataApiError("VIDEO_UNAVAILABLE"),
        ), patch("src.platform.benchmark.source_materializer.subprocess.run") as run:
            with self.assertRaisesRegex(BenchmarkSourceMaterializationError, "youtube data api duration lookup failed"):
                prepare_benchmark_source(
                    source_url="https://www.youtube.com/shorts/demo",
                    platform_type="YOUTUBE",
                    project_id="project",
                    benchmark_submission_id="submission",
                )
        run.assert_not_called()

    def test_prepare_youtube_source_accepts_video_at_limit(self):
        with patch("src.platform.benchmark.source_materializer.fetch_youtube_video_duration", return_value=180), \
             patch("src.platform.benchmark.source_materializer.subprocess.run") as run:
            prepared = prepare_benchmark_source(
                source_url="https://www.youtube.com/shorts/demo",
                platform_type="YOUTUBE",
                project_id="project",
                benchmark_submission_id="submission",
            )

        self.assertEqual(prepared.mode, "direct-url")
        self.assertEqual(prepared.duration_sec, 180.0)
        self.assertEqual(prepared.thumbnail_url, "")
        run.assert_not_called()

    def test_prepare_youtube_source_rejects_duration_above_canonical_limit(self):
        with patch("src.platform.benchmark.source_materializer.fetch_youtube_video_duration", return_value=180.5), \
             patch("src.platform.benchmark.source_materializer.subprocess.run") as run:
            with self.assertRaises(BenchmarkSourceDurationExceededError):
                prepare_benchmark_source(
                    source_url="https://www.youtube.com/shorts/demo",
                    platform_type="YOUTUBE",
                    project_id="project",
                    benchmark_submission_id="submission",
                )
        run.assert_not_called()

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
                                 "caption": "Original caption", "videoPlayCount": 0,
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
        self.assertEqual(prepared.source_metadata["viewCount"], 0)
        self.assertEqual(prepared.source_text, "Original caption")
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

    def test_explicit_restriction_never_falls_back_to_local_download(self):
        from src.platform.benchmark.source_materializer import BenchmarkSourceAccessRestrictedError
        for description, code in (("This content is age-restricted", "SOURCE_AGE_RESTRICTED"), (None, "SOURCE_ACCESS_RESTRICTED")):
            with self.subTest(description=description), tempfile.TemporaryDirectory() as tmp_dir, \
                 patch("src.platform.benchmark.source_materializer.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.source_materializer.settings.social_external_uri_instagram_enabled", False), \
                 patch("src.platform.benchmark.source_materializer.settings.instagram_source_provider", "apify,local"), \
                 patch("src.platform.benchmark.apify_instagram_source.settings.apify_token", "token"), \
                 patch("src.platform.benchmark.apify_instagram_source.requests.post", return_value=FakeResponse(payload=[{"error": "restricted_page", "errorDescription": description}])), \
                 patch("src.platform.benchmark.apify_instagram_source.requests.get") as download, \
                 patch("src.platform.benchmark.source_materializer.subprocess.run") as local:
                with self.assertRaises(BenchmarkSourceAccessRestrictedError) as raised:
                    prepare_benchmark_source(source_url="https://www.instagram.com/reel/demo/", platform_type="INSTAGRAM", project_id="project", benchmark_submission_id="submission")
                self.assertEqual(raised.exception.code, code)
                download.assert_not_called()
                local.assert_not_called()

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
