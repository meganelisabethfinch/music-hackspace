"""Cheap checks on generated audio (numpy only): tempo near the target, key, and silent call gaps.
Audio is mono float32 unless stated."""
from typing import Optional, Sequence

import numpy as np

from .types import Key, Region

# Krumhansl-Kessler key profiles, C first.
_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def _frames(y: np.ndarray, size: int, hop: int) -> np.ndarray:
    if len(y) < size:
        y = np.pad(y, (0, size - len(y)))
    n = 1 + (len(y) - size) // hop
    idx = np.arange(size)[None, :] + hop * np.arange(n)[:, None]
    return y[idx] * np.hanning(size)


def detect_bpm(y: np.ndarray, sr: int, target: float, tolerance: float = 0.08) -> Optional[float]:
    """Tempo within ±tolerance of `target`, from autocorrelation of the spectral-flux onset envelope at one- and
    two-bar lags (4/4). Assumes the music is near the target: it refines, it doesn't search all tempos."""
    hop = 256
    mag = np.abs(np.fft.rfft(_frames(y, 1024, hop), axis=1))
    onset = np.maximum(np.diff(np.log1p(mag), axis=0), 0).sum(1)
    onset -= onset.mean()
    ac = np.correlate(onset, onset, "full")[len(onset) - 1:]
    ac /= ac[0] + 1e-9
    fps, best = sr / hop, None
    for beats in (4, 8):
        centre = beats * 60 / target * fps
        lo, hi = int(centre * (1 - tolerance)), int(centre * (1 + tolerance)) + 1
        if hi + 1 >= len(ac):
            continue
        k = lo + int(np.argmax(ac[lo:hi]))
        curve = ac[k - 1] - 2 * ac[k] + ac[k + 1]  # parabolic interpolation for a sub-frame lag
        lag = k + (0.5 * (ac[k - 1] - ac[k + 1]) / curve if curve else 0)
        if best is None or ac[k] > best[1]:
            best = (beats * 60 * fps / lag, ac[k])
    return float(best[0]) if best else None


def chroma(y: np.ndarray, sr: int) -> np.ndarray:
    """Energy per pitch class (C first), 55-2000 Hz."""
    size = 8192
    mag = np.abs(np.fft.rfft(_frames(y, size, size // 2), axis=1)).sum(0)
    freqs = np.fft.rfftfreq(size, 1 / sr)
    use = (freqs >= 55) & (freqs <= 2000)
    pcs = np.round(12 * np.log2(freqs[use] / 440.0) + 9).astype(int) % 12
    return np.bincount(pcs, weights=mag[use] ** 2, minlength=12)


def detect_key(y: np.ndarray, sr: int) -> Key:
    c = chroma(y, sr)
    scores = [(np.corrcoef(np.roll(p, k), c)[0, 1], k, mode)
              for k in range(12) for p, mode in ((_MAJOR, "major"), (_MINOR, "minor"))]
    _, root, mode = max(scores)
    return Key(root, mode)


def key_matches(found: Key, target: Key) -> bool:
    """Same key or its relative (same notes): a chroma profile can't tell those apart reliably."""
    return found in (target, target.relative())


def rms(y: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(y)))) if len(y) else 0.0


def gap_ratio(y: np.ndarray, sr: int, calls: Sequence[Region], gaps: Sequence[Region]) -> float:
    """Loudest gap RMS / mean call RMS. Below 0.1 means the gaps are effectively silent."""
    call = np.mean([rms(y[int(r.start * sr):int(r.end * sr)]) for r in calls])
    gap = max(rms(y[int(r.start * sr):int(r.end * sr)]) for r in gaps)
    return float(gap / call) if call > 0 else float("inf")
