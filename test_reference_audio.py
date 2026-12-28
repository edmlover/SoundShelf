"""Small offline reference checks using an existing, read-only QA clip."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
import soundfile as sf

from analyze import read_audio
from model_backend import Models, TIERS
from reference_audio import encode
from tasks import vectors

ROOT = Path(__file__).resolve().parent
CLIP = next((ROOT / "desktop/qa-data/Clips").glob("Destr Glass*.wav"), None)


@unittest.skipUnless(CLIP, "需要本地 QA 片段")
class ReferenceTests(unittest.TestCase):
    def check_model(self, model, **params):
        models = Models()
        settings = dict(model=model, threads=2, device="cpu", **params)
        try:
            query = encode(CLIP, model, models, settings)
            encoder, _ = models.open(settings)
            native = model != "clap"
            meta, audio = read_audio(CLIP, native=native)
            expected, _ = vectors(CLIP, audio, meta[0], encoder, "first", native, lambda: False)
            self.assertEqual(query.dtype, np.float32)
            self.assertAlmostEqual(np.linalg.norm(query), 1, places=5)
            np.testing.assert_allclose(query, expected, rtol=1e-5, atol=1e-6)
        finally:
            models.close()

    def test_legacy_matches_catalog_encoding(self):
        self.check_model("clap")

    @unittest.skipUnless(os.getenv("SOUNDSHELF_TEST_CLAP2"), "可选的本地 CLAP2 实测")
    def test_clap2_matches_catalog_encoding(self):
        self.check_model("xxs", python=str(ROOT / ".gpu-bench/Scripts/python.exe"),
                         modelPath=str(ROOT / "models/clap2-benchmark/xxs"))

    def test_tier_routing_and_padding(self):
        for model in ("clap", *TIERS):
            with self.subTest(model=model):
                models = Mock()
                encoder = Mock()
                encoder.bank = np.zeros((1, 2))
                encoder.encode.return_value = np.array([3., 4.], dtype="f")
                models.open.return_value = encoder, "cpu"
                query = encode(CLIP, model, models, dict(modelPath="weights", python="python"))
                np.testing.assert_allclose(query, [.6, .8])
                self.assertEqual(models.open.call_args.args[0]["model"], model)
                data = encoder.encode.call_args.args[0]
                _, expected = read_audio(CLIP, native=model != "clap")
                np.testing.assert_array_equal(data, expected)

    def test_bounded_decode(self):
        samples, rate = sf.read(CLIP, dtype="float32", always_2d=True)
        with patch.object(sf.SoundFile, "blocks") as blocks:
            def limited_blocks(data, limit):
                for _ in range(limit):
                    yield data
                self.fail("参考解码超出需要的窗口")

            blocks.side_effect = lambda **kw: limited_blocks(samples, 1 + 10 * rate // len(samples))
            _, data = read_audio(CLIP, reference=True, native=True)
            self.assertEqual(data.shape, (1, 480000))
            blocks.side_effect = lambda **kw: limited_blocks(np.zeros_like(samples), 1 + 30 * rate // len(samples))
            models = Mock()
            with self.assertRaisesRegex(ValueError, "静音"):
                encode(CLIP, "clap", models, {})
            models.open.assert_not_called()

    def test_errors_before_model_load(self):
        models = Mock()
        with self.assertRaises(InterruptedError):
            encode(CLIP, "clap", models, {}, lambda: True)
        with self.assertRaisesRegex(ValueError, "不一致"):
            encode(CLIP, "clap", models, dict(model="small"))
        with self.assertRaisesRegex(ValueError, "模型管理"):
            encode(CLIP, "large", models, {})
        with tempfile.TemporaryDirectory() as temp:
            bad = Path(temp) / "损坏.wav"
            with self.assertRaisesRegex(ValueError, "不存在"):
                encode(bad, "clap", models, {})
            bad.write_bytes(b"invalid")
            with self.assertRaisesRegex(ValueError, "无法读取"):
                encode(bad, "clap", models, {})
            with self.assertRaisesRegex(ValueError, "支持的音频"):
                encode(Path(__file__), "clap", models, {})
        models.open.assert_not_called()

    def test_invalid_features(self):
        models = Mock()
        encoder = Mock()
        encoder.bank = np.zeros((1, 2))
        models.open.return_value = encoder, "cpu"
        for vector in (np.zeros(2), np.ones(3)):
            encoder.encode.return_value = vector
            with self.assertRaises(ValueError):
                encode(CLIP, "clap", models, {})


if __name__ == "__main__":
    unittest.main()
