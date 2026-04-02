import unittest

from src.utils.json_safety import make_json_safe

try:
    import numpy as np
except ModuleNotFoundError:  # pragma: no cover - numpy may be unavailable in some local environments
    np = None


class JsonSafetyTest(unittest.TestCase):
    @unittest.skipIf(np is None, "numpy is not installed")
    def test_make_json_safe_converts_numpy_scalars_recursively(self):
        payload = {
            "score": np.float32(0.75),
            "nested": {
                "count": np.int64(3),
                "items": [np.float32(1.25), {"flag": np.bool_(True)}],
            },
        }

        result = make_json_safe(payload)

        self.assertEqual(result["score"], 0.75)
        self.assertIsInstance(result["score"], float)
        self.assertEqual(result["nested"]["count"], 3)
        self.assertIsInstance(result["nested"]["count"], int)
        self.assertEqual(result["nested"]["items"][0], 1.25)
        self.assertIs(result["nested"]["items"][1]["flag"], True)


if __name__ == "__main__":
    unittest.main()
