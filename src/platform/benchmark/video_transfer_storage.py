"""Process-safe disk leases for bounded Gemini video transfers.

Locks are permanent: unlinking one would let another process lock a different
inode for the same slot. Data is removed while its lock is still held, both
before admission and after transfer. No caller may use a released path again.
"""
from contextlib import contextmanager
import errno
import fcntl
import logging
import os
from pathlib import Path
import re
import shutil
import stat
import threading
import time

from src.utils.settings import settings

logger = logging.getLogger(__name__)
_SLOT_COUNT = 10
_POLL_SECONDS = 0.05


class VideoTransferCancelled(RuntimeError):
    """Cancellation arrived before a transfer obtained disk ownership."""


def _root() -> Path:
    if settings.video_transfer_concurrency != _SLOT_COUNT:
        raise ValueError("VIDEO_TRANSFER_CONCURRENCY must be exactly 10")
    root = Path(settings.video_transfer_tmp_dir)
    if not root.is_absolute() or ".." in root.parts:
        raise ValueError("VIDEO_TRANSFER_TMP_DIR must be an absolute bounded path")
    # Check every ancestor before mkdir: resolve() alone would hide symlinks.
    for item in reversed((root, *root.parents)):
        if item.is_symlink():
            raise OSError(errno.ELOOP, "Video transfer root must not contain symlinks")
        if item.exists() and not item.is_dir():
            raise NotADirectoryError(str(item))
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.stat().st_uid != os.geteuid():
        raise PermissionError("Video transfer root must belong to the worker UID")
    if stat.S_IMODE(root.stat().st_mode) & 0o077:
        raise PermissionError("Video transfer root must have private permissions")
    return root


def _validate_disk_mount(root: Path) -> None:
    """Require the configured root itself to be a persistent Linux disk mount.

    A writable directory on overlay/tmpfs is insufficient: production must fail
    closed when its bind mount is omitted. Tests patch this boundary explicitly.
    """
    entries = Path("/proc/self/mountinfo").read_text().splitlines()
    filesystems = []
    for line in entries:
        fields = line.split()
        separator = fields.index("-")
        mountpoint = re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), fields[4])
        if mountpoint == str(root):
            filesystems.append(fields[separator + 1])
    # An allowlist excludes pseudo/RAM filesystems and Docker's overlay layer.
    if not filesystems or filesystems[-1] not in {"ext2", "ext3", "ext4", "xfs", "btrfs", "zfs", "f2fs", "bcachefs"}:
        raise RuntimeError("Video transfer root requires an explicit real disk mount")


def _check_capacity(root: Path) -> None:
    values = os.statvfs(root)
    # Reserve all ten fixed slots on every admission. This deliberately overreserves
    # instead of racing independent processes that are checking free bytes.
    reservation = _SLOT_COUNT * int(settings.benchmark_source_video_asset_max_upload_bytes)
    minimum = int(settings.video_transfer_min_free_bytes)
    if minimum < 0 or reservation <= 0:
        raise ValueError("Video transfer capacity settings must be nonnegative")
    if values.f_bavail * values.f_frsize < minimum + reservation or values.f_favail < _SLOT_COUNT * 2:
        raise OSError(errno.ENOSPC, "Insufficient video transfer disk capacity")


