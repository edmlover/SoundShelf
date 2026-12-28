"""No playback, model or database. Reuse the existing short glass QA clip."""

from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import numpy as np

import acoustic_rank
from analyze import read_audio


ROOT = Path(__file__).resolve().parent
CLIP = next((ROOT / "desktop/qa-data/Clips").glob("Destr Glass*.wav"), None)
MISSING = ROOT / "missing-reference-for-qa.wav"


def running():
    return False


class RankTests(unittest.TestCase):
    def test_disabled_does_not_read(self):
        rows = [dict(path=MISSING, score=.9)]
        with patch.object(acoustic_rank, "read_audio") as read:
            result = acoustic_rank.rerank(MISSING, rows, 0, 0, running, Mock())
            self.assertEqual(result, (rows, 0))
            read.assert_not_called()

    def test_cancel_is_not_a_decode_failure(self):
        rows = [dict(path=MISSING, score=.9)]
        with patch.object(acoustic_rank, "read_audio", side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                acoustic_rank.rerank(MISSING, rows, 100, 0, running, Mock())

    def test_missing_reference(self):
        rows = [dict(path=MISSING, score=.9)]
        self.assertEqual(acoustic_rank.rerank(MISSING, rows, 50, 50, running, Mock()), (rows, 0))


@unittest.skipUnless(CLIP, "需要本地 QA 片段")
class ClipTests(unittest.TestCase):
    def test_weighted_blend_and_progress(self):
        rows = [dict(path=MISSING, score=.99), dict(path=CLIP, score=.2)]
        steps = []
        with patch.object(acoustic_rank, "read_audio", wraps=read_audio) as read:
            ranked, count = acoustic_rank.rerank(CLIP, rows, 100, 50, running,
                                                  lambda i, n: steps.append((i, n)))
            self.assertTrue(all(c.kwargs["reference"] and c.kwargs["native"] for c in read.call_args_list))
        self.assertEqual(steps, [(0, 2), (1, 2), (2, 2)])
        self.assertEqual(count, 1)
        self.assertEqual(ranked[0]["path"], CLIP)
        self.assertAlmostEqual(ranked[0]["transientScore"], 1.)
        self.assertAlmostEqual(ranked[0]["spectrumScore"], 1.)
        self.assertAlmostEqual(ranked[0]["score"], (20 + 100 + 50) / 250)
        self.assertLessEqual(ranked[1]["score"], ranked[0]["score"])
        self.assertEqual(rows[1]["score"], .2)

    def test_each_descriptor_distinguishes_excerpt_from_tail(self):
        _, audio = read_audio(CLIP, native=True, reference=True)
        for t, s, key in ((100, 0, "transientScore"), (0, 100, "spectrumScore")):
            with self.subTest(key=key):
                rows = [dict(path="tail", score=.4), dict(path="full", score=.4)]
                excerpts = [(None, audio), (None, audio[:, -3000:]), (None, audio)]
                with patch.object(acoustic_rank, "read_audio", side_effect=excerpts):
                    ranked, count = acoustic_rank.rerank(CLIP, rows, t, s, running, Mock())
                self.assertEqual(count, 2)
                self.assertEqual(ranked[0]["path"], "full")
                self.assertAlmostEqual(ranked[0][key], 1.)
                self.assertTrue(0 <= ranked[1][key] < 1)
                self.assertTrue(np.isfinite(ranked[1]["score"]))
                self.assertNotIn("spectrumScore" if t else "transientScore", ranked[1])

    def test_cancel_after_first_item(self):
        rows = [dict(path=CLIP, score=.2), dict(path=CLIP, score=.1)]
        steps = []
        with self.assertRaises(InterruptedError):
            acoustic_rank.rerank(CLIP, rows, 20, 50, lambda: 1 in steps, lambda i, n: steps.append(i))
        self.assertEqual(steps, [0, 1])


if __name__ == "__main__":
    unittest.main()
