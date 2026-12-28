"""Small isolated spectral checks with an existing unmodified QA clip."""
import base64
import json
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

import numpy as np
import soundfile as sf

import spectral


CLIP = next((Path(__file__).resolve().parent / "desktop/qa-data/Clips").glob("Destr Glass*.wav"), None)


class FeatureChecks(unittest.TestCase):
    def test_column_layout_and_relative_db(self):
        bands = np.array([[2, 0, 0], [0, .25, 0], [0, 0, 9], [0, 0, 0]], 'f')
        power = np.array([[1, 0], [0, 1], [1e-4, 1e-8], [0, 0]], 'f')
        colors, raw = spectral._encode(bands, power)
        self.assertEqual(colors, [[255, 0, 0], [0, 255, 0], [0, 0, 255], [0, 0, 0]])
        self.assertEqual(list(base64.b64decode(raw)), [255, 0, 0, 255, 113, 0, 0, 0])
        self.assertEqual(spectral._encode(2 * bands, 2 * power), (colors, raw))

    def test_axis_stays_below_nyquist(self):
        for size, rate in [(16, 1000), (256, 8000), (1024, 44100), (2048, 96000)]:
            with self.subTest(rate=rate):
                indices, count, hz = spectral._frequency_axis(size, rate)
                self.assertTrue(np.all(np.diff(hz) > 0))
                self.assertTrue(np.all(np.diff(indices) >= 0))
                self.assertLess(indices[-1], count)
                self.assertEqual(len(hz), spectral.ROWS)
                self.assertLessEqual(hz[-1], min(rate/2, 20000))

    def test_no_markers_from_constant_features(self):
        attacks = spectral._Attacks(48000, 1024, 96, .5)
        for _ in range(5):
            attacks.push(np.ones((50, 8), 'f'), np.ones(50, 'f'))
        self.assertEqual(attacks.finish(), [])

    def test_early_cancel_prevents_file_open(self):
        self.assertIsNone(spectral.inspect("unopened.wav", lambda: True))

    def test_attack_context_is_independent_of_block_boundaries(self):
        features = np.zeros((140, 2), 'f')
        features[45, 0] = 1
        features[47:50, 1] = .9
        features[95, 0] = .75
        features[96:99, 1] = .7
        for split in [1, 46, 47, 80, 96, 100]:
            attacks = spectral._Attacks(48000, 1024, 96, .28)
            attacks.peak = .9
            attacks._process(features[:split])
            attacks._process(features[split:])
            markers = attacks.finish()
            self.assertEqual([x["time"] for x in markers], [.092, .19])
            self.assertTrue(0 < markers[1]["strength"] < markers[0]["strength"] <= 1)


@unittest.skipUnless(CLIP, "需要本地 QA 玻璃片段")
class ClipChecks(unittest.TestCase):
    def test_real_file_and_time_alignment(self):
        data = spectral.inspect(CLIP)
        json.dumps(data, allow_nan=False)
        self.assertEqual(data["seconds"], sf.info(CLIP).duration)
        self.assertEqual(len(data["rgb"]), data["width"])
        self.assertEqual(len(data["frequencies"]), data["height"])
        raw = base64.b64decode(data["spectrogram"], validate=True)
        self.assertEqual(len(raw), data["width"] * data["height"])
        self.assertEqual(max(raw), 255)
        cuts = np.array([x["time"] for x in data["transients"] if x["strength"] >= .4])
        self.assertTrue(np.all(np.diff(cuts) >= .035))
        for strike in [.030, .218, .460]:
            self.assertTrue(np.any((cuts <= strike) & (cuts >= strike - .008)))
        with patch.object(spectral, "MAX_COLUMNS", 23):
            smaller = spectral.inspect(CLIP)
        self.assertEqual(smaller["width"], 23)
        self.assertEqual(smaller["transients"], data["transients"])

    def test_interrupted_read(self):
        cancelled = MagicMock(side_effect=[False, False, True])
        self.assertIsNone(spectral.inspect(CLIP, cancelled))
        self.assertEqual(cancelled.call_count, 3)

    def test_partial_window_and_truncated_input(self):
        with sf.SoundFile(CLIP) as f:
            f.seek(int(.04 * f.samplerate))
            segment = f.read(4, always_2d=True, dtype="float32")
            rate = f.samplerate
        with patch.object(spectral.sf, "SoundFile") as opened:
            src = opened.return_value.__enter__.return_value
            src.samplerate, src.channels = rate, segment.shape[1]
            src.read.return_value = segment
            src.__len__.return_value = len(segment)
            data = spectral.inspect(CLIP)
            self.assertEqual(data["width"], 1)
            self.assertEqual(data["transients"], [])
            src.__len__.return_value += 1
            with self.assertRaisesRegex(ValueError, "不完整"):
                spectral.inspect(CLIP)


if __name__ == "__main__":
    unittest.main()
