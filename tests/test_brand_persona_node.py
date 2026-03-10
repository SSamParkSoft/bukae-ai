import unittest

from src.agent.nodes.brand_persona_node import infer_brand_persona_node


class BrandPersonaNodeTest(unittest.TestCase):
    def test_infer_brand_persona_from_product_facts(self):
        result = infer_brand_persona_node(
            {
                "video_type": "상품홍보",
                "product_facts": {
                    "product_name": "CleanBot R7 Pro",
                    "category_hint": "가전/청소",
                    "primary_benefits": ["자동 먼지 비움"],
                    "proof_points": ["6000Pa 흡입력"],
                    "spec_points": ["6000Pa 흡입력"],
                },
                "long_term_memory": {},
                "product_info": {},
            }
        )

        persona = result["brand_persona"]
        self.assertEqual(persona["brand_name"], "CleanBot R7 Pro")
        self.assertIn("실용적", persona["tone_profile"])
        self.assertIn("6000Pa 흡입력", persona["preferred_keywords"])


if __name__ == "__main__":
    unittest.main()
