import unittest

from src.platform.benchmark.transcript_resume_planner import (
    TranscriptRetryRange,
    build_retry_subranges,
    order_retry_ranges,
)


class TranscriptResumePlannerTest(unittest.TestCase):
    def test_splits_failed_range_into_stable_ordered_subranges(self):
        ranges = build_retry_subranges(
            parent_chunk_index=2,
            start_time_sec=20.0,
            end_time_sec=40.0,
            retry_depth=1,
            target_subrange_seconds=8.0,
        )

        self.assertEqual(
            [
                (
                    item.parent_chunk_index,
                    item.subchunk_index,
                    item.start_time_sec,
                    item.end_time_sec,
                    item.retry_depth,
                )
                for item in ranges
            ],
            [
                (2, 1, 20.0, 28.0, 1),
                (2, 2, 28.0, 36.0, 1),
                (2, 3, 36.0, 40.0, 1),
            ],
        )

    def test_keeps_small_failed_range_as_single_compact_candidate(self):
        ranges = build_retry_subranges(
            parent_chunk_index=4,
            start_time_sec=12.0,
            end_time_sec=15.0,
            retry_depth=2,
            target_subrange_seconds=8.0,
        )

        self.assertEqual(len(ranges), 1)
        self.assertEqual(ranges[0].subchunk_index, 1)
        self.assertEqual(ranges[0].start_time_sec, 12.0)
        self.assertEqual(ranges[0].end_time_sec, 15.0)

    def test_order_retry_ranges_uses_time_then_parent_then_subchunk(self):
        ranges = [
            TranscriptRetryRange(2, 2, 28.0, 36.0, 1, 20.0, 40.0),
            TranscriptRetryRange(1, 1, 0.0, 8.0, 1, 0.0, 20.0),
            TranscriptRetryRange(2, 1, 20.0, 28.0, 1, 20.0, 40.0),
        ]

        ordered = order_retry_ranges(ranges)

        self.assertEqual(
            [(item.parent_chunk_index, item.subchunk_index) for item in ordered],
            [(1, 1), (2, 1), (2, 2)],
        )


if __name__ == "__main__":
    unittest.main()
