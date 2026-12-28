"""Optional, query-local acoustic comparison for a short model shortlist."""

import numpy as np
import soundfile as sf

from analyze import read_audio


def _transient(samples):
    # Start at the first audible attack. Keep physical time rather than
    # stretching a short hit to the length of a speech or ambience recording.
    samples = samples[np.argmax(np.abs(samples) >= .02):]
    hop = 96  # 2 ms at read_audio's 48 kHz
    frames = np.pad(samples, (0, -len(samples) % hop)).reshape(-1, hop)
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    envelope = rms / rms.max()
    edges = (0, 1, 3, 6, 10, 18, 32, 50, 80, 120, 180, 250, 375, 500)
    opening = np.pad(envelope[:500], (0, max(0, 500 - len(envelope))))
    shape = np.array([opening[a:b].mean() for a, b in zip(edges, edges[1:])])
    # First rise, crest ratio and onset activity over the entire excerpt.
    rise = np.log1p(np.argmax(envelope[:64])) / np.log(64)
    jumps = np.maximum(np.diff(envelope, prepend=0.), 0.)
    dynamics = np.array([rise, rms.max(), jumps.max(), np.sqrt(jumps.sum() / envelope.sum())])
    return shape, dynamics


def _spectrum(samples):
    # Overlapping windows avoid losing a short impact at a frame boundary.
    size = 4096
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(samples, size // 2), size)[::size // 2]
    fft = np.fft.rfft(frames * np.hanning(size).astype("f"), axis=1)
    power = (np.abs(fft) ** 2).sum(axis=0)
    edges = np.geomspace(40, 16000, 31)
    bands = np.searchsorted(edges, np.fft.rfftfreq(size, 1 / 48000))
    energy = np.bincount(bands, weights=power)
    return np.sqrt(energy / energy.sum())


def _features(path, transient, spectrum, cancelled):
    try:
        _, audio = read_audio(path, cancelled, reference=True, native=True)
    except InterruptedError:
        raise
    except (OSError, ValueError, sf.SoundFileError):
        return None
    if audio is None:
        return None
    samples = audio.ravel()
    peak = np.max(np.abs(samples))
    if not np.isfinite(peak) or peak <= 0:
        return None
    samples = samples / peak
    return (_transient(samples) if transient else None,
            _spectrum(samples) if spectrum else None)


def _similarity(reference, candidate, transient, spectrum):
    scores = {}
    if transient:
        # Equal importance for the opening shape and the dynamics summary.
        distance = np.mean([np.mean((a - b) ** 2) for a, b in zip(reference[0], candidate[0])])
        scores["transientScore"] = max(0., 1. - float(np.sqrt(distance)))
    if spectrum:
        # Hellinger distance on normalized band energy, independent of gain.
        distance = np.linalg.norm(reference[1] - candidate[1]) / np.sqrt(2.)
        scores["spectrumScore"] = max(0., 1. - float(distance))
    return scores


def rerank(path, rows, transient, spectrum, cancelled, progress):
    """Score each enabled descriptor against the reference, model weight 100."""
    if cancelled():
        raise InterruptedError
    transient = max(0, min(100, int(transient)))
    spectrum = max(0, min(100, int(spectrum)))
    if not rows or not (transient or spectrum):
        return rows, 0
    total = len(rows)
    progress(0, total)
    reference = _features(path, transient, spectrum, cancelled)
    if cancelled():
        raise InterruptedError
    if reference is None:
        progress(total, total)
        return rows, 0
    ranked, skipped = [], []
    for done, row in enumerate(rows, 1):
        if cancelled():
            raise InterruptedError
        candidate = _features(row["path"], transient, spectrum, cancelled)
        if candidate is None:
            skipped.append(row)
        else:
            scores = _similarity(reference, candidate, transient, spectrum)
            blended = (100 * row["score"] + transient * scores.get("transientScore", 0.)
                       + spectrum * scores.get("spectrumScore", 0.)) / (100 + transient + spectrum)
            ranked.append(dict(row, score=blended, **scores))
        progress(done, total)
    if cancelled():
        raise InterruptedError
    if not ranked:
        return rows, 0
    ranked.sort(key=lambda r: r["score"], reverse=True)
    # A failed read must not let an unadjusted score leapfrog scored matches.
    floor = ranked[-1]["score"]
    tail = [dict(row, score=min(row["score"], floor)) for row in skipped]
    return ranked + tail, len(ranked)
