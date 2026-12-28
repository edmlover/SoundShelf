"""Offline semantic intent checks. No catalog, audio or model runtime needed."""
import unittest

import numpy as np

from catalog import HOME
from model_backend import TIERS
from semantic_text import _LEX, parse


class SemanticTextTest(unittest.TestCase):
    def test_model_banks_are_not_interchanged(self):
        keys = {key for title, anchors, aliases in _LEX.values() for key in anchors}
        for model in ("clap", *TIERS):
            with self.subTest(model=model):
                path = HOME / "models" / ("labels.npz" if model == "clap" else f"clap2-labels/{model}.npz")
                with np.load(path) as labels:
                    self.assertEqual(set(labels.files), keys)
                    expected = labels["0玻璃"] + labels["1破碎"]
                    expected /= np.linalg.norm(expected)
                    actual = parse("玻璃碎裂", model)["vector"]
                    np.testing.assert_allclose(actual, expected, atol=1e-6)
                    self.assertEqual(actual.dtype, np.float32)

    def test_phrases_and_synonyms(self):
        for phrase, english, names in (
            ("木头敲击", "knock wood", ["木头", "撞击"]),
            ("金属碰撞", "metallic impact", ["金属", "撞击"]),
            ("帮我找一些玻璃瓶摔碎的声音", "glass shatter", ["玻璃", "破碎"]),
            ("脚步声踩在木地板上", "wooden footsteps", ["脚步", "木头"]),
            ("清脆的短促军鼓", "short crisp snare", ["清脆", "短促", "军鼓"]),
            ("干净的踩镲单发", "clean Hi-Hat one shot", ["干净", "踩镲", "单发"]),
        ):
            with self.subTest(phrase=phrase):
                query = parse(phrase)
                self.assertEqual(names, query["concepts"])
                self.assertEqual(names, [terms[0] for terms in query["terms"]])
                np.testing.assert_allclose(parse(english)["vector"], query["vector"], atol=1e-6)
        repeated = parse("木质木头 wooden 木板敲击撞击")
        np.testing.assert_allclose(repeated["vector"], parse("木头敲击")["vector"])
        self.assertIn("wooden", repeated["terms"][0])

    def test_exclusions_do_not_enter_positive_phrases(self):
        q = parse("木板断裂，不要金属碰撞和人声")
        self.assertEqual(q["positive"], "木板断裂")
        self.assertEqual(q["concepts"], ["木头", "破碎", "排除金属", "排除撞击", "排除人声"])
        for term in ("metal", "撞击", "vocal", "人声"):
            self.assertIn(term, q["exclude"])
        self.assertAlmostEqual(float(np.linalg.norm(q["vector"])), 1, places=5)
        self.assertLess(q["vector"] @ parse("金属")["vector"], parse("木板断裂")["vector"] @ parse("金属")["vector"])
        self.assertEqual(parse("GLASS -metal -wood")["positive"], "glass")
        self.assertEqual(parse("不要人声的鼓组")["terms"], parse("鼓组")["terms"])
        self.assertIsNone(parse("不要人声")["vector"])

    def test_fine_details_preserve_parent_anchor_without_false_exclusions(self):
        rain = parse("下雨，不要刮风和打雷")
        self.assertIn("rain", rain["terms"][0])
        self.assertIn("wind", rain["exclude"])
        self.assertNotIn("rain", rain["exclude"])
        np.testing.assert_allclose(parse("小雨")["vector"], rain["vector"])

    def test_literal_fallback_and_empty(self):
        for phrase in ("古筝", "Shiinashi", "短促", "", "    "):
            self.assertIsNone(parse(phrase)["vector"])
        self.assertEqual(parse("古筝")["terms"], [["古筝"]])
        self.assertEqual(parse("Shiinashi")["terms"], [["shiinashi"]])
        self.assertEqual(parse("    ")["terms"], [])
        with self.assertRaises(ValueError):
            parse("木头", "../untrusted")


if __name__ == "__main__":
    unittest.main()
