"""Silent, in-memory checks on the existing short QA clip. No audio device is opened."""
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soundfile as sf
import soxr

import soundcore
import stretch

ROOT = Path(__file__).resolve().parent
CLIP = next((ROOT/"desktop/qa-data/Clips").glob("Destr Glass*.wav"),None)
RATE = 48000


def read_preview(speed, pitch, channels=2, i=0, j=None):
    with sf.SoundFile(CLIP) as f:
        end = len(f) if j is None else j
        output = np.concatenate(list(stretch.preview_blocks(f,i,end,RATE,channels,speed,pitch,lambda:False)))
        assert f.tell() == end
        assert np.isfinite(output).all()
        assert abs(len(output) - max(1, (end-i)*RATE/f.samplerate/speed)) <= 1
        assert output.shape[1] == channels
        return output


def peak_frequency(x):
    return np.argmax(np.abs(np.fft.rfft(x[:,0])))*RATE/len(x)


@unittest.skipUnless(CLIP, "需要已有的短玻璃 QA 片段")
class PreviewTests(unittest.TestCase):
    def test_bypass_does_not_load_dsp_or_change_samples(self):
        original,rate=sf.read(CLIP,dtype="float32",always_2d=True)
        with patch.object(stretch,"_native",side_effect=AssertionError):
            output=read_preview(1,0)
            expected=soxr.resample(original,rate,RATE)
            np.testing.assert_allclose(output,expected,atol=1e-6)
            for speed,pitch in [(2,12),(.5,-12)]:
                read_preview(speed,pitch)

    def test_independent_timing_and_tuning(self):
        baseline=read_preview(1,0)
        peak=peak_frequency(baseline)
        attack=np.argmax(np.abs(baseline[:,0]))/RATE
        for speed,pitch in [(.5,0),(2,0),(1,-12),(1,12),(1.35,-2)]:
            with self.subTest(speed=speed,pitch=pitch):
                x=read_preview(speed,pitch)
                self.assertAlmostEqual(peak_frequency(x)/peak,2**(pitch/12),delta=.025)
                self.assertAlmostEqual(np.argmax(np.abs(x[:,0]))/RATE,attack/speed,delta=.01)

    def test_tiny_and_mono_selection(self):
        for count in (1,5,120,1900):
            selected=read_preview(.85,3.5,1,5779,5779+count)
            self.assertGreater(np.max(np.abs(selected)),0)

    def test_cancel_and_parameter_validation(self):
        with sf.SoundFile(CLIP) as f:
            stop=threading.Event()
            blocks=stretch.preview_blocks(f,0,len(f),RATE,2,.8,3,stop.is_set)
            next(blocks)
            stop.set()
            self.assertFalse(list(blocks))
        for speed,pitch in [(0,0),(.3,1),(2.01,0),(1,float("nan")),(1,-13)]:
            with self.assertRaises(ValueError):
                soundcore.Transport().play(0,1,0,speed,pitch)

    def test_loop_clock_continues_in_source_time(self):
        t=soundcore.Transport()
        t.play_id=9
        t.speed=2
        t.clock=(0,10,.4,.8,.2,1.,1.,3,.2,.3)
        for at,cycle,position in [(10.14,0,.68),(10.25,1,.3),(10.52,2,.24)]:
            with patch("soundcore.time.perf_counter",return_value=at):
                state=t.timing()
                self.assertEqual(state['seconds'],1)
                self.assertEqual(state['speed'],2)
                self.assertEqual(state['cycle'],cycle)
                self.assertEqual(state['playId'],9)
                self.assertAlmostEqual(state['position'],position)
        t.stop()
        self.assertIsNone(t.timing())

    def test_stream_selection_and_loop(self):
        t=soundcore.Transport()
        t.track=str(CLIP)
        t.gain=.5
        t.loop=True
        end=threading.Event()
        errors=[]
        t.on_end=lambda token:end.set()
        t.on_error=lambda path,err:errors.append(err)
        i,j=5779,6539
        n=sf.info(CLIP).frames
        blocks=[]
        class Capture:
            latency=.06
            def __init__(self,**kwargs):pass
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def write(self,data):
                blocks.append(data.copy())
                if len(blocks)==3:t.loop=False
                return False
        device=dict(default_samplerate=RATE,max_output_channels=2)
        with patch.object(soundcore.sd,"query_devices",return_value=device),patch.object(soundcore.sd,"OutputStream",Capture):
            t.play(i/n,j/n,i/n,1.25,4)
            self.assertTrue(end.wait(3.0))
        self.assertEqual(errors,[])
        self.assertEqual(len(blocks),3)
        self.assertEqual(t.clock[7],2)
        expected=read_preview(1.25,4,2,int(i/n*n),int(j/n*n))
        for b in blocks:
            np.testing.assert_allclose(b,np.clip(expected*.5,-1,1),atol=1e-6)

    def test_overview_matches_sample_peaks(self):
        samples,rate=sf.read(CLIP,dtype='float32',always_2d=True)
        info,peaks=soundcore.overview(CLIP,lambda:False)
        self.assertEqual(info[1],rate)
        stride=(len(samples)+2047)//2048
        actual=np.maximum.reduceat(np.abs(samples).max(axis=1),np.arange(0,len(samples),stride))
        np.testing.assert_array_equal(peaks,actual)
        self.assertIsNone(soundcore.overview(CLIP,lambda:True))


if __name__=='__main__':
    unittest.main()
