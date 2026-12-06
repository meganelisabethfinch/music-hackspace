"""How the take was played: the metrics with the strongest link to judged quality (METRICS.md), from the lead's notes.

Gregorio et al. (NIME 2015, [1] in METRICS.md) compared MIDI features of jazz piano solos with experts' ratings. Their
most informative features, measured here on the transcribed lead part over the whole take, in order of evidence:

- swing: beat-upbeat ratio (long eighth / short eighth); [1]'s strongest group (short-swing share, 4 of its top 10).
- guide_voice_leading: at each chord change, the share of the notes around it (one beat each side) on the guide
  tones (3rd, 7th) both chords share; [1] guide-tone voice leading.
- chord_tones_spread: std of the chord-tone share bar by bar; lower (steadier) went with higher ratings in [1].
- chord_fit: share of note time on the current chord's scale; [1] diatonic share, mean +0.536. Professionals
  0.78-0.83 ([2] BebopNet).
- note_density: notes per second; [1] mean +0.535. A chord or strum counts once (strokes()), as it does for swing.

Same names as the live metrics in services/metrics (shown with app.py SESSION_METRICS), which compute them from audio.
The chords come from the backing track (services/metrics/backing.py). The take starts with the backing (session.js),
and the backing loops, so take time t is backing time t mod its length; a seek or a live "Next section" breaks that.
"""

from __future__ import annotations

import math

import numpy as np

from .notes import Note

NAMES = ("swing", "guide_voice_leading", "chord_tones_spread", "chord_fit", "note_density")
MIN_PER_VALUE = 2  # notes needed in a bar (chord_tones_spread) or around a change (guide_voice_leading)


STROKE = 0.03  # notes starting within this many seconds are one stroke (a chord, a strum)


def strokes(notes: list[Note]) -> np.ndarray:
    """The note starts, with each chord or strum (notes starting within STROKE s of the one before) as one onset."""
    starts = np.sort([n.start for n in notes])
    return starts[np.concatenate([[True], np.diff(starts) > STROKE])] if len(starts) else starts


def _round(v: float | None) -> float | None:
    return None if v is None or not math.isfinite(v) else round(float(v), 3)


def swing(onsets: np.ndarray, beats: np.ndarray) -> float | None:
    """2 ** median log2 beat-upbeat ratio, over the beats marked by an onset at both ends with exactly one onset
    between (ratios outside 0.25-4 dropped). An onset marks a beat from a 32nd before to a 16th after it."""
    logs = []
    for a, b in zip(beats, beats[1:]):
        p = b - a
        near = lambda t: onsets[(onsets >= t - p / 8) & (onsets <= t + p / 4)]
        sa, sb = near(a), near(b)
        if not len(sa) or not len(sb):
            continue
        start, end = sa[np.argmin(np.abs(sa - a))], sb[np.argmin(np.abs(sb - b))]
        between = onsets[(onsets > a + p / 4) & (onsets < b - p / 8)]
        if len(between) == 1 and 0.25 < (r := (between[0] - start) / (end - between[0])) < 4:
            logs.append(math.log2(r))
    return 2 ** float(np.median(logs)) if logs else None


def _share(notes: list[Note], good, lo: float = -math.inf, hi: float = math.inf) -> float | None:
    """Share of the notes' time within [lo, hi] for which good(note) holds (None if no note sounds there)."""
    total = on = 0.0
    for n in notes:
        d = min(n.end, hi) - max(n.start, lo)
        if d > 0:
            total += d
            on += d * bool(good(n))
    return on / total if total else None


def playback(notes: list[Note], backing=None) -> dict:
    """What /complete's player draws: the lead's notes ([start, end, pitch, fits], fits = on the scale of the chord
    under its start, or None with no chord there), and the backing's chords over one pass of it ([start, end, name],
    in backing time; the backing loops every `length` seconds)."""
    chords, length = [], None
    if backing is not None and any(c is not None for c in backing.chords):
        length = backing.duration
        for i, c in enumerate(backing.chords):
            if c is None:
                continue
            end = round(min((i + 1) * backing.segment, length), 3)
            if chords and chords[-1][2] == c.name and abs(chords[-1][1] - i * backing.segment) < 1e-6:
                chords[-1][1] = end
            else:
                chords.append([round(i * backing.segment, 3), end, c.name])
    out = []
    for n in notes:
        c = backing.chord_at(n.start % length) if length else None
        out.append([round(n.start, 3), round(n.end, 3), n.pitch, None if c is None else n.pitch % 12 in c.scale])
    return {"notes": out, "chords": chords, "length": None if length is None else round(length, 3)}


def compute(notes: list[Note], onsets: np.ndarray, beats: np.ndarray, backing=None,
            skipped: list[list[float]] | None = None) -> dict[str, float | None]:
    """The metrics (None where the take has too little to measure). backing: a services.metrics BackingTrack, or
    None (no chords: only swing and density). skipped: [start, end] not analysed (the calls in call and response):
    left out of the time the density is measured over."""
    out: dict[str, float | None] = dict.fromkeys(NAMES)
    if len(notes) < 2:
        return out
    a, b = notes[0].start, notes[-1].end
    off = sum(max(0.0, min(e, b) - max(s, a)) for s, e in skipped or [])
    out["note_density"] = len(strokes(notes)) / max(b - a - off, 1e-3)
    out["swing"] = swing(np.sort(onsets), np.asarray(beats))
    chords = [c for c in getattr(backing, "chords", []) if c is not None]
    if chords:
        length = backing.duration
        chord_at = lambda t: backing.chord_at(t % length)

        # each note is judged against the chord at its start; notes over silence in the backing are left out
        under = [n for n in notes if chord_at(n.start) is not None]
        on_scale = lambda n: n.pitch % 12 in chord_at(n.start).scale
        on_tone = lambda n: n.pitch % 12 in chord_at(n.start).tones

        out["chord_fit"] = _share(under, on_scale)

        # chord_tones_spread: the chord-tone share of each bar (4 beats), then its std
        beat = float(np.median(np.diff(beats))) if len(beats) > 1 else 0.5
        shares = []
        boundaries = backing.repeat_times(backing.downbeats, notes[-1].end)
        if not len(boundaries):
            t0 = float(beats[0]) if len(beats) else 0.0
            boundaries = t0 + 4 * beat * np.arange(int((notes[-1].end - t0) // (4 * beat)) + 2)
        for lo, hi in zip(boundaries, boundaries[1:]):
            in_bar = [n for n in under if n.start < hi and n.end > lo]
            if len(in_bar) >= MIN_PER_VALUE:
                shares.append(_share(in_bar, on_tone, lo, hi))
        shares = [v for v in shares if v is not None]
        if len(shares) >= 2:
            out["chord_tones_spread"] = float(np.std(shares))

        # guide_voice_leading: every chord change the take passes (the backing's changes, loop after loop)
        changes = [(t, sorted(set(a.guide_tones) & set(b.guide_tones))) for t, a, b in backing.changes()]
        changes = [(t, common) for t, common in changes if common]
        values = []
        for loop in range(int(notes[-1].end // length) + 1):
            for t, common in changes:
                at = loop * length + t
                near = [n for n in notes if n.start < at + beat and n.end > at - beat]
                v = _share(near, lambda n: n.pitch % 12 in common, at - beat, at + beat)
                if len(near) >= MIN_PER_VALUE and v is not None:
                    values.append(v)
        if values:
            out["guide_voice_leading"] = float(np.mean(values))
    return {k: _round(v) for k, v in out.items()}