def _open_lock(root: Path, index: int) -> int:
    fd = os.open(root / f"slot-{index}.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.geteuid():
            raise PermissionError("Invalid video transfer lock inode")
        return fd
    except BaseException:
        os.close(fd)
        raise


def _clean_slot(directory: Path) -> None:
    if directory.is_symlink():
        raise OSError(errno.ELOOP, "Video transfer slot must not be a symlink")
    if directory.exists():
        if not directory.is_dir():
            raise NotADirectoryError(str(directory))
        shutil.rmtree(directory)
    if os.path.lexists(directory):
        raise OSError("Video transfer cleanup did not remove slot data")


class VideoTransferLease:
    """Own one locked directory until release; release is terminal, even on error."""

    def __init__(self, directory: Path, fd: int, reference_analysis_id: str):
        self.directory = directory
        self._fd = fd
        self._analysis_id = reference_analysis_id
        self._release_lock = threading.Lock()

    def release(self) -> None:
        with self._release_lock:
            if self._fd is None:
                return
            fd, self._fd = self._fd, None
            try:
                _clean_slot(self.directory)
                logger.info("Video transfer local cleanup success: reference_analysis_id=%r slot=%s", self._analysis_id, self.directory.name)
            except BaseException as exc:
                logger.error("Video transfer local cleanup failed: reference_analysis_id=%r slot=%s error_type=%s", self._analysis_id, self.directory.name, type(exc).__name__)
                raise
            finally:
                # A later owner must clean successfully before creating new data.
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                finally:
                    os.close(fd)


def _check_cancel(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise VideoTransferCancelled("Video transfer cancelled while waiting for disk")


@contextmanager
def acquire_video_transfer_slot(*, reference_analysis_id: str, cancel_event: threading.Event | None = None):
    """Wait at most 120 seconds by default, yielding exclusive disk ownership."""
    _check_cancel(cancel_event)
    root = _root()
    started = time.monotonic()
    deadline = started + max(0.0, float(settings.video_transfer_wait_seconds))
    lease = None
    dirty_slots: dict[int, OSError] = {}
    try:
        while lease is None:
            _check_cancel(cancel_event)
            for index in range(_SLOT_COUNT):
                if index in dirty_slots:
                    continue
                fd = _open_lock(root, index)
                try:
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        continue
                    _check_cancel(cancel_event)
                    directory = root / f"slot-{index}"
                    try:
                        _clean_slot(directory)
                    except OSError as exc:
                        # Quarantine only for this admission attempt. Another
                        # fixed slot remains usable; never create over old data.
                        dirty_slots[index] = exc
                        logger.error("Video transfer slot cleanup failed: reference_analysis_id=%r slot=%s error_type=%s", reference_analysis_id, directory.name, type(exc).__name__)
                        continue
                    _check_capacity(root)
                    _check_cancel(cancel_event)
                    directory.mkdir(mode=0o700)
                    lease = VideoTransferLease(directory, fd, reference_analysis_id)
                    fd = None
                    logger.info("Video transfer slot acquired: reference_analysis_id=%r slot=%s wait_ms=%.3f", reference_analysis_id, directory.name, (time.monotonic() - started) * 1000)
                    break
                finally:
                    if fd is not None:
                        os.close(fd)
            if lease is None:
                if len(dirty_slots) == _SLOT_COUNT:
                    raise OSError("No clean video transfer slots available") from next(iter(dirty_slots.values()))
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Video transfer disk slot wait timed out")
                if cancel_event is None:
                    time.sleep(min(_POLL_SECONDS, remaining))
                else:
                    cancel_event.wait(min(_POLL_SECONDS, remaining))
        yield lease
    except BaseException as exc:
        logger.warning("Video transfer slot failed: reference_analysis_id=%r error_type=%s", reference_analysis_id, type(exc).__name__)
        raise
    finally:
        if lease is not None:
            lease.release()


def reap_video_transfer_slots() -> dict[str, int]:
    """Clean only unlocked fixed slots; a live transfer always retains ownership."""
    root = _root()
    counts = {"deleted": 0, "skipped": 0, "errors": 0}
    for index in range(_SLOT_COUNT):
        fd = None
        try:
            fd = _open_lock(root, index)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                counts["skipped"] += 1
                continue
            directory = root / f"slot-{index}"
            present = os.path.lexists(directory)
            _clean_slot(directory)
            counts["deleted"] += int(present)
        except OSError as exc:
            counts["errors"] += 1
            logger.error("Video transfer reaper slot failed: slot=slot-%s error_type=%s", index, type(exc).__name__)
        finally:
            if fd is not None:
                os.close(fd)
    return counts


def validate_video_transfer_storage() -> None:
    """Validate mounted disk and UID access before exposing worker readiness."""
    root = _root()
    _validate_disk_mount(root)
    # Recover inactive downloads before requiring their reserved space again;
    # otherwise a legal crash at the free-space floor can prevent all restarts.
    reap_video_transfer_slots()
    _check_capacity(root)
    # Probe actual data creation
    # under a lease as existing writable lock files alone do not prove that the
    # mounted directory permits new files for the container UID.
    with acquire_video_transfer_slot(reference_analysis_id="worker-startup") as lease:
        probe = lease.directory / ".write-check"
        with probe.open("xb") as stream:
            stream.write(b"1")
        probe.unlink()
    logger.info("Video transfer storage validated: slots=%s", _SLOT_COUNT)
