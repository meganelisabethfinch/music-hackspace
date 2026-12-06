"""Where the notes start in a solo take, and cutting calls out of it on note boundaries (numpy only).

A call is a few bars cut out of a solo take that runs the whole loop. A bar line often falls inside a note, or on the
attack of the next one, so a plain cut either leaves a stray tail at the start of the call or chops the next note's
attack at its end. `cut_call` moves each cut to just before a note start instead.
Audio is mono float32 unless stated."""
from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

import numpy as np

REACH = 0.1          # a note starting within this of the bar line counts as "on" it
WAIT_FRACTION = 0.5  # a call may start this much of its length late, waiting for a note to start
SOUNDING = 0.1       # a level above this share of the take's RMS means a note is sounding
LOOKBACK = 0.06      # the cut goes at the quietest point this far before a note's start


def _frames(y: np.ndarray, size: int, hop: int) -> np.ndarray:
    if len(y) < size:
        y = np.pad(y, (0, size - len(y)))
    n = 1 + (len(y) - size) // hop
    return y[np.arange(size)[None, :] + hop * np.arange(n)[:, None]] * np.hanning(size)


def note_starts(y: np.ndarray, sr: int, min_gap: float = 0.07) -> np.ndarray:
    """Times (s) where a note or chord starts: peaks of the spectral flux (how much the spectrum grows each frame)."""
    size = max(64, round(0.0213 * sr))  # about 1024 samples at 48 kHz
    hop = size // 4
    mag = np.log1p(30 * np.abs(np.fft.rfft(_frames(y, size, hop), axis=1)))
    flux = np.maximum(np.diff(mag, axis=0), 0).sum(1)
    med = np.median(flux)
    mad = np.median(np.abs(flux - med)) * 1.4826
    thr = max(med + 3 * mad, 0.15 * flux.max()) if len(flux) else 0.0
    out: list = []
    for i in range(1, len(flux) - 1):
        if flux[i] > thr and flux[i] >= flux[i - 1] and flux[i] >= flux[i + 1]:
            t = (i + 1) * hop / sr
            if not out or t - out[-1] >= min_gap:
                out.append(t)
    return np.array(out)


def _level(y: np.ndarray, sr: int, t: float, width: float, after: bool = True) -> float:
    a, b = (t, t + width) if after else (t - width, t)
    a, b = max(0, int(a * sr)), min(len(y), int(b * sr))
    return float(np.sqrt(np.mean(y[a:b] ** 2))) if b > a else 0.0


def quiet_point(y: np.ndarray, sr: int, start: float) -> float:
    """The quietest moment just before a note starts: cutting there keeps the whole attack on one side of the cut."""
    a, b = max(0, int((start - LOOKBACK) * sr)), min(len(y), int((start + 0.005) * sr))
    w = max(2, int(0.002 * sr))
    step = max(1, w // 2)
    levels = [float(np.sqrt(np.mean(y[i:i + w] ** 2))) for i in range(a, max(a + 1, b - w), step)]
    return (a + int(np.argmin(levels)) * step) / sr if levels else start - 0.02


@dataclass(frozen=True)
class Cut:
    start: float
    end: float
    start_clean: bool  # the call comes in on a note (or in silence), not in the middle of one
    end_clean: bool    # no note is chopped off at its end


def cut_call(y: np.ndarray, sr: int, start: float, end: float, starts: Optional[np.ndarray] = None) -> Cut:
    """Move one call's cuts (the bar lines `start`, `end`, in seconds) onto note boundaries.
    Start: on the note starting at the bar line; if a note is already sounding there, wait for the next note (at most
    WAIT_FRACTION of the call). End: stop before the note starting at the line; if a note would be chopped off,
    end before it instead. A cut that can't be placed cleanly stays on the bar line and is reported as not clean."""
    starts = note_starts(y, sr) if starts is None else starts
    ref = float(np.sqrt(np.mean(y ** 2))) or 1.0

    def near(t: float) -> Optional[float]:
        return float(starts[np.argmin(np.abs(starts - t))]) if len(starts) and np.min(np.abs(starts - t)) <= REACH else None

    start_clean, o = True, near(start)
    if o is None and _level(y, sr, start, 0.04) > SOUNDING * ref:
        later = starts[(starts > start) & (starts <= start + WAIT_FRACTION * (end - start))]
        o, start_clean = (float(later[0]), True) if len(later) else (None, False)
    s2 = 0.0 if start < 0.01 else (quiet_point(y, sr, o) if o is not None else start)

    end_clean, o = True, near(end)
    if o is not None:
        e2 = quiet_point(y, sr, o)
    elif _level(y, sr, end, 0.04, after=False) > SOUNDING * ref:  # a note is chopped off at the end
        before = starts[(starts < end) & (starts > s2 + 0.5 * (end - s2))]
        e2, end_clean = (quiet_point(y, sr, float(before[-1])), True) if len(before) else (end, False)
    else:
        e2 = end
    return Cut(s2, e2, start_clean, end_clean)


def cut_calls(y: np.ndarray, sr: int, spans: Sequence[Tuple[float, float]]) -> list:
    starts = note_starts(y, sr)
    return [cut_call(y, sr, s, e, starts) for s, e in spans]
