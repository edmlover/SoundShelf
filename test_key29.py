"""Small in-memory pitch and isolated chord checks. No library writes."""
import json
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

from key29 import analyze_key


RATE = 22050
CLIP = next((Path(__file__).resolve().parent / "desktop/qa-data/Clips").glob("Destr Glass*.wav"), None)


def tones(*pitches, duration=.45):
    t = np.arange(round(RATE*duration))/RATE
    freqs = 440*2.**((np.array(pitches)-69)/12)
    return np.mean(np.sin(2*np.pi*freqs[:, None]*t), axis=0).astype('f')


class PitchAnalysis(unittest.TestCase):
    def check(self, samples, expected, rate=RATE):
        before = samples.copy()
        result = analyze_key(samples, rate)
        np.testing.assert_array_equal(samples, before)
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["key"], expected, result)
        self.assertTrue(result["key_note"])
        if expected is None:
            self.assertEqual(result["key_confidence"], 0.)
        else:
            self.assertTrue(0 < result["key_confidence"] <= 1.)
        return result

    def test_single_pitch_class_no_mode(self):
        for pitch, expected in [(21, "A"), (42, "F#"), (69, "A"), (82, "A#")]:
            with self.subTest(pitch=pitch):
                self.check(tones(pitch)*.005, expected)
        self.check(tones(69, duration=.115), "A")
        self.check(tones(60, 72, 84), "C")

    def test_harmonics_and_fading_tail(self):
        t = np.arange(RATE)/RATE
        wave = sum(np.sin(2*np.pi*110*i*t)/i for i in range(1, 9))
        self.check(np.pad(wave*np.exp(-6*t), (1200, 4100)), "A")

    def test_chords_and_inversion(self):
        self.check(tones(60, 64, 67), "C major")
        self.check(tones(64, 67, 72), "C major")
        self.check(tones(42, 45, 49), "F# minor")
        result = self.check(tones(57, 60, 64), "A minor")
        self.assertLess(result["key_confidence"], .8)

    def test_tuning_and_broadband_noise(self):
        x = tones(61.23, 65.23, 68.23)
        self.check(x + np.random.default_rng(12).normal(0, .08, len(x)), "C# major")
        self.check(tones(69.49), None)

    def test_insufficient_evidence(self):
        self.check(tones(61, 68), None)
        self.check(tones(48, 53, 55), None)
        self.check(tones(69, duration=.04), None)
        self.check(tones(60, 64, 67, 69), None)

    def test_nontonal_and_invalid_inputs(self):
        self.check(np.array([]), None)
        self.check(np.full(RATE, np.nan), None)
        self.check(np.zeros(RATE), None)
        self.check(np.ones(RATE)*.125, None)
        self.check(np.random.default_rng(2).normal(size=RATE), None)
        self.check(np.pad([1.], (6000, 6000)), None)

    @unittest.skipUnless(CLIP, "需要本地 QA 玻璃片段")
    def test_no_key_for_glass_clip(self):
        data, sr = sf.read(CLIP, always_2d=True)
        self.check(data.mean(axis=1), None, sr)


if __name__ == "__main__":
    unittest.main()
