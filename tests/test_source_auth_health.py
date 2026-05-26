import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.platform.benchmark.source_auth_health import (
    collect_source_auth_health,
    emit_source_auth_health_logs,
)


class SourceAuthHealthTest(unittest.TestCase):
    def test_collects_missing_cookie_files_without_values(self):
        with patch("src.platform.benchmark.source_auth_health.settings.instagram_cookies_file", ""), \
             patch("src.platform.benchmark.source_auth_health.settings.instagram_source_provider", "local"), \
             patch("src.platform.benchmark.source_auth_health.settings.tiktok_cookies_file", ""):
            snapshots = collect_source_auth_health()

        by_platform = {snapshot.platform: snapshot for snapshot in snapshots}
        self.assertEqual(by_platform["INSTAGRAM"].health_status, "missing")
        self.assertFalse(by_platform["INSTAGRAM"].cookie_file_configured)
        self.assertEqual(by_platform["TIKTOK"].health_status, "missing")

    def test_collects_instagram_managed_provider_as_healthy_without_cookie_file(self):
        with patch("src.platform.benchmark.source_auth_health.settings.instagram_source_provider", "apify"), \
             patch("src.platform.benchmark.source_auth_health.settings.instagram_cookies_file", ""), \
             patch("src.platform.benchmark.source_auth_health.settings.tiktok_cookies_file", ""):
            snapshot = {item.platform: item for item in collect_source_auth_health()}["INSTAGRAM"]

        self.assertEqual(snapshot.health_status, "managed_provider")
        self.assertFalse(snapshot.cookie_file_configured)
        self.assertTrue(snapshot.required_cookie_present)

    def test_collects_instagram_cookie_sessionid_and_age(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "instagram_cookies.txt"
            path.write_text("# Netscape HTTP Cookie File\n.instagram.com\tTRUE\t/\tTRUE\t1\tsessionid\tsecret\n")
            modified_at = time.time() - 3600
            path.touch()
            import os
            os.utime(path, (modified_at, modified_at))

            with patch("src.platform.benchmark.source_auth_health.settings.instagram_cookies_file", str(path)), \
                 patch("src.platform.benchmark.source_auth_health.settings.instagram_source_provider", "local"), \
                 patch("src.platform.benchmark.source_auth_health.settings.instagram_cookies_max_age_hours", 24.0), \
                 patch("src.platform.benchmark.source_auth_health.settings.tiktok_cookies_file", ""):
                snapshot = {item.platform: item for item in collect_source_auth_health()}["INSTAGRAM"]

        self.assertEqual(snapshot.health_status, "ok")
        self.assertTrue(snapshot.cookie_file_present)
        self.assertTrue(snapshot.required_cookie_present)
        self.assertIsNotNone(snapshot.cookie_file_age_hours)
        self.assertGreater(snapshot.cookie_file_age_hours or 0, 0.9)

    def test_collects_tiktok_required_cookie_missing(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "tiktok_cookies.txt"
            path.write_text("# Netscape HTTP Cookie File\n.tiktok.com\tTRUE\t/\tTRUE\t1\tcsrf_session_id\tsecret\n")

            with patch("src.platform.benchmark.source_auth_health.settings.instagram_cookies_file", ""), \
                 patch("src.platform.benchmark.source_auth_health.settings.instagram_source_provider", "local"), \
                 patch("src.platform.benchmark.source_auth_health.settings.tiktok_cookies_file", str(path)):
                snapshot = {item.platform: item for item in collect_source_auth_health()}["TIKTOK"]

        self.assertEqual(snapshot.health_status, "required_cookie_missing")
        self.assertTrue(snapshot.cookie_file_present)
        self.assertFalse(snapshot.required_cookie_present)

    def test_cookie_name_near_miss_is_not_treated_as_present(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "instagram_cookies.txt"
            path.write_text("# Netscape HTTP Cookie File\n.instagram.com\tTRUE\t/\tTRUE\t1\tsessionid_old\tsecret\n")

            with patch("src.platform.benchmark.source_auth_health.settings.instagram_cookies_file", str(path)), \
                 patch("src.platform.benchmark.source_auth_health.settings.instagram_source_provider", "local"), \
                 patch("src.platform.benchmark.source_auth_health.settings.tiktok_cookies_file", ""):
                snapshot = {item.platform: item for item in collect_source_auth_health()}["INSTAGRAM"]

        self.assertEqual(snapshot.health_status, "required_cookie_missing")
        self.assertFalse(snapshot.required_cookie_present)

    def test_cookie_header_style_exact_assignment_is_treated_as_present(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "instagram_cookies.txt"
            path.write_text("csrftoken=abc; sessionid=secret-value; sessionid_old=stale")

            with patch("src.platform.benchmark.source_auth_health.settings.instagram_cookies_file", str(path)), \
                 patch("src.platform.benchmark.source_auth_health.settings.instagram_source_provider", "local"), \
                 patch("src.platform.benchmark.source_auth_health.settings.instagram_cookies_max_age_hours", 24.0), \
                 patch("src.platform.benchmark.source_auth_health.settings.tiktok_cookies_file", ""):
                snapshot = {item.platform: item for item in collect_source_auth_health()}["INSTAGRAM"]

        self.assertEqual(snapshot.health_status, "ok")
        self.assertTrue(snapshot.required_cookie_present)

    def test_collects_stale_cookie_file(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "instagram_cookies.txt"
            path.write_text("# Netscape HTTP Cookie File\n.instagram.com\tTRUE\t/\tTRUE\t1\tsessionid\tsecret\n")
            modified_at = time.time() - 7200
            import os
            os.utime(path, (modified_at, modified_at))

            with patch("src.platform.benchmark.source_auth_health.settings.instagram_cookies_file", str(path)), \
                 patch("src.platform.benchmark.source_auth_health.settings.instagram_source_provider", "local"), \
                 patch("src.platform.benchmark.source_auth_health.settings.instagram_cookies_max_age_hours", 1.0), \
                 patch("src.platform.benchmark.source_auth_health.settings.tiktok_cookies_file", ""):
                snapshot = {item.platform: item for item in collect_source_auth_health()}["INSTAGRAM"]

        self.assertEqual(snapshot.health_status, "stale")
        self.assertTrue(snapshot.required_cookie_present)

    def test_emit_logs_does_not_log_cookie_values(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "instagram_cookies.txt"
            path.write_text("# Netscape HTTP Cookie File\n.instagram.com\tTRUE\t/\tTRUE\t1\tsessionid\tsecret-value\n")
            logger = Mock()

            with patch("src.platform.benchmark.source_auth_health.settings.instagram_cookies_file", str(path)), \
                 patch("src.platform.benchmark.source_auth_health.settings.instagram_source_provider", "local"), \
                 patch("src.platform.benchmark.source_auth_health.settings.tiktok_cookies_file", ""), \
                 patch("src.platform.benchmark.source_auth_health.record_source_auth_health") as record_metric:
                emit_source_auth_health_logs(logger=logger)

        rendered = " ".join(str(call) for call in logger.info.call_args_list)
        self.assertIn("benchmark source auth health", rendered)
        self.assertNotIn("secret-value", rendered)
        self.assertNotIn(str(path), rendered)
        self.assertTrue(record_metric.called)


if __name__ == "__main__":
    unittest.main()
