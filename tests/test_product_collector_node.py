import unittest
from unittest.mock import Mock, patch

from src.agent.nodes.product_collector_node import collect_product_facts_node


class ProductCollectorNodeTest(unittest.TestCase):
    def test_collect_product_facts_for_product_promo(self):
        result = collect_product_facts_node(
            {
                "job_id": "job-123",
                "video_type": "상품홍보",
                "filled_slots": {
                    "product_name": "무선 로봇청소기",
                    "core_message": "자동 청소와 긴 배터리",
                    "product_problem": "청소 시간을 아껴줘요",
                    "product_proof": "후기가 좋고 72시간 사용 가능",
                    "cta_intent": "구매",
                    "target_audience": "맞벌이 가정",
                },
                "product_info": {},
            }
        )

        facts = result["product_facts"]
        self.assertEqual(facts["product_name"], "무선 로봇청소기")
        self.assertEqual(facts["category_hint"], "가전/청소")
        self.assertIn("자동 청소와 긴 배터리", facts["primary_benefits"])
        self.assertIn("후기가 좋고 72시간 사용 가능", facts["proof_points"])
        self.assertEqual(facts["cta_goal"], "구매")
        self.assertGreaterEqual(facts["completeness_score"], 0.8)
        self.assertEqual(result["trace_log"][0]["event_type"], "PRODUCT_FACTS_COLLECTED")

    def test_collect_product_facts_skips_non_product_video(self):
        result = collect_product_facts_node(
            {
                "job_id": "job-123",
                "video_type": "일상브이로그",
                "filled_slots": {"product_name": "청소기"},
                "product_info": {},
            }
        )

        self.assertEqual(result["product_facts"], {})

    def test_collect_product_facts_from_product_info_text(self):
        result = collect_product_facts_node(
            {
                "job_id": "job-456",
                "video_type": "상품홍보",
                "filled_slots": {},
                "product_info": {
                    "client_request": "CleanBot R7 Pro는 6000Pa 흡입력과 자동 먼지 비움 기능이 있는 무선 로봇청소기예요. 현재 20% 할인 중이고 후기 평점도 좋아요.",
                    "reference_url": "https://example.com/product",
                },
            }
        )

        facts = result["product_facts"]
        self.assertEqual(facts["product_name"], "CleanBot R7 Pro")
        self.assertEqual(facts["reference_url"], "https://example.com/product")
        self.assertEqual(facts["category_hint"], "가전/청소")
        self.assertTrue(any("6000Pa" in point for point in facts["proof_points"]))
        self.assertTrue(any("20%" in point for point in facts["proof_points"]))
        self.assertTrue(any("자동 먼지 비움" in point for point in facts["primary_benefits"]))
        self.assertGreaterEqual(facts["completeness_score"], 0.4)

    def test_collect_product_facts_reads_reference_page_metadata(self):
        mock_response = Mock()
        mock_response.text = """
        <html>
          <head>
            <title>CleanBot R7 Pro | Smart Home</title>
            <meta property="og:description" content="6000Pa 흡입력, 자동 먼지 비움, 20% 할인 중인 로봇청소기. 리뷰 1,284개, 평점 4.8/5" />
          </head>
          <body>
            <h1>CleanBot R7 Pro</h1>
            <p>자동 먼지 비움</p>
            <p>6000Pa 흡입력</p>
            <p>20% 할인</p>
            <p>리뷰 1,284개</p>
          </body>
        </html>
        """
        mock_response.raise_for_status.return_value = None

        with patch("src.agent.nodes.product_collector_node.requests.get", return_value=mock_response):
            result = collect_product_facts_node(
                {
                    "job_id": "job-789",
                    "video_type": "상품홍보",
                    "filled_slots": {},
                    "product_info": {
                        "reference_url": "https://example.com/product",
                    },
                }
            )

        facts = result["product_facts"]
        self.assertEqual(facts["product_name"], "CleanBot R7 Pro")
        self.assertEqual(facts["reference_page_title"], "CleanBot R7 Pro | Smart Home")
        self.assertTrue(any("자동 먼지 비움" in point for point in facts["primary_benefits"]))
        self.assertTrue(any("6000Pa" in point for point in facts["proof_points"]))
        self.assertTrue(any("20%" in point for point in facts["proof_points"]))
        self.assertTrue(any("6000Pa" in point for point in facts["spec_points"]))
        self.assertTrue(any("20%" in point for point in facts["price_points"]))
        self.assertTrue(any("리뷰 1,284개" in point for point in facts["review_signals"]))

    def test_collect_product_facts_reads_json_ld_and_domain_specific_labels(self):
        mock_response = Mock()
        mock_response.text = """
        <html>
          <head>
            <title>CleanBot R9 Max : 스마트스토어</title>
            <meta property="product:price:amount" content="389000" />
            <script type="application/ld+json">
              {
                "@context": "https://schema.org",
                "@type": "Product",
                "name": "CleanBot R9 Max",
                "description": "7200Pa 흡입력과 자동 먼지 비움이 가능한 로봇청소기",
                "brand": {"@type": "Brand", "name": "CleanBot"},
                "offers": {
                  "@type": "Offer",
                  "price": "389000",
                  "availability": "https://schema.org/InStock"
                },
                "aggregateRating": {
                  "@type": "AggregateRating",
                  "ratingValue": "4.9",
                  "reviewCount": "1284"
                }
              }
            </script>
          </head>
          <body>
            <div>판매가 389,000원</div>
            <div>상품평 1,284개</div>
          </body>
        </html>
        """
        mock_response.raise_for_status.return_value = None

        with patch("src.agent.nodes.product_collector_node.requests.get", return_value=mock_response):
            result = collect_product_facts_node(
                {
                    "job_id": "job-jsonld",
                    "video_type": "상품홍보",
                    "filled_slots": {},
                    "product_info": {
                        "reference_url": "https://smartstore.naver.com/example/products/1",
                    },
                }
            )

        facts = result["product_facts"]
        self.assertEqual(facts["product_name"], "CleanBot R9 Max")
        self.assertEqual(facts["reference_domain"], "smartstore.naver.com")
        self.assertTrue(any("389,000원" in point for point in facts["price_points"]))
        self.assertTrue(any("평점 4.9" in point for point in facts["review_signals"]))
        self.assertTrue(any("브랜드 CleanBot" in point for point in facts["proof_points"]))
        self.assertTrue(any("7200Pa" in point for point in facts["spec_points"]))


if __name__ == "__main__":
    unittest.main()
