"""Cheap checks on generated audio (numpy only): tempo near the target, key, and silent call gaps.
Audio is mono float32 unless stated."""
from dataclasses import dataclass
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
    """Tempo within ±tolerance of `target` (None if there is no beat to measure), from autocorrelation of the
    spectral-flux onset envelope at one- and two-bar lags (4/4). Assumes the music is near the target: it refines, it doesn't search all tempos."""
    hop = 256
    mag = np.abs(np.fft.rfft(_frames(y, 1024, hop), axis=1))
    onset = np.maximum(np.diff(np.log1p(mag), axis=0), 0).sum(1)
    if not len(onset) or onset.max() < 1.0:  # nothing starts or changes: no beat to measure (a steady tone, silence)
        return None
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


SCALES = {"major": (0, 2, 4, 5, 7, 9, 11), "minor": (0, 2, 3, 5, 7, 8, 10)}  # natural minor
# Share of pitch energy on the scale's notes. Noise scores about 0.58 (7 of 12 notes); measured on generated
# call phrases, in-key ones scored 0.85-0.99 and audibly off-key ones 0.66-0.79.
MIN_KEY_FIT = 0.8


def scale_pitch_classes(key: Key) -> list:
    return [(key.root + step) % 12 for step in SCALES[key.mode]]


def key_fit(y: np.ndarray, sr: int, key: Key) -> float:
    """Share (0-1) of the audio's pitch energy that falls on the notes of `key`'s scale.
    Works on short or solo audio, where naming the key (detect_key) is unreliable."""
    c = chroma(y, sr)
    total = c.sum()
    return float(c[scale_pitch_classes(key)].sum() / total) if total > 0 else 0.0


@dataclass(frozen=True)
class KeyCheck:
    target: Key
    found: Key       # best-matching key by profile (reliable on full mixes, not on short phrases)
    matches: bool    # found is the target or its relative
    fit: float       # key_fit against the target

    def in_key(self, min_fit: float = MIN_KEY_FIT) -> bool:
        """For full mixes use `matches`; for short or solo phrases use this."""
        return self.fit >= min_fit

    def to_json(self) -> dict:
        return {"target": str(self.target), "found": str(self.found), "matches": self.matches,
                "fit": round(self.fit, 3)}


def check_key(y: np.ndarray, sr: int, key: Key) -> KeyCheck:
    """One key check for any audio (mono or [channels, samples]): what key it sounds in and how well it fits `key`."""
    y = y.mean(axis=0) if y.ndim == 2 else y
    found = detect_key(y, sr)
    return KeyCheck(key, found, key_matches(found, key), key_fit(y, sr, key))


def rms(y: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(y)))) if len(y) else 0.0


def gap_ratio(y: np.ndarray, sr: int, calls: Sequence[Region], gaps: Sequence[Region]) -> float:
    """Loudest gap RMS / mean call RMS. Below 0.1 means the gaps are effectively silent."""
    call = np.mean([rms(y[int(r.start * sr):int(r.end * sr)]) for r in calls])
    gap = max(rms(y[int(r.start * sr):int(r.end * sr)]) for r in gaps)
    return float(gap / call) if call > 0 else float("inf")


def bar_loudness(y: np.ndarray, sr: int, bar_seconds: float) -> list:
    """RMS of each whole bar (mono or [channels, samples])."""
    y = y.mean(axis=0) if y.ndim == 2 else y
    n = int(round(bar_seconds * sr))
    return [rms(y[i:i + n]) for i in range(0, len(y) - n + 1, n)]


def fades_out(y: np.ndarray, sr: int, bar_seconds: float, ratio: float = 0.5) -> bool:
    """True if the last bar is much quieter than a typical bar: the model wrote an ending, which breaks a loop."""
    bars = bar_loudness(y, sr, bar_seconds)
    return len(bars) > 1 and bars[-1] < ratio * float(np.median(bars))
