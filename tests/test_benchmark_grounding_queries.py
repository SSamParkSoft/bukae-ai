import unittest

from src.platform.benchmark.benchmark_grounding_queries import build_benchmark_grounding_query_hints


class BenchmarkGroundingQueryHintsTest(unittest.TestCase):
    def test_builds_five_stable_query_hints(self):
        hints = build_benchmark_grounding_query_hints(
            source_url="https://www.youtube.com/shorts/abcd1234",
            platform_type="YOUTUBE",
            benchmark_profile={
                "hook_summary": "24살에 CLE 오너가 되었다는 선언형 훅",
                "target_audience_guess": "20대 초중반 직장인",
            },
            benchmark_breakdown={
                "overview": {
                    "estimated_audience": "20대 초중반 직장인",
                    "hook_strategy": "젊은 성공 서사를 첫 장면에 배치",
                    "story_structure": "hook > proof > cta",
                    "viral_elements": ["영앤리치", "자수성가"],
                    "detected_elements": ["벤츠 CLE", "핑크 리본", "전시장"],
                },
                "scenes": [
                    {"scene_role": "hook"},
                    {"scene_role": "proof_or_demo"},
                    {"scene_role": "cta"},
                ],
            },
            content_classification={"content_category": "상품홍보"},
        )

        self.assertEqual(len(hints), 5)
        self.assertTrue(all("2026" in item for item in hints))
        self.assertTrue(any("youtube shorts" in item.lower() for item in hints))


if __name__ == "__main__":
    unittest.main()
