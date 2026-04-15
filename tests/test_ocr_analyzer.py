import unittest

try:
    from src.engine.nlp.ocr_analyzer import (
        _classify_text_emphasis,
        _count_text_event_emphasis,
        _extract_number_tokens,
        _measure_text_bbox,
        _merge_text_hits,
        _normalize_ocr_engine,
        _normalize_paddleocr_results,
        _summarize_text_area,
    )
except ModuleNotFoundError:
    _classify_text_emphasis = None
    _count_text_event_emphasis = None
    _extract_number_tokens = None
    _measure_text_bbox = None
    _merge_text_hits = None
    _normalize_ocr_engine = None
    _normalize_paddleocr_results = None
    _summarize_text_area = None


@unittest.skipIf(_merge_text_hits is None, "ocr analyzer dependencies are not installed in the local test environment")
class OcrAnalyzerHelperTest(unittest.TestCase):
    def test_merge_text_hits_combines_repeated_text_into_duration_event(self):
        merged = _merge_text_hits(
            [
                {
                    "time_sec": 0.2,
                    "text": "지금 확인하세요",
                    "zone": "bottom",
                    "confidence": 0.81,
                    "area_ratio": 0.12,
                    "text_height_ratio": 0.08,
                    "has_number": False,
                    "number_tokens": [],
                    "large_text": True,
                    "sampling_reasons": ["hook_dense"],
                    "emphasis": "hook",
                },
                {
                    "time_sec": 0.48,
                    "text": "지금 확인하세요",
                    "zone": "bottom",
                    "confidence": 0.88,
                    "area_ratio": 0.18,
                    "text_height_ratio": 0.1,
                    "has_number": False,
                    "number_tokens": [],
                    "large_text": True,
                    "sampling_reasons": ["hook_dense", "cut_boundary"],
                    "emphasis": "hook",
                },
                {
                    "time_sec": 6.4,
                    "text": "지금 구매",
                    "zone": "bottom",
                    "confidence": 0.77,
                    "area_ratio": 0.06,
                    "text_height_ratio": 0.05,
                    "has_number": True,
                    "number_tokens": ["30%"],
                    "large_text": False,
                    "sampling_reasons": ["cta_candidate"],
                    "emphasis": "cta",
                },
            ],
            duration_sec=10.0,
        )

        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["text"], "지금 확인하세요")
        self.assertEqual(merged[0]["occurrence_count"], 2)
        self.assertGreater(merged[0]["duration_sec"], 0.0)
        self.assertEqual(merged[0]["emphasis"], "hook")
        self.assertEqual(merged[0]["area_ratio_max"], 0.18)
        self.assertEqual(merged[0]["area_ratio_avg"], 0.15)
        self.assertTrue(merged[0]["large_text"])
        self.assertTrue(merged[1]["has_number"])
        self.assertEqual(merged[1]["number_tokens"], ["30%"])
        self.assertIn("cut_boundary", merged[0]["sampling_reasons"])

    def test_text_bbox_and_number_helpers_return_visual_emphasis_metrics(self):
        bbox_metrics = _measure_text_bbox(
            [[10, 20], [210, 20], [210, 100], [10, 100]],
            frame_width=400,
            frame_height=800,
        )

        self.assertEqual(bbox_metrics["area_ratio"], 0.05)
        self.assertEqual(bbox_metrics["height_ratio"], 0.1)
        self.assertEqual(_extract_number_tokens("15초만에 30% 할인"), ["15초", "30%"])

    def test_summarize_text_area_counts_large_and_number_events(self):
        summary = _summarize_text_area(
            [
                {"area_ratio_max": 0.12, "large_text": True, "has_number": True, "number_tokens": ["15초"]},
                {"area_ratio_max": 0.03, "large_text": False, "has_number": False},
            ]
        )

        self.assertEqual(summary["max_text_area_ratio"], 0.12)
        self.assertEqual(summary["large_text_event_count"], 1)
        self.assertEqual(summary["number_emphasis_count"], 1)
        self.assertEqual(summary["number_tokens"], ["15초"])

    def test_ocr_engine_normalization_and_paddleocr_result_parsing(self):
        self.assertEqual(_normalize_ocr_engine("paddle_ocr"), "paddleocr")
        self.assertEqual(_normalize_ocr_engine("unknown"), "easyocr")

        normalized = _normalize_paddleocr_results(
            [
                [
                    [
                        [[10, 20], [210, 20], [210, 100], [10, 100]],
                        ("15초만에 30% 할인", 0.93),
                    ]
                ]
            ]
        )

        self.assertEqual(len(normalized), 1)
        self.assertEqual(normalized[0][1], "15초만에 30% 할인")
        self.assertEqual(normalized[0][2], 0.93)

    def test_classify_text_emphasis_prefers_sampling_reason(self):
        self.assertEqual(
            _classify_text_emphasis(
                timestamp_sec=12.0,
                duration_sec=15.0,
                sampling_reasons=["hook_dense"],
            ),
            "hook",
        )
        self.assertEqual(
            _classify_text_emphasis(
                timestamp_sec=11.5,
                duration_sec=15.0,
                sampling_reasons=["cta_candidate"],
            ),
            "cta",
        )

    def test_count_text_event_emphasis_summarizes_timeline(self):
        counts = _count_text_event_emphasis(
            [
                {"emphasis": "hook"},
                {"emphasis": "body"},
                {"emphasis": "body"},
                {"emphasis": "cta"},
            ]
        )

        self.assertEqual(counts, {"hook": 1, "body": 2, "cta": 1})


if __name__ == "__main__":
    unittest.main()
