import unittest

from src.utils.runtime_lock import acquire_job_lock, release_job_lock


class RuntimeLockTest(unittest.TestCase):
    def test_in_memory_lock_blocks_duplicate_token_for_same_job(self):
        first = acquire_job_lock("job-123", "run-a", ttl_seconds=60)
        second = acquire_job_lock("job-123", "run-b", ttl_seconds=60)

        self.assertTrue(first.acquired)
        self.assertFalse(second.acquired)

        release_job_lock(first, "run-a")

    def test_release_allows_reacquire(self):
        first = acquire_job_lock("job-456", "run-a", ttl_seconds=60)
        self.assertTrue(first.acquired)
        release_job_lock(first, "run-a")

        second = acquire_job_lock("job-456", "run-b", ttl_seconds=60)
        self.assertTrue(second.acquired)
        release_job_lock(second, "run-b")


if __name__ == "__main__":
    unittest.main()
