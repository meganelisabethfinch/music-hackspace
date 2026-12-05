"""Step 3: note list + onsets -> musical features -> weighted WASABI vocabulary tags.

All thresholds are starting points, meant to be tuned on real recordings.
"""

from __future__ import annotations

import numpy as np

from .notes import Note

SCALES = {
    "major": {0, 2, 4, 5, 7, 9, 11},
    "minor": {0, 2, 3, 5, 7, 8, 10},
    "dorian": {0, 2, 3, 5, 7, 9, 10},
    "mixolydian": {0, 2, 4, 5, 7, 9, 10},
    "minor_pentatonic": {0, 3, 5, 7, 10},
    "major_pentatonic": {0, 2, 4, 7, 9},
    "blues": {0, 3, 5, 6, 7, 10},
}
BLUE = {3, 6, 10}  # b3, b5, b7 relative to the root


def clean_notes(notes: list[Note]) -> list[Note]:
    """Drop ring-outs: a note starting while the same pitch is still sounding."""
    out: list[Note] = []
    for n in notes:
        if any(o.pitch == n.pitch and o.start <= n.start < o.end for o in out):
            continue
        out.append(n)
    return out


def _beat_fracs(onsets: np.ndarray, beats: np.ndarray) -> np.ndarray:
    """Position of each onset inside its beat, 0-1 (needs >= 2 beats)."""
    fr = []
    for t in onsets:
        i = np.searchsorted(beats, t) - 1
        if 0 <= i < len(beats) - 1:
            fr.append((t - beats[i]) / (beats[i + 1] - beats[i]))
    return np.array(fr)


def compute(notes: list[Note], onsets: np.ndarray, beats: np.ndarray, key_root: int, scale: str,
            grid_is_real: bool = False) -> dict:
    """Features from cleaned notes. beats = beat times in seconds (from the backing, or estimated)."""
    notes = clean_notes(notes)
    f: dict = {"n_notes": len(notes)}
    if len(notes) < 4:
        return f
    span = notes[-1].end - notes[0].start
    f["density"] = len(notes) / span  # notes per second

    # share of the phrase with no note sounding
    iv = sorted((n.start, n.end) for n in notes)
    covered, cur_s, cur_e = 0.0, *iv[0]
    for s, e in iv[1:]:
        if s > cur_e:
            covered += cur_e - cur_s
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    covered += cur_e - cur_s
    f["space"] = 1 - covered / span

    degs = np.array([(n.pitch - key_root) % 12 for n in notes])
    dur = np.array([n.end - n.start for n in notes])
    f["blue_share"] = float(dur[np.isin(degs, list(BLUE))].sum() / dur.sum())
    f["outside_share"] = float(dur[~np.isin(degs, list(SCALES[scale]))].sum() / dur.sum())

    steps = np.abs(np.diff([n.pitch for n in notes]))
    f["median_interval"] = float(np.median(steps))
    f["range"] = max(n.pitch for n in notes) - min(n.pitch for n in notes)

    fr = _beat_fracs(onsets, beats)
    if len(fr) >= 6:
        off = fr[(fr > 0.4) & (fr < 0.8)]  # the "and" of each beat
        if len(off) >= 3:
            m = float(np.median(off))
            f["swing_ratio"] = m / (1 - m)  # 1.0 straight, 2.0 triplet swing
        sixteenth = (np.abs(fr - 0.25) < 0.08) | (np.abs(fr - 0.75) < 0.08)
        f["syncopation"] = float(sixteenth.mean())
        if grid_is_real:  # only meaningful against a real backing grid
            near = np.minimum(fr, 1 - fr) < 0.15
            signed = np.where(fr < 0.5, fr, fr - 1)[near]
            beat_s = float(np.median(np.diff(beats)))
            f["timing_ms"] = float(np.mean(signed) * beat_s * 1000)
    return f


def _up(v, lo, hi):
    """Weight 0.5 at the threshold lo, rising to 1.0 at hi."""
    return float(np.clip(0.5 + 0.5 * (v - lo) / (hi - lo), 0.5, 1.0))


def to_tags(f: dict) -> dict[str, float]:
    """Feature thresholds -> {vocabulary tag: weight}."""
    t: dict[str, float] = {}

    def add(tag, w):
        t[tag] = max(t.get(tag, 0), round(w, 2))

    if "density" not in f:
        return t
    d = f["density"]
    if d > 5.5:
        add("virtuoso", _up(d, 5.5, 10)); add("energetic", _up(d, 5.5, 10))
    elif d < 2:
        add("minimalist", _up(-d, -2, -0.5)); add("mellow", _up(-d, -2, -0.5))
    if f["space"] > 0.5:
        add("minimalist", _up(f["space"], 0.5, 0.8)); add("atmospheric", _up(f["space"], 0.5, 0.8))
    if f["blue_share"] > 0.25:
        add("blues", _up(f["blue_share"], 0.25, 0.5))
    if f["outside_share"] > 0.2:
        add("bebop", _up(f["outside_share"], 0.2, 0.4))
    if f["median_interval"] <= 2:
        add("melodic", 0.7)
    elif f["median_interval"] >= 5:
        add("experimental", _up(f["median_interval"], 5, 9))
    if f["range"] > 24:
        add("virtuoso", _up(f["range"], 24, 36))
    # fast runs fill every subdivision, so swing and syncopation only mean something at moderate density
    rhythmic = d < 5
    if rhythmic and f.get("swing_ratio", 1) > 1.4:
        add("swing", _up(f["swing_ratio"], 1.4, 2.0))
    if rhythmic and f.get("syncopation", 0) > 0.3:
        add("funky", _up(f["syncopation"], 0.3, 0.6)); add("groovy", _up(f["syncopation"], 0.3, 0.6))
    if "timing_ms" in f:
        if f["timing_ms"] > 20:
            add("laid back", _up(f["timing_ms"], 20, 60))
        elif f["timing_ms"] < -10:
            add("upbeat", _up(-f["timing_ms"], 10, 40))
    return t
