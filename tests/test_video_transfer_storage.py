"""Disk-slot ownership, bounds and crash recovery without live provider calls."""
from contextlib import ExitStack
import multiprocessing
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from src.platform.benchmark import video_transfer_storage as storage


def _hold_slot(root, ready):
    storage.settings.video_transfer_tmp_dir = root
    with storage.acquire_video_transfer_slot(reference_analysis_id="child") as lease:
        (lease.directory / "partial.mp4").write_bytes(b"partial")
        ready.set()
        threading.Event().wait(30)


class VideoTransferStorageTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve() / "video"
        self.patches = [
            patch.object(storage.settings, "video_transfer_tmp_dir", str(self.root)),
            patch.object(storage.settings, "video_transfer_concurrency", 10),
            patch.object(storage.settings, "video_transfer_wait_seconds", 0.05),
            patch.object(storage.settings, "video_transfer_min_free_bytes", 0),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(self.temp.cleanup)

    def test_ten_slots_eleventh_timeout_cleanup_and_idempotent_release(self):
        with ExitStack() as owners:
            leases = [owners.enter_context(storage.acquire_video_transfer_slot(reference_analysis_id=str(index))) for index in range(10)]
            self.assertEqual({lease.directory.name for lease in leases}, {f"slot-{index}" for index in range(10)})
            last = leases[-1]
            (last.directory / "video.mp4").write_bytes(b"data")
            with self.assertRaises(TimeoutError):
                with storage.acquire_video_transfer_slot(reference_analysis_id="eleventh"):
                    self.fail("eleventh slot acquired")
            last.release()
            with storage.acquire_video_transfer_slot(reference_analysis_id="reuse") as reused:
                self.assertEqual(reused.directory, last.directory)
                self.assertEqual(list(reused.directory.iterdir()), [])
                (reused.directory / "new.mp4").write_bytes(b"new")
                last.release()
                self.assertTrue((reused.directory / "new.mp4").exists())
        self.assertEqual({p.name for p in self.root.iterdir()}, {f"slot-{index}.lock" for index in range(10)})

    def test_waiter_starts_only_after_owner_release(self):
        acquired = threading.Event()
        errors = []
        with patch.object(storage.settings, "video_transfer_wait_seconds", 1):
            with ExitStack() as owners:
                leases = [owners.enter_context(storage.acquire_video_transfer_slot(reference_analysis_id=str(index))) for index in range(10)]
                first = leases[-1]
                def wait_for_slot():
                    try:
                        with storage.acquire_video_transfer_slot(reference_analysis_id="waiting"):
                            acquired.set()
                    except BaseException as exc:
                        errors.append(exc)
                thread = threading.Thread(target=wait_for_slot)
                thread.start()
                self.assertFalse(acquired.wait(0.05))
                first.release()
                thread.join(3)
                self.assertFalse(thread.is_alive())
                self.assertTrue(acquired.is_set())
                self.assertEqual(errors, [])

    def test_nested_symlink_cleanup_preserves_outside_data(self):
        outside = Path(self.temp.name).resolve() / "outside"
        outside.mkdir()
        sentinel = outside / "keep"
        sentinel.write_bytes(b"keep")
        with storage.acquire_video_transfer_slot(reference_analysis_id="nested") as lease:
            (lease.directory / "link").symlink_to(outside, target_is_directory=True)
        self.assertEqual(sentinel.read_bytes(), b"keep")

    def test_reserved_capacity_boundary_and_enospc_creation(self):
        minimum = 5 * 1024**3
        reservation = 10 * storage.settings.benchmark_source_video_asset_max_upload_bytes
        fake = type("Stat", (), {"f_bavail": minimum + reservation, "f_frsize": 1, "f_favail": 20})()
        with patch.object(storage.settings, "video_transfer_min_free_bytes", minimum), patch.object(storage.os, "statvfs", return_value=fake):
            with storage.acquire_video_transfer_slot(reference_analysis_id="boundary"):
                pass
            fake.f_bavail -= 1
            with self.assertRaises(OSError):
                with storage.acquire_video_transfer_slot(reference_analysis_id="below"):
                    self.fail("reservation not protected")
        original_mkdir = Path.mkdir
        def fail_slot(path, *args, **kwargs):
            if path.name.startswith("slot-"):
                raise OSError(28, "No space left on device")
            return original_mkdir(path, *args, **kwargs)
        with patch.object(Path, "mkdir", new=fail_slot):
            with self.assertRaises(OSError):
                with storage.acquire_video_transfer_slot(reference_analysis_id="full"):
                    self.fail("disk write failed")
        with storage.acquire_video_transfer_slot(reference_analysis_id="recovered"):
            pass

    def test_correlated_success_and_failure_logs(self):
        with self.assertLogs(storage.logger, level="INFO") as logs:
            with storage.acquire_video_transfer_slot(reference_analysis_id="analysis-123") as lease:
                with patch.object(storage, "_clean_slot", side_effect=OSError("private-url")):
                    with self.assertRaises(OSError):
                        lease.release()
        text = "\n".join(logs.output)
        self.assertIn("slot acquired: reference_analysis_id='analysis-123'", text)
        self.assertIn("cleanup failed: reference_analysis_id='analysis-123'", text)
        self.assertIn("wait_ms=", text)
        self.assertNotIn("private-url", text)

    def test_cancel_before_and_during_wait(self):
        event = threading.Event()
        event.set()
        with self.assertRaises(storage.VideoTransferCancelled):
            with storage.acquire_video_transfer_slot(reference_analysis_id="cancel", cancel_event=event):
                self.fail("cancelled acquired")
        event.clear()
        with ExitStack() as owners:
            for index in range(10):
                owners.enter_context(storage.acquire_video_transfer_slot(reference_analysis_id=str(index)))
            timer = threading.Timer(0.01, event.set)
            timer.start()
            try:
                with self.assertRaises(storage.VideoTransferCancelled):
                    with storage.acquire_video_transfer_slot(reference_analysis_id="cancel", cancel_event=event):
                        self.fail("cancelled acquired")
            finally:
                timer.join()

    def test_reaper_skips_active_and_reclaims_crashed_process(self):
        context = multiprocessing.get_context("fork")
        ready = context.Event()
        child = context.Process(target=_hold_slot, args=(str(self.root), ready))
        child.start()
        try:
            self.assertTrue(ready.wait(5))
            self.assertEqual(storage.reap_video_transfer_slots()["skipped"], 1)
            self.assertTrue((self.root / "slot-0" / "partial.mp4").exists())
            child.terminate()
            child.join(5)
            storage.reap_video_transfer_slots()
            self.assertFalse((self.root / "slot-0").exists())
            self.assertTrue((self.root / "slot-0.lock").exists())
        finally:
            if child.is_alive():
                child.terminate()
                child.join(5)

    def test_reaper_reclaims_slots_two_through_nine_and_skips_active_last_slot(self):
        with ExitStack() as owners:
            leases = [owners.enter_context(storage.acquire_video_transfer_slot(reference_analysis_id=str(index))) for index in range(10)]
            for lease in leases[:-1]:
                lease.release()
                lease.directory.mkdir()
                (lease.directory / "partial.mp4").write_bytes(b"stale")
            (leases[-1].directory / "active.mp4").write_bytes(b"active")
            self.assertEqual(storage.reap_video_transfer_slots(), {"deleted": 9, "skipped": 1, "errors": 0})
            self.assertTrue((leases[-1].directory / "active.mp4").exists())
            self.assertFalse(any((self.root / f"slot-{index}").exists() for index in range(9)))
        self.assertFalse((self.root / "slot-9").exists())

    def test_cleanup_failure_releases_lock_but_requires_cleanup_before_reuse(self):
        with storage.acquire_video_transfer_slot(reference_analysis_id="a") as lease:
            (lease.directory / "video").write_bytes(b"data")
            with patch.object(storage, "_clean_slot", side_effect=OSError("blocked")):
                with self.assertRaises(OSError):
                    lease.release()
        with patch.object(storage, "_clean_slot", side_effect=OSError("blocked")):
            with self.assertRaises(OSError):
                with storage.acquire_video_transfer_slot(reference_analysis_id="b"):
                    self.fail("dirty slot reused")
        with storage.acquire_video_transfer_slot(reference_analysis_id="c") as lease:
            self.assertEqual(list(lease.directory.iterdir()), [])

    def test_dirty_slot_does_not_block_healthy_slot_or_reaper(self):
        self.root.mkdir(mode=0o700)
        dirty, healthy = self.root / "slot-0", self.root / "slot-1"
        dirty.mkdir()
        healthy.mkdir()
        (dirty / "data").write_bytes(b"dirty")
        (healthy / "data").write_bytes(b"stale")
        original_clean = storage._clean_slot
        def clean(directory):
            if directory == dirty:
                raise OSError("uncleanable")
            return original_clean(directory)
        with patch.object(storage, "_clean_slot", side_effect=clean):
            counts = storage.reap_video_transfer_slots()
            self.assertEqual(counts, {"deleted": 1, "skipped": 0, "errors": 1})
            self.assertTrue((dirty / "data").exists())
            self.assertFalse(healthy.exists())
            with storage.acquire_video_transfer_slot(reference_analysis_id="healthy") as lease:
                self.assertEqual(lease.directory, healthy)
        self.assertTrue((dirty / "data").exists())

    def test_all_dirty_slots_fail_without_waiting(self):
        with patch.object(storage, "_clean_slot", side_effect=OSError("uncleanable")) as clean, patch.object(storage.time, "sleep") as sleep:
            with self.assertRaises(OSError):
                with storage.acquire_video_transfer_slot(reference_analysis_id="dirty"):
                    self.fail("dirty acquired")
        self.assertEqual(clean.call_count, 10)
        sleep.assert_not_called()

    def test_free_space_and_inode_admission_fail_closed(self):
        fake = type("Stat", (), {"f_bavail": 1, "f_frsize": 4096, "f_favail": 100})()
        with patch.object(storage.os, "statvfs", return_value=fake):
            with self.assertRaises(OSError):
                with storage.acquire_video_transfer_slot(reference_analysis_id="low"):
                    self.fail("insufficient free space")
        fake.f_bavail = 10**9
        fake.f_favail = 19
        with patch.object(storage.os, "statvfs", return_value=fake):
            with self.assertRaises(OSError):
                with storage.acquire_video_transfer_slot(reference_analysis_id="low"):
                    self.fail("no inodes")

    def test_symlinks_and_invalid_slot_count_rejected(self):
        outside = Path(self.temp.name).resolve() / "outside"
        outside.mkdir()
        self.root.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            storage.reap_video_transfer_slots()
        self.root.unlink()
        self.root.mkdir(mode=0o700)
        (self.root / "slot-0.lock").symlink_to(outside / "lock")
        self.assertEqual(storage.reap_video_transfer_slots()["errors"], 1)
        (self.root / "slot-0.lock").unlink()
        (self.root / "slot-0").symlink_to(outside, target_is_directory=True)
        with storage.acquire_video_transfer_slot(reference_analysis_id="link") as lease:
            self.assertEqual(lease.directory.name, "slot-1")
        self.assertTrue((self.root / "slot-0").is_symlink())
        for count in (2, 9, 11):
            with self.subTest(count=count), patch.object(storage.settings, "video_transfer_concurrency", count):
                with self.assertRaisesRegex(ValueError, "must be exactly 10"):
                    storage.reap_video_transfer_slots()

    def test_mount_validation_requires_exact_real_disk_mount(self):
        with patch.object(storage.Path, "read_text", return_value="1 0 8:1 / / rw - ext4 /dev/root rw\n"):
            with self.assertRaises(RuntimeError):
                storage._validate_disk_mount(self.root)
        for filesystem in ("tmpfs", "ramfs", "overlay"):
            mountinfo = f"1 0 0:1 / {self.root} rw - {filesystem} device rw\n"
            with patch.object(storage.Path, "read_text", return_value=mountinfo):
                with self.assertRaises(RuntimeError):
                    storage._validate_disk_mount(self.root)
        mountinfo = f"1 0 8:1 / {self.root} rw - ext4 /dev/root rw\n"
        with patch.object(storage.Path, "read_text", return_value=mountinfo):
            storage._validate_disk_mount(self.root)

    def test_startup_reaps_crashed_downloads_before_space_admission(self):
        self.root.mkdir(mode=0o700)
        for index in range(10):
            slot = self.root / f"slot-{index}"
            slot.mkdir()
            (slot / "partial.mp4").write_bytes(b"stale")
        minimum = 5 * 1024**3
        reservation = 10 * storage.settings.benchmark_source_video_asset_max_upload_bytes
        capacities = []
        def disk_capacity(root):
            stale = any(root.glob("slot-*/partial.mp4"))
            available = minimum if stale else minimum + reservation
            capacities.append(available)
            return type("Stat", (), {"f_bavail": available, "f_frsize": 1, "f_favail": 100})()
        with patch.object(storage, "_validate_disk_mount"), patch.object(storage.settings, "video_transfer_min_free_bytes", minimum), patch.object(storage.os, "statvfs", side_effect=disk_capacity):
            storage.validate_video_transfer_storage()
        self.assertTrue(capacities)
        self.assertEqual(set(capacities), {minimum + reservation})
        self.assertFalse(any(self.root.glob("slot-*/*.mp4")))

    def test_startup_validates_mount_uid_write_and_reaps(self):
        with patch.object(storage, "_validate_disk_mount") as mount:
            storage.validate_video_transfer_storage()
        mount.assert_called_once_with(self.root)
        self.assertEqual(len(list(self.root.glob("*.lock"))), 10)


if __name__ == "__main__":
    unittest.main()
