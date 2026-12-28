"""Read-only, bounded STFT overview and sample-relative transient markers."""
import base64
import heapq

import numpy as np
import soundfile as sf


MAX_COLUMNS = 1536
ROWS = 96
MAX_MARKERS = 1024


def _frequency_axis(size, rate):
    """Mel-spaced rows. Neighboring rows may share a bin at low FFT resolution."""
    top = min(20000., rate / 2)
    edges = np.geomspace(700., 700. + top, ROWS + 1) - 700.
    count = int(top * size / rate) + 1
    indices = np.minimum(np.rint(edges[:-1] * size / rate).astype(int), count - 1)
    return indices, count, ((edges[1:] + edges[:-1]) * .5).round(2).tolist()


class _Attacks:
    """Adaptive spectral flux, aligned to the local rise in the amplitude envelope.

    Keep just enough context across decoding blocks to judge the center frames.
    Non-maximum suppression and a fixed heap bound the number of returned cuts.
    """
    def __init__(self, rate, size, hop, duration):
        self.dt = hop / rate
        self.duration = duration
        self.radius = max(4, round(.055 / self.dt))
        self.span = max(1, round(.014 / self.dt))
        self.align = max(2, round(size / hop / 2))
        self.data = np.zeros((self.radius, 2), 'f')
        self.offset = 0
        self.previous = None
        self.peak = 0.
        self.pending = None
        self.points = []

    def push(self, power, levels):
        magnitude = np.sqrt(power)
        change = np.diff(magnitude, axis=0, prepend=magnitude[:1] if self.previous is None else self.previous)
        self.previous = magnitude[-1:].copy()
        np.maximum(change, 0., out=change)
        flux = np.sqrt(np.sum(change ** 2, axis=1))
        self.peak = max(self.peak, float(levels.max()))
        self._process(np.column_stack((flux, levels)))

    def _process(self, block):
        data = np.concatenate((self.data, block))
        r = self.radius
        n = len(data) - 2*r
        if n <= 0:
            self.data = data
            return
        flux, env = data.T
        peaks = np.lib.stride_tricks.sliding_window_view(flux, 2*self.span+1)[r-self.span:r-self.span+n]
        centers = flux[r:r+n]
        maxima = (centers > 0) & (centers == peaks.max(axis=1)) & (centers > flux[r-1:r-1+n])
        for i in np.flatnonzero(maxima) + r:
            # A window can straddle several closely spaced strikes. Keep the
            # first large rise, so a stronger follow-up does not cut off the head.
            start, end = i-self.align, i+self.align+1
            jumps = env[start:end] - env[start-1:end-1]
            jump = jumps.max()
            if jump <= 0:
                continue
            j = start + int(np.argmax(jumps >= .5*jump))
            time = (self.offset + j - r) * self.dt - .002
            if not .006 < time < self.duration-.006:
                continue
            level = float(env[j:end].max())
            past = float(np.median(env[i-r:start]))
            floor = float(np.median(flux[i-r:i+r+1]))
            contrast = 1. - 1.35 * floor / float(flux[i])
            rise = 1. - past / max(1e-12, level)
            if contrast < .10 or rise < .12:
                continue
            # Absolute strength is normalized once at EOF. This keeps quiet
            # background fluctuations from scoring 1 in an uneventful file.
            merit = level * (contrast * rise) ** 1.25
            if self.pending and time - self.pending[1] >= .035:
                self._commit()
            if not self.pending or merit > self.pending[0]:
                self.pending = (merit, float(time))
        self.offset += n
        self.data = data[n:].copy()

    def _commit(self):
        if len(self.points) < MAX_MARKERS:
            heapq.heappush(self.points, self.pending)
        else:
            heapq.heappushpop(self.points, self.pending)
        self.pending = None

    def finish(self):
        self._process(np.zeros((self.radius, 2), 'f'))
        if self.pending:
            self._commit()
        if self.peak < 1e-7:
            return []
        return [dict(time=round(t, 7), strength=round((m/self.peak) ** .5, 4))
                for m, t in sorted(self.points, key=lambda x: x[1]) if m > self.peak * .0025]


