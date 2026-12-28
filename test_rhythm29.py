"""In-memory non-musical pulse and noise fixtures for rhythm29."""
import json
import unittest

import numpy as np

from rhythm29 import analyze_rhythm


SR = 22050


def pulses(bpm, n=8, weak=1., rate=SR):
    x = np.zeros(round(n * rate * 60 / bpm), 'f')
    loc = np.rint(np.arange(n) * rate * 60 / bpm).astype(int)
    x[loc] = 1.
    x[loc[1::2]] = weak
    return x


class RhythmChecks(unittest.TestCase):
    def check_result(self, x, rate=SR):
        result = analyze_rhythm(x, rate)
        json.dumps(result, allow_nan=False)
        for name in ('bpm', 'form'):
            self.assertTrue(0 <= result[name + '_confidence'] <= 1)
            self.assertEqual(result[name] is None, result[name + '_confidence'] == 0.)
        return result

    def test_regular_pulses(self):
        for bpm, n in [(60, 4), (74, 8), (120, 4), (127.5, 8), (144, 32), (175, 8)]:
            with self.subTest(bpm=bpm):
                result = self.check_result(pulses(bpm, n))
                self.assertAlmostEqual(result['bpm'], bpm, delta=.1)
                self.assertEqual(result['form'], 'loop')
                self.assertGreater(result['bpm_confidence'], .55)

    def test_alternating_levels_and_subdivision(self):
        result = self.check_result(pulses(180, 16, weak=.23))
        self.assertAlmostEqual(result['bpm'], 90, delta=.2)
        self.assertIn(180., result['bpm_alternatives'])
        self.assertEqual(result['form'], 'loop')
        result = self.check_result(pulses(240, 16))
        self.assertAlmostEqual(result['bpm'], 120, delta=.2)

    def test_short_noise_attacks_over_background(self):
        rng = np.random.default_rng(19)
        x = pulses(128, rate=44100)
        for start in np.flatnonzero(x):
            x[start:start + 2000] = rng.normal(size=2000) * np.exp(-np.arange(2000) / 500)
        x += .01 * rng.normal(size=len(x))
        result = self.check_result(x, 44100)
        self.assertAlmostEqual(result['bpm'], 128, delta=.2)
        self.assertEqual(result['form'], 'loop')

    def test_tempo_alone_does_not_imply_loop(self):
        x = pulses(120)
        for example in [x[:-4000], np.pad(x, (0, len(x)))]:
            result = self.check_result(example)
            self.assertAlmostEqual(result['bpm'], 120, delta=.3)
            self.assertIsNone(result['form'])

    def test_isolated_burst_and_long_decay(self):
        x = np.random.default_rng(2).normal(size=2 * SR) * np.exp(-np.arange(2 * SR) / 3000)
        for example in (x[:2000], x, x * .0001):
            result = self.check_result(example)
            self.assertIsNone(result['bpm'])
            self.assertEqual(result['form'], 'oneshot')

    def test_ambiguous_or_no_signal(self):
        irregular = np.zeros(4 * SR)
        irregular[[0, 5100, 20812, 40579, 58720, 70777]] = 1.
        for x in ([], np.zeros(SR), np.ones(SR), pulses(120, 2), irregular,
                  np.random.default_rng(4).normal(size=5 * SR)):
            result = self.check_result(x)
            self.assertIsNone(result['bpm'])
            self.assertIsNone(result['form'])

    def test_invalid_inputs(self):
        for x, rate in [([np.nan], SR), (np.zeros((2, 2)), SR), ([], 0)]:
            with self.assertRaises(ValueError):
                analyze_rhythm(x, rate)


if __name__ == '__main__':
    unittest.main()
