import unittest

try:
    from src.engine.vision.gemini_vision_analyzer import _build_clip_evidence_summary, _resolve_clip_model_family
except ModuleNotFoundError:  # pragma: no cover - local optional dependency
    _build_clip_evidence_summary = None
    _resolve_clip_model_family = None


@unittest.skipIf(_build_clip_evidence_summary is None, "cv2 is not installed")
class GeminiVisionAnalyzerTest(unittest.TestCase):
    def test_resolve_clip_model_family_supports_siglip_and_clip(self):
        self.assertEqual(_resolve_clip_model_family("google/siglip-base-patch16-224"), "siglip")
        self.assertEqual(_resolve_clip_model_family("openai/clip-vit-base-patch32"), "clip")
        self.assertEqual(_resolve_clip_model_family("laion/CLIP-ViT-B-32-laion2B-s34B-b79K"), "clip")

    def test_build_clip_evidence_summary_returns_human_readable_consensus(self):
        summary = _build_clip_evidence_summary(
            [
                {
                    "timestamp_sec": 0.4,
                    "scene_number": 1,
                    "top_label": "상품홍보",
                    "top_confidence": 0.91,
                    "sampling_reasons": ["hook_dense"],
                },
                {
                    "timestamp_sec": 2.1,
                    "scene_number": 1,
                    "top_label": "상품홍보",
                    "top_confidence": 0.88,
                    "sampling_reasons": ["transition_dense"],
                },
                {
                    "timestamp_sec": 6.2,
                    "scene_number": 2,
                    "top_label": "상품홍보",
                    "top_confidence": 0.79,
                    "sampling_reasons": ["cta_candidate"],
                },
                {
                    "timestamp_sec": 4.0,
                    "scene_number": 2,
                    "top_label": "리뷰",
                    "top_confidence": 0.61,
                    "sampling_reasons": ["body_sampling"],
                },
            ],
            dominant_label="상품홍보",
            dominant_confidence=0.8456,
        )

        self.assertEqual(summary["dominant_label"], "상품홍보")
        self.assertEqual(summary["dominant_frame_count"], 3)
        self.assertEqual(summary["hook_frame_count"], 2)
        self.assertEqual(summary["cta_frame_count"], 1)
        self.assertEqual(summary["secondary_labels"], ["리뷰"])
        self.assertIn("대표 프레임 4장 중 3장이 '상품홍보'로 수렴했습니다.", summary["summary_line"])
        self.assertIn("씬 단위로는 2개 구간의 시각 라벨이 정리됩니다.", summary["summary_line"])
        self.assertEqual(summary["scene_label_summaries"][0]["scene_number"], 1)
        self.assertEqual(summary["scene_label_summaries"][0]["dominant_label"], "상품홍보")
        self.assertEqual(summary["visual_motif_clusters"][0]["label"], "상품홍보")
        self.assertEqual(summary["model_family"], "clip")
        self.assertIn("초반/전환 구간 프레임 2장", summary["summary_line"])
        self.assertEqual(summary["representative_frames"][0]["timestamp_sec"], 0.4)


if __name__ == "__main__":
    unittest.main()
