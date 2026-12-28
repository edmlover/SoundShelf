"""Bounded, local chroma analysis for mono samples. Scores are evidence, not probabilities."""
import numpy as np


_NOTES = "C C# D D# E F F# G G# A A# B".split()
# Emphasise the tonic triad, with weaker support from the other scale degrees.
# The minor template allows a raised leading tone as well as the natural seventh.
_PROFILES = np.array([
    [1, 0, .40, 0, .77, .42, 0, .81, 0, .36, 0, .31],
    [1, 0, .36, .77, 0, .42, 0, .81, .38, 0, .34, .17],
])
_PROFILES -= _PROFILES.mean(axis=1, keepdims=True)
_PROFILES /= np.linalg.norm(_PROFILES, axis=1, keepdims=True)
_TEMPLATES = np.array([np.roll(p, i) for p in _PROFILES for i in range(12)])


def _result(reason, name=None, confidence=0.):
    return dict(key=name, key_confidence=round(float(confidence), 3), key_note=reason)


def _peaks(block, window, rate, size):
    """Interpolate sinusoidal peaks and attenuate their higher partials."""
    spec = np.abs(np.fft.rfft(block * window, n=size))
    power = float(spec @ spec)
    if power < 1e-16:
        return power, None
    hi = min(len(spec)-1, int(4200*size/rate))
    local = np.flatnonzero((spec[1:hi] > spec[:hi-1]) & (spec[1:hi] >= spec[2:hi+1]))+1
    local = local[local >= max(1, round(26*size/rate))]
    if not len(local):
        return power, None
    top = float(spec[local].max())
    local = local[spec[local] > top*.09]
    if len(local) > 20:
        local = local[np.argpartition(spec[local], -20)[-20:]]
    # Estimate the proportion of frame energy accounted for by narrow lines,
    # compensating for the Hann window and FFT zero padding.
    ratio = float(np.sum(spec[local]**2)) * 1.5*size / (len(window)*power)
    if ratio < .18:
        return power, None
    left, middle, right = np.log(np.maximum(spec[local + np.arange(-1, 2)[:, None]], 1e-20))
    shift = .5*(right-left) / np.maximum(2*middle-left-right, 1e-8)
    hz = (local+shift)*rate/size
    amp = spec[local] / top
    multiples = hz[:, None]/hz
    harmonic = ((multiples >= 1.98) & (multiples <= 10.09)
                & (np.abs(multiples-np.rint(multiples)) < .009*multiples)
                & (amp[:, None] <= 2.5*amp))
    weight = amp**.8 * np.where(harmonic.any(axis=1), .075, 1.)
    pitches = 69 + 12*np.log2(hz/440.)
    return power, (pitches, weight/weight.sum(), min(1., ratio))


def analyze_key(samples, sr):
    """Return a pitch class for a stable single note, or a tonic and mode if supported."""
    x = np.asarray(samples, dtype=np.float32)[:int(sr*60)]
    if len(x) < .08*sr:
        return _result("片段太短，无法判断稳定音高")
    if not np.isfinite(x).all():
        return _result("音频包含无效采样值")
    x = x - np.mean(x)
    peak = float(np.max(np.abs(x)))
    if peak < 1e-6:
        return _result("未检测到有效信号")
    x /= peak
    width = min(len(x), round(.24*sr))
    size = 1 << (2*width-1).bit_length()
    window = np.hanning(width).astype('f')
    # Use evenly spaced, overlapping frames including both ends of the sample.
    starts = np.linspace(0, len(x)-width, 1+int(np.ceil((len(x)-width)/(.10*sr))), dtype=int)
    frames = [_peaks(x[i:i+width], window, sr, size) for i in starts]
    floor = max(p for p, _ in frames)*1e-4
    active = [p**.25 for p, _ in frames if p > floor]
    tonal = [(p**.25, v) for p, v in frames if p > floor and v is not None]
    if not tonal or sum(w for w, _ in tonal) < .42*sum(active):
        return _result("稳定谐波不足，可能是打击声或噪声")

    pitches = np.concatenate([v[0] for _, v in tonal])
    weights = np.concatenate([w*v[1]*v[2] for w, v in tonal])
    weights /= weights.sum()
    # Align the semitone grid to small global tuning offsets. Reject evidence
    # centred halfway between notes, rather than rounding arbitrarily.
    lattice = np.sum(weights * np.exp(2j*np.pi*pitches))
    offset = np.angle(lattice)/(2*np.pi)
    if abs(lattice) < .32 or abs(offset) > .41:
        return _result("音高不稳定或偏离标准音高过多")
    nearest = np.rint(pitches-offset)
    weights *= np.clip(1.-(pitches-offset-nearest)**2*4, 0, 1)
    chroma = np.bincount(nearest.astype(int)%12, weights=weights, minlength=12)
    chroma /= chroma.sum()
    evidence = min(1., sum(w*v[2] for w, v in tonal)/sum(active)) * abs(lattice)
    root = int(chroma.argmax())
    if chroma[root] > .72:
        conf = .40 + .55*chroma[root]*evidence
        return _result("单音占主导，仅标音名，大小调未定", _NOTES[root], conf)

    centered = chroma - chroma.mean()
    scores = _TEMPLATES @ centered / max(np.linalg.norm(centered), 1e-10)
    best, runner = scores.argsort()[-2:][::-1]
    score, margin = scores[best], scores[best]-scores[runner]
    root = best % 12
    minor = best >= 12
    third = chroma[(root + (3 if minor else 4)) % 12]
    if (score < .61 or margin < .065 or chroma[root] < .10 or third < .06
            or np.count_nonzero(chroma >= .055) < 3):
        return _result("调式证据不足或候选过于接近")
    confidence = .20 + .30*score + .17*min(1., margin/.30) + .29*evidence
    mode = "minor" if minor else "major"
    if np.count_nonzero(chroma >= .055) == 3:
        return _result("根据三和弦估算，整段调性待确认", f"{_NOTES[root]} {mode}", min(.78, confidence))
    return _result("按各音级能量和大小调模板估算", f"{_NOTES[root]} {mode}", confidence)
