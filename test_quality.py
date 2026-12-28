"""Read-only, in-memory checks. No playback, catalog or audio output."""
import json
import math
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import Mock, patch

import numpy as np
import soundfile as sf

import quality

CLIP = next((Path(__file__).resolve().parent/"desktop/qa-data/Clips").glob("Destr Glass*.wav"), None)


def issues(report):
    json.dumps(report, allow_nan=False)
    return {item["code"] for item in report["issues"]}


class SummaryTests(unittest.TestCase):
    def test_unavailable_never_scored(self):
        for row in (None, {}, {"state": 0, "warning": "疑似削波"}, {"state": -1}, {"state": 1}):
            report = quality.summary(row)
            self.assertIsNone(report["score"])
            self.assertEqual(report["grade"], "unknown")
            self.assertFalse(report["full"])

    def test_existing_analysis_and_labels(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT 1 state, -1.0 peak, '疑似削波 · 静音段长 · 低采样率' warning").fetchone()
        result = quality.summary(row)
        self.assertEqual(issues(result), {"clipping", "padding", "rate"})
        self.assertEqual(result["grade"], "review")
        self.assertEqual(result["score"], 75)
        self.assertEqual(quality.summary(dict(row, warning=""))["score"], 100)
        for warning in ["电平低", "低采样率", "静音段长"]:
            self.assertEqual(quality.summary(dict(row, warning=warning, rating=1))["score"], 100)

    def test_cancel_and_bad_path(self):
        with patch.object(quality.sf, "SoundFile") as opened:
            with self.assertRaises(InterruptedError):
                quality.inspect("unused.wav", lambda: True)
            opened.assert_not_called()
        with self.assertRaisesRegex(ValueError, "无法读取"):
            quality.inspect(Path(__file__).with_name("missing-quality-file.wav"))

    def test_silence_and_bad_values(self):
        stats = quality._Stats(48000, 1, "FLOAT")
        stats.add(np.zeros((10, 1), np.float32))
        result = stats.report()
        self.assertEqual(result["score"], 0)
        self.assertEqual(issues(result), {"silent"})
        with self.assertRaisesRegex(ValueError, "无效采样"):
            stats.add(np.array([[np.nan]]))

    def test_same_side_full_scale_runs_across_blocks(self):
        for rail in (32767/32768, -1.):
            stats = quality._Stats(48000, 1, "PCM_16")
            stats.add(np.array([[0.], [rail]]))
            stats.add(np.array([[rail]]))
            self.assertNotIn("clipping", issues(stats.report()))
            stats.add(np.array([[rail], [0.]]))
            self.assertIn("clipping", issues(stats.report()))
            self.assertEqual(stats.first_clip, 1)
        for points in ([1., -1., 1.], [1.04, 1.03, 1.07]):
            stats = quality._Stats(48000, 1, "FLOAT")
            stats.add(np.array(points)[:, None])
            self.assertNotIn("clipping", issues(stats.report()))
            self.assertEqual("over" in issues(stats.report()), max(points) > 1.)


@unittest.skipUnless(CLIP, "需要本地 QA 玻璃片段")
class ClipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.audio, cls.rate = sf.read(CLIP, dtype="float32", always_2d=True)

    def test_real_metrics_progress_and_chunking(self):
        progress = []
        result = quality.inspect(CLIP, progress=lambda *p: progress.append(p))
        metrics = {m["label"]:m["value"] for m in result["metrics"]}
        self.assertTrue(result["full"])
        self.assertEqual(result["grade"], "clean")
        self.assertEqual(result["seconds"], len(self.audio)/self.rate)
        self.assertEqual(progress[0], (0, len(self.audio)))
        self.assertEqual(progress[-1], (len(self.audio), len(self.audio)))
        self.assertEqual(metrics["采样峰值"], f"{20*math.log10(np.abs(self.audio).max()):.1f} dBFS")
        self.assertEqual(metrics["整体 RMS"], f"{10*math.log10(np.mean(self.audio**2)):.1f} dBFS")
        stats = quality._Stats(self.rate, self.audio.shape[1], sf.info(CLIP).subtype)
        for segment in np.array_split(self.audio, 11):
            stats.add(segment)
        self.assertEqual(stats.report(), result)
        json.dumps(result, allow_nan=False)

    def test_stereo_dc_and_phase(self):
        samples = self.audio[:, 0]
        for right, expected in ((-samples, "phase"), (samples*.02, "balance"),
                                (np.zeros_like(samples), "empty_channel"), (samples+.05, "dc")):
            stats = quality._Stats(self.rate, 2, "FLOAT")
            stats.add(np.column_stack((samples, right)))
            result = stats.report()
            self.assertIn(expected, issues(result))
            self.assertEqual(result["score"], 100 - sum(i["penalty"] for i in result["issues"]))
            if expected == "phase":
                self.assertEqual(result["grade"], "risk")

    def test_trim_and_low_level_do_not_reduce_score(self):
        stats = quality._Stats(16000, 1, "FLOAT")
        stats.add(np.zeros((9000, 1), np.float32))
        stats.add(self.audio[:5000, :1]*.005)
        stats.add(np.zeros((9000, 1), np.float32))
        result = stats.report()
        self.assertTrue({"padding", "rate", "quiet"} <= issues(result))
        self.assertEqual(result["score"], 100)

    def test_cancel_after_read_and_truncated_input(self):
        with self.assertRaises(InterruptedError):
            quality.inspect(CLIP, Mock(side_effect=[False, False, True]))
        with patch.object(quality.sf, "SoundFile") as opened:
            src = opened.return_value.__enter__.return_value
            src.samplerate, src.channels, src.subtype = self.rate, self.audio.shape[1], "FLOAT"
            src.__len__.return_value = 10
            src.read.side_effect = [self.audio[:9], self.audio[:0]]
            with self.assertRaisesRegex(ValueError, "不完整"):
                quality.inspect(CLIP)


if __name__ == "__main__":
    unittest.main()
