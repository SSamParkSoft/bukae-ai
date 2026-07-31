from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.platform.reference_intelligence.reference_source_reaper import (
    reap_expired_reference_workdirs,
)


REFERENCE_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
OTHER_REFERENCE_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


class ReferenceSourceReaperTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.settings_patch = patch(
            "src.platform.reference_intelligence.reference_source_reaper.settings.temp_dir",
            self.temp_dir.name,
        )
        self.settings_patch.start()
        self.addCleanup(self.settings_patch.stop)

    def _namespace(self, root_name: str, reference_id: str = REFERENCE_ID) -> Path:
        path = Path(self.temp_dir.name) / root_name / f"reference-{reference_id}" / f"reference-{reference_id}"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @staticmethod
    def _set_tree_mtime(path: Path, mtime: float) -> None:
        for child in sorted(path.rglob("*"), key=lambda item: len(item.parts), reverse=True):
            os.utime(child, (mtime, mtime), follow_symlinks=False)
        os.utime(path.parent.parent, (mtime, mtime), follow_symlinks=False)
        os.utime(path.parent, (mtime, mtime), follow_symlinks=False)
        os.utime(path, (mtime, mtime), follow_symlinks=False)

    def test_newest_entry_mtime_controls_eligibility(self):
        now = 2_000_000.0
        workdir = self._namespace("benchmark_sources")
        stale_file = workdir / "source.mp4"
        stale_file.write_bytes(b"stale")
        self._set_tree_mtime(workdir, now - 86401)
        recent_file = workdir / "recent.marker"
        recent_file.write_bytes(b"recent")
        os.utime(recent_file, (now - 10, now - 10))

        retained = reap_expired_reference_workdirs(now=now)
        self.assertEqual(retained["deleted"], 0)
        self.assertTrue(workdir.exists())

        self._set_tree_mtime(workdir, now - 86401)
        removed = reap_expired_reference_workdirs(now=now)
        self.assertEqual(removed["deleted"], 1)
        self.assertFalse(workdir.exists())

    def test_deletes_only_expired_reference_namespace_dirs_under_benchmark_roots(self):
        now = 2_000_000.0
        source_dir = self._namespace("benchmark_sources")
        thumbnail_dir = self._namespace("benchmark_thumbnails", OTHER_REFERENCE_ID)
        source_dir.joinpath("source.mp4").write_bytes(b"source")
        thumbnail_dir.joinpath("thumbnail.jpg").write_bytes(b"thumbnail")
        self._set_tree_mtime(source_dir, now - 86401)
        self._set_tree_mtime(thumbnail_dir, now - 86401)

        result = reap_expired_reference_workdirs(now=now)

        self.assertEqual(result["deleted"], 2)
        self.assertFalse(source_dir.exists())
        self.assertFalse(thumbnail_dir.exists())
        self.assertFalse(source_dir.parent.exists())
        self.assertFalse(thumbnail_dir.parent.exists())

    def test_preserves_recent_reference_namespace_and_non_reference_paths(self):
        now = 2_000_000.0
        recent_dir = self._namespace("benchmark_sources")
        recent_dir.joinpath("source.mp4").write_bytes(b"recent")
        self._set_tree_mtime(recent_dir, now - 10)
        ordinary_dir = Path(self.temp_dir.name) / "benchmark_sources" / "project" / "submission"
        ordinary_dir.mkdir(parents=True)
        ordinary_dir.joinpath("source.mp4").write_bytes(b"ordinary")
        self._set_tree_mtime(ordinary_dir, now - 86401)

        result = reap_expired_reference_workdirs(now=now)

        self.assertEqual(result["deleted"], 0)
        self.assertTrue(recent_dir.exists())
        self.assertTrue(ordinary_dir.exists())

    def test_rejects_path_escape_symlink_and_mismatched_namespace(self):
        now = 2_000_000.0
        root = Path(self.temp_dir.name) / "benchmark_sources"
        root.mkdir(parents=True)
        escaped_target = Path(self.temp_dir.name) / "escaped"
        escaped_target.mkdir()
        escaped_target.joinpath("keep.txt").write_text("keep")

        symlink_namespace = root / f"reference-{REFERENCE_ID}"
        symlink_namespace.symlink_to(escaped_target, target_is_directory=True)

        mismatched = root / f"reference-{OTHER_REFERENCE_ID}"
        (mismatched / f"reference-{REFERENCE_ID}").mkdir(parents=True)
        (mismatched / f"reference-{REFERENCE_ID}" / "source.mp4").write_bytes(b"keep")

        nested_symlink = self._namespace("benchmark_thumbnails")
        nested_target = Path(self.temp_dir.name) / "nested-target"
        nested_target.mkdir()
        nested_symlink.joinpath("source").symlink_to(nested_target, target_is_directory=True)

        result = reap_expired_reference_workdirs(now=now, max_age_seconds=0)

        self.assertEqual(result["deleted"], 0)
        self.assertTrue(escaped_target.exists())
        self.assertTrue(mismatched.exists())
        self.assertTrue(nested_symlink.exists())

    def test_is_idempotent_when_directory_already_absent(self):
        now = 2_000_000.0
        workdir = self._namespace("benchmark_sources")
        workdir.joinpath("source.mp4").write_bytes(b"source")
        self._set_tree_mtime(workdir, now - 86401)

        first = reap_expired_reference_workdirs(now=now)
        second = reap_expired_reference_workdirs(now=now)

        self.assertEqual(first["deleted"], 1)
        self.assertEqual(second["deleted"], 0)
        self.assertEqual(second["errors"], 0)


if __name__ == "__main__":
    unittest.main()