def _encode(rgb, spec):
    # Color encodes relative energy only. The waveform envelope carries volume.
    scale = np.maximum(rgb.max(axis=1, keepdims=True), 1e-18)
    colors = np.rint(255 * (rgb / scale) ** .38).astype('u1')
    # Magnitudes are represented as power, hence 10 log10. Silence maps to 0.
    peak = max(float(spec.max()), 1e-18)
    db = 10 * np.log10(np.maximum(spec / peak, 1e-9))
    pixels = np.rint(np.clip((db + 72) * (255/72), 0, 255)).astype('u1')
    return colors.tolist(), base64.b64encode(pixels.tobytes()).decode('ascii')


def inspect(path, cancelled=lambda: False):
    """Return columns in time order, with low-to-high frequencies within each column.

    Cancellation returns None like soundcore.overview. No source or library writes.
    """
    if cancelled():
        return None
    with sf.SoundFile(path) as f:
        total, rate, channels = len(f), f.samplerate, f.channels
        if not total:
            raise ValueError("文件没有音频帧")
        if not 1000 <= rate <= 768000 or not 1 <= channels <= 128:
            raise ValueError("不支持的采样率或声道数")
        seconds = total / rate
        size = int(2 ** round(np.log2(rate * .022)))
        hop = max(1, min(size // 4, round(rate * (.002 if seconds < 4 else .005))))
        frames = (total + hop - 1) // hop
        width = min(MAX_COLUMNS, frames)
        spec = np.zeros((width, ROWS), 'f')
        rgb = np.zeros((width, 3), 'f')
        attacks = _Attacks(rate, size, hop, seconds)
        indices, count, frequencies = _frequency_axis(size, rate)
        cuts = np.searchsorted(np.fft.rfftfreq(size, 1/rate), [250, 4000])
        window = np.hanning(size).astype("f")
        batch = max(1, min(96, 524288 // (channels * size)))
        carry = np.zeros((size // 2, channels), 'f')
        position = 0
        for offset in range(0, frames, batch):
            if cancelled():
                return None
            n = min(batch, frames-offset)
            need = size + (n-1)*hop
            block = np.zeros((need, channels), 'f')
            block[:len(carry)] = carry
            requested = min(need-len(carry), total-position)
            chunk = f.read(requested, dtype="float32", always_2d=True)
            if len(chunk) != requested:
                raise ValueError("音频数据不完整")
            position += len(chunk)
            if not np.isfinite(chunk).all() or (len(chunk) and np.max(np.abs(chunk)) > 1e12):
                raise ValueError("音频含有非有限数值")
            block[len(carry):len(carry)+len(chunk)] = chunk
            carry = block[n*hop:].copy()
            view = np.lib.stride_tricks.sliding_window_view(block, size, axis=0)[::hop]
            # Average channel powers rather than mixing before the FFT. A stereo
            # signal with opposite polarity must still be visible.
            fft = np.fft.rfft(view * window, axis=-1)
            power = np.mean(np.abs(fft)**2, axis=1)
            levels = np.sqrt(np.mean(view[:, :, size//2:size//2+hop]**2, axis=(1, 2)))
            attacks.push(power, levels)
            bands = np.column_stack([part.sum(axis=1) for part in np.split(power, cuts, axis=1)])
            bins = np.maximum.reduceat(power[:, :count], indices, axis=1)
            cols = (offset + np.arange(n, dtype='int64')) * width // frames
            np.maximum.at(spec, cols, bins)
            np.maximum.at(rgb, cols, bands)
        if cancelled():
            return None
        colors, image = _encode(rgb, spec)
        return dict(seconds=seconds, width=width, height=ROWS, rgb=colors, spectrogram=image,
                    frequencies=frequencies, transients=attacks.finish())
