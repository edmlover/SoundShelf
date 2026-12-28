"""Local beat and sample-type estimates. No filename or library assumptions."""
import numpy as np


def _attacks(x, sr):
    """Band energy rises, ~5 ms apart. Pad left to include the first strike."""
    hop = max(1, round(.005 * sr))
    size = max(32, 2 ** round(np.log2(sr * .023)))
    windows = np.lib.stride_tricks.sliding_window_view(
        np.pad(x, (size // 2, size // 2)), size)[::hop]
    taper = np.hanning(size).astype('f')
    edges = np.array([0, 3, 6, 12, 24, 48, 96, 192])
    edges = edges[edges <= size // 2]
    bands = np.empty((len(windows), len(edges)), 'f')
    for i in range(0, len(windows), 512):
        fft = np.fft.rfft(windows[i:i + 512] * taper, axis=1)
        power = np.square(np.abs(fft))
        bands[i:i + len(fft)] = np.sqrt(np.add.reduceat(power, edges, axis=1))

    # Require local and global prominence. Keep the weights for accent patterns.
    rise = bands - np.pad(bands, ((2, 0), (0, 0)))[:-2]
    flux = np.linalg.norm(np.maximum(rise, 0.), axis=1)
    floor = np.median(np.lib.stride_tricks.sliding_window_view(
        np.pad(flux, 20), 41), axis=1)
    peak = np.lib.stride_tricks.sliding_window_view(np.pad(flux, 8), 17).max(axis=1)
    idx = np.flatnonzero((flux == peak) & (flux > np.r_[0., flux[:-1]])
                         & (flux > 2.25 * floor + .065 * flux.max()))
    return idx, flux[idx].astype(float), hop / sr, len(windows)


def _tempo(idx, weights, dt, frames):
    """Match accented attacks at beat, two-beat and three-beat distances."""
    if len(idx) < 4 or (idx[-1] - idx[0]) * dt < .80:
        return None, 0.
    # Smoothed autocorrelation of a sparse onset train. Normalize by total
    # energy, so a match between just the first and last hits cannot dominate.
    train = np.zeros(frames)
    train[idx] = weights
    n = 1 << (2 * frames - 1).bit_length()
    power = np.abs(np.fft.rfft(train, n)) ** 2
    corr = np.fft.irfft(power, n)[:frames]
    corr /= corr[0]
    kernel = np.exp(-.5 * (np.arange(-8, 9) * dt / .013) ** 2)
    corr = np.convolve(corr, kernel, 'same')
    lags = np.arange(round(60 / 210 / dt), round(60 / 48 / dt) + 1)
    corr = np.pad(corr, (0, max(0, 3 * lags[-1] + 1 - frames)))
    support = corr[lags] + .42 * corr[2 * lags] + .18 * corr[3 * lags]
    lag = lags[support.argmax()]
    # An integer lag may favor alternate attacks when the true interval is
    # between frames. Resolve near-ties in favor of all equally strong hits.
    half = np.flatnonzero(np.abs(2 * lags - lag) <= 2)
    if len(half):
        best = half[support[half].argmax()]
        if support[best] >= .97 * support.max():
            lag = lags[best]
    if corr[lag] < .32 or support.max() < .51:
        return None, 0.

    # Refine quantized lags against several beats. Downweight incidental weak
    # hits and require repeated direct evidence before publishing an estimate.
    multiples = np.arange(1, 9)
    target = idx[:, None] + lag * multiples
    right = np.searchsorted(idx, target).clip(1, len(idx) - 1)
    nearest = right - (np.abs(idx[right - 1] - target) < np.abs(idx[right] - target))
    matched = np.abs(idx[nearest] - target) * dt < .027 + .003 * multiples
    direct = matched[:, 0] & (weights > weights.max() * .12)
    if direct.sum() < 3:
        return None, 0.
    distance = idx[nearest] - idx[:, None]
    w = matched * weights[:, None] * weights[nearest]
    period = dt * np.sum(w * distance * multiples) / np.sum(w * multiples ** 2)
    bpm = float(60 / period)
    if not 47.8 <= bpm <= 210.3:
        return None, 0.
    confidence = .24 + .55 * support.max() / 1.6 + .18 * min(1., direct.sum() / 8)
    return round(bpm, 2), round(min(.95, float(confidence)), 2)


def analyze_rhythm(samples, sr):
    """Analyze one full mono clip. Confidence is heuristic, not calibrated."""
    result = dict(bpm=None, bpm_confidence=0., bpm_alternatives=[],
                  form=None, form_confidence=0., rhythm_note="节拍或起音证据不足")
    x = np.asarray(samples, dtype='f')
    if x.ndim != 1 or not 1000 <= sr <= 768000 or not np.isfinite(x).all():
        raise ValueError("节奏分析需要有效的单声道数据和采样率")
    if len(x) < .006 * sr or np.ptp(x) < 1e-6:
        return result
    x = x / np.max(np.abs(x))
    idx, weights, dt, frames = _attacks(x, sr)
    seconds = len(x) / sr
    bpm, confidence = _tempo(idx, weights, dt, frames)
    if bpm:
        beats = seconds * bpm / 60
        # Duration is only used after independently estimating tempo. A crop
        # of a longer performance can have a clear pulse without being a loop.
        aligned = abs(round(beats) - beats) <= .055
        count = round(beats)
        covered = (idx[-1] - idx[0]) * dt >= seconds * .60
        if aligned and covered and count >= 3:
            # A tightly cropped loop has more precise duration than our attack
            # grid. Do not snap if the correction would exceed 12 ms.
            if abs(seconds - count * 60 / bpm) <= .012:
                bpm = round(60 * count / seconds, 2)
            result.update(form="loop", form_confidence=round(min(.94, confidence + .08), 2),
                          rhythm_note=f"起音周期稳定，时长接近 {count} 拍")
        else:
            result["rhythm_note"] = "检测到周期性起音，循环边界证据不足"
        alternatives = [round(v, 2) for v in (bpm * .5, bpm * 2) if 30 <= v <= 300]
        result.update(bpm=bpm, bpm_confidence=confidence, bpm_alternatives=alternatives)
    elif len(idx):
        main = idx[weights >= .30 * weights.max()] * dt
        span = main[-1] - main[0]
        # A concentrated attack plus short body or substantially decayed tail.
        energy = x ** 2
        early = energy[:round((main[0] + .25) * sr)].sum() / energy.sum()
        if span <= .13 and (seconds <= .4 or (seconds <= 6 and early > .68)):
            result.update(form="oneshot", form_confidence=.88 if early > .85 else .72,
                          rhythm_note="主要起音集中，未检测到重复拍点")
    return result
