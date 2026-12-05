"""Improvisation metrics, each updated one Frame at a time over a rolling window (see METRICS.md for the
numbering, evidence and sources)."""
import math
from collections import Counter, deque
from typing import List, Optional, Tuple

import numpy as np

from services.metrics.backing import BackingTrack, Chord
from services.metrics.features import Frame


class Metric:
    name = "metric"
    label = "Metric"
    range: Tuple[float, float] = (0.0, 1.0)  # expected range, for display
    expert_range: Optional[Tuple[float, float]] = None  # range measured on expert players, where published
    expert_source: Optional[str] = None

    def update(self, frame: Frame) -> None:
        raise NotImplementedError

    @property
    def value(self) -> Optional[float]:
        raise NotImplementedError


class TimedValues:
    """(time, value) pairs from the last `window_seconds`."""

    def __init__(self, window_seconds: float):
        self.window_seconds = window_seconds
        self.items = deque()

    def add(self, time: float, value: float) -> None:
        self.items.append((time, value))

    def trim(self, now: float) -> None:
        while self.items and self.items[0][0] < now - self.window_seconds:
            self.items.popleft()

    @property
    def values(self) -> np.ndarray:
        return np.array([v for _, v in self.items])


def entropy(counts: np.ndarray) -> Optional[float]:
    """Shannon entropy normalised to 0..1 by log(number of bins)."""
    total = counts.sum()
    if total <= 0:
        return None
    p = counts[counts > 0] / total
    return max(0.0, float(-(p * np.log(p)).sum() / math.log(len(counts))))


# ---------------------------------------------------------------------------------------------------------
# Harmony (chroma + backing-track analysis)
# ---------------------------------------------------------------------------------------------------------

class ChordShare(Metric):
    """Mean share of chroma energy on a chord-relative pitch-class set, over the last `window_frames`
    non-silent frames that have a backing chord."""

    def __init__(self, backing: BackingTrack, window_frames: int, silence_db: float = -50.0):
        self.backing = backing
        self.window_frames = window_frames
        self.silence_db = silence_db
        self.shares = deque()
        self.total = 0.0

    def pitch_classes(self, chord: Chord) -> List[int]:
        raise NotImplementedError

    def update(self, frame: Frame) -> None:
        chord = self.backing.chord_at(frame.time)
        if frame.rms_db < self.silence_db or chord is None or frame.chroma.sum() <= 0:
            return
        share = frame.chroma[self.pitch_classes(chord)].sum() / frame.chroma.sum()
        self.shares.append(share)
        self.total += share
        if len(self.shares) > self.window_frames:
            self.total -= self.shares.popleft()

    @property
    def value(self) -> Optional[float]:
        return self.total / len(self.shares) if self.shares else None


class ChordFit(ChordShare):
    """#2: share on the current chord's chord-scale (BebopNet scale match; NIME 2015 diatonic)."""

    name = "chord_fit"
    label = "Fits the chord"
    expert_range = (0.78, 0.83)
    expert_source = "Scale match of 8 professional jazz saxophonists, BebopNet (ISMIR 2020) Table 1"

    def pitch_classes(self, chord: Chord) -> List[int]:
        return chord.scale


class ChordToneShare(ChordShare):
    """#3: share on the current chord's tones 1-3-5-7 (BebopNet chord match; NIME 2015 chord tones)."""

    name = "chord_tones"
    label = "Chord tones"
    expert_range = (0.50, 0.54)
    expert_source = "Chord match of 8 professional jazz saxophonists, BebopNet (ISMIR 2020) Table 1"

    def pitch_classes(self, chord: Chord) -> List[int]:
        return chord.tones


class InKeyShare(ChordShare):
    """#1: share on the backing track's key scale (NIME 2015 key tones)."""

    name = "in_key"
    label = "In key"

    def pitch_classes(self, chord: Chord) -> List[int]:
        return self.backing.key_scale


class ClashShare(ChordShare):
    """#4: share on the current chord's avoid and dissonant tones (NIME 2015 §3.4.1)."""

    name = "clashes"
    label = "Clash notes"

    def pitch_classes(self, chord: Chord) -> List[int]:
        return chord.clashes


class VoiceLeading(Metric):
    """#5: at each chord change, the chroma share on the pitch classes of one harmonic-function class
    (guide tones or pentatonic) common to both chords, over a two-beat window centred on the change
    (NIME 2015 §3.4.2). Reports the mean or std of these values over the last `window_seconds`."""

    def __init__(self, backing: BackingTrack, tones: str = "guide", statistic: str = "mean",
                 window_seconds: float = 60.0, silence_db: float = -50.0):
        self.tones, self.statistic, self.silence_db = tones, statistic, silence_db
        self.name = f"{tones}_voice_leading" + ("_spread" if statistic == "std" else "")
        self.label = {"guide": "Guide-tone voice leading", "pentatonic": "Pentatonic voice leading"}[tones] \
            + (" spread" if statistic == "std" else "")
        self.range = (0.0, 0.3) if statistic == "std" else (0.0, 1.0)
        self.half = backing.beat_period or 0.5
        self.changes = [(t, common) for t, a, b in backing.changes()
                        if (common := sorted(set(self.classes(a)) & set(self.classes(b))))]
        self.next = None  # index of the change being collected
        self.chroma = np.zeros(12)
        self.results = TimedValues(window_seconds)

    def classes(self, chord: Chord) -> List[int]:
        return chord.guide_tones if self.tones == "guide" else chord.pentatonic

    def update(self, frame: Frame) -> None:
        if self.next is None:
            self.next = next((i for i, (t, _) in enumerate(self.changes) if t + self.half >= frame.time),
                             len(self.changes))
        while self.next < len(self.changes) and frame.time > self.changes[self.next][0] + self.half:
            t, common = self.changes[self.next]
            if self.chroma.sum() > 0:
                self.results.add(t, float(self.chroma[common].sum() / self.chroma.sum()))
            self.chroma = np.zeros(12)
            self.next += 1
        if self.next < len(self.changes) and frame.rms_db >= self.silence_db \
                and frame.time >= self.changes[self.next][0] - self.half:
            self.chroma += frame.chroma / (frame.chroma.sum() or 1.0)
        self.results.trim(frame.time)

    @property
    def value(self) -> Optional[float]:
        values = self.results.values
        if self.statistic == "std":
            return float(values.std()) if len(values) >= 2 else None
        return float(values.mean()) if len(values) else None


class BackingMatch(Metric):
    """#6: similarity exp(-KL) of the performer's chroma distribution to the backing track's, over the
    same last `window_frames` non-silent frames (KL divergence as in AMMRI, Dean et al. 2022)."""

    name = "backing_match"
    label = "Matches the backing"

    def __init__(self, backing: BackingTrack, window_frames: int, silence_db: float = -50.0,
                 epsilon: float = 0.01):
        self.backing = backing
        self.window_frames = window_frames
        self.silence_db = silence_db
        self.epsilon = epsilon
        self.pairs = deque()
        self.performer = np.zeros(12)
        self.reference = np.zeros(12)

    def update(self, frame: Frame) -> None:
        reference = self.backing.chroma_at(frame.time)
        if frame.rms_db < self.silence_db or reference is None or frame.chroma.sum() <= 0:
            return
        pair = (frame.chroma / frame.chroma.sum(), reference)
        self.pairs.append(pair)
        self.performer += pair[0]
        self.reference += pair[1]
        if len(self.pairs) > self.window_frames:
            p, q = self.pairs.popleft()
            self.performer -= p
            self.reference -= q

    @property
    def value(self) -> Optional[float]:
        if not self.pairs:
            return None
        p = np.maximum(self.performer, 0) / self.performer.sum()
        q = self.reference / self.reference.sum() + self.epsilon  # smoothed, so absent pitch classes stay finite
        q /= q.sum()
        mask = p > 0
        return float(math.exp(-(p[mask] * np.log(p[mask] / q[mask])).sum()))


class Spread(Metric):
    """Std of another metric's value, sampled every `every` seconds over the last `window_seconds`
    (NIME 2015 summarises each feature's time series with statistics such as the std)."""

    def __init__(self, base: Metric, window_seconds: float = 30.0, every: float = 0.5,
                 label: Optional[str] = None, display_max: float = 0.3):
        self.base = base
        self.name = f"{base.name}_spread"
        self.label = label or f"{base.label} spread"
        self.range = (0.0, display_max)
        self.every = every
        self.next_sample = None
        self.samples = TimedValues(window_seconds)

    def update(self, frame: Frame) -> None:
        self.base.update(frame)
        if self.next_sample is None:
            self.next_sample = frame.time + self.every
        if frame.time >= self.next_sample:
            self.next_sample += self.every
            if self.base.value is not None:
                self.samples.add(frame.time, self.base.value)
        self.samples.trim(frame.time)

    @property
    def value(self) -> Optional[float]:
        values = self.samples.values
        return float(values.std()) if len(values) >= 2 else None


# ---------------------------------------------------------------------------------------------------------
# Rhythm (onsets, and the backing track's beats)
# ---------------------------------------------------------------------------------------------------------

class OnsetMetric(Metric):
    """Base: keeps the (time, attack loudness in dB) of onsets from the last `window_seconds`, ignoring
    silent frames."""

    def __init__(self, window_seconds: float, silence_db: float = -50.0):
        self.window_seconds = window_seconds
        self.silence_db = silence_db
        self.onsets = TimedValues(window_seconds)
        self.first_time = None
        self.time = 0.0

    def update(self, frame: Frame) -> None:
        if self.first_time is None:
            self.first_time = frame.time
        self.time = frame.time
        if frame.onset and frame.rms_db >= self.silence_db:
            self.onsets.add(frame.onset_time if frame.onset_time is not None else frame.time,
                            frame.onset_db if frame.onset_db is not None else frame.rms_db)
        self.onsets.trim(frame.time)

    @property
    def times(self) -> np.ndarray:
        return np.array([t for t, _ in self.onsets.items])


class NoteDensity(OnsetMetric):
    """#7: note onsets per second over the last `window_seconds` (NIME 2015 note density)."""

    name = "note_density"
    label = "Note density (notes/s)"
    range = (0.0, 10.0)

    @property
    def value(self) -> Optional[float]:
        span = min(self.window_seconds, self.time - self.first_time) if self.first_time is not None else 0
        return len(self.onsets.items) / span if span > 0 else None


class RhythmicVariability(OnsetMetric):
    """#8: coefficient of variation (std / mean) of inter-onset intervals (AMMRI, Dean et al. 2022)."""

    name = "rhythmic_variability"
    label = "Rhythmic variability"
    range = (0.0, 1.5)

    @property
    def value(self) -> Optional[float]:
        iois = np.diff(self.times)
        return float(iois.std() / iois.mean()) if len(iois) >= 2 else None


class RhythmEntropy(OnsetMetric):
    """#13 (rhythm): normalised entropy of inter-onset intervals in `bins` log-spaced bins from 50 ms to
    2 s (AMMRI IOI entropy)."""

    name = "rhythm_entropy"
    label = "Rhythm variety"

    def __init__(self, window_seconds: float, bins: int = 12, silence_db: float = -50.0):
        super().__init__(window_seconds, silence_db)
        self.edges = np.geomspace(0.05, 2.0, bins + 1)

    @property
    def value(self) -> Optional[float]:
        iois = np.diff(self.times)
        if len(iois) < 2:
            return None
        return entropy(np.histogram(np.clip(iois, self.edges[0], self.edges[-1]), self.edges)[0])


class Dynamics(OnsetMetric):
    """#10: std of loudness (dB) at the onsets (NIME 2015 velocity; AMMRI velocity variety)."""

    name = "dynamics"
    label = "Dynamics (dB spread)"
    range = (0.0, 12.0)

    @property
    def value(self) -> Optional[float]:
        levels = self.onsets.values
        return float(levels.std()) if len(levels) >= 2 else None


class BeatMetric(OnsetMetric):
    """Base: matches onsets to the backing track's beats, one beat interval at a time. An onset marks a
    beat if it is the nearest within one 32nd note before to one 16th note after it (Cheston et al. 2024,
    §4.2.3). `evaluate` is called once each interval [beat a, beat b] can no longer change."""

    def __init__(self, backing: BackingTrack, window_seconds: float = 30.0, silence_db: float = -50.0):
        super().__init__(window_seconds, silence_db)
        self.beats = backing.beats
        self.next = None  # index of beat a of the next interval to evaluate
        self.results = TimedValues(window_seconds)

    def window(self, beat: float, period: float) -> Tuple[float, float]:
        return beat - period / 8, beat + period / 4

    def marker(self, times: np.ndarray, beat: float, period: float) -> Optional[float]:
        lo, hi = self.window(beat, period)
        near = times[(times >= lo) & (times <= hi)]
        return float(near[np.argmin(np.abs(near - beat))]) if len(near) else None

    def update(self, frame: Frame) -> None:
        super().update(frame)
        if self.next is None:
            self.next = int(np.searchsorted(self.beats, frame.time))
        while self.next + 1 < len(self.beats):
            a, b = self.beats[self.next], self.beats[self.next + 1]
            if frame.time <= self.window(b, b - a)[1]:
                break
            self.evaluate(self.times, a, b)
            self.next += 1
        self.results.trim(frame.time)

    def evaluate(self, times: np.ndarray, a: float, b: float) -> None:
        raise NotImplementedError


class Swing(BeatMetric):
    """#9: beat-upbeat ratio (long eighth / short eighth) for each beat interval with onsets marking both
    beats and exactly one onset between them; ratios outside 0.25-4 are discarded (Corcoran & Frieler
    2021; Cheston et al. 2024 §5.3). Reports 2 ** median(log2 ratio) over the last `window_seconds`."""

    name = "swing"
    label = "Swing (beat-upbeat ratio)"
    range = (0.5, 3.0)

    def evaluate(self, times: np.ndarray, a: float, b: float) -> None:
        period = b - a
        start, end = self.marker(times, a, period), self.marker(times, b, period)
        if start is None or end is None:
            return
        between = times[(times > self.window(a, period)[1]) & (times < self.window(b, period)[0])]
        if len(between) == 1:
            ratio = (between[0] - start) / (end - between[0])
            if 0.25 < ratio < 4:
                self.results.add(b, math.log2(ratio))

    @property
    def value(self) -> Optional[float]:
        values = self.results.values
        return float(2 ** np.median(values)) if len(values) else None


class TimingSpread(BeatMetric):
    """#14: std (ms) of the offsets of beat-marking onsets from the backing track's beats (timing
    steadiness; Wu et al. 2016, Gururani et al. 2018)."""

    name = "timing_spread"
    label = "Timing spread (ms)"
    range = (0.0, 60.0)

    def evaluate(self, times: np.ndarray, a: float, b: float) -> None:
        onset = self.marker(times, a, b - a)
        if onset is not None:
            self.results.add(a, 1000 * (onset - a))

    @property
    def value(self) -> Optional[float]:
        values = self.results.values
        return float(values.std()) if len(values) >= 2 else None


# ---------------------------------------------------------------------------------------------------------
# Melody (note pitches; monophonic instruments)
# ---------------------------------------------------------------------------------------------------------

class NoteMetric(Metric):
    """Base: keeps the notes (time, MIDI pitch) from the last `window_seconds`."""

    def __init__(self, window_seconds: float):
        self.notes = TimedValues(window_seconds)

    def update(self, frame: Frame) -> None:
        if frame.note is not None:
            self.add(frame.note.time, frame.note.midi)
        self.notes.trim(frame.time)

    def add(self, time: float, midi: int) -> None:
        self.notes.add(time, midi)

    @property
    def intervals(self) -> np.ndarray:
        return np.diff(self.notes.values)


class IntervalSize(NoteMetric):
    """#11: mean absolute interval (semitones) between consecutive notes (AMMRI)."""

    name = "interval_size"
    label = "Interval size (semitones)"
    range = (0.0, 12.0)

    @property
    def value(self) -> Optional[float]:
        intervals = self.intervals
        return float(np.abs(intervals).mean()) if len(intervals) else None


class RepeatedNotes(NoteMetric):
    """#12 (notes): share of notes that repeat the previous pitch (AMMRI repeat-note proportion)."""

    name = "repeated_notes"
    label = "Repeated notes"

    @property
    def value(self) -> Optional[float]:
        intervals = self.intervals
        return float((intervals == 0).mean()) if len(intervals) else None


class FragmentReuse(NoteMetric):
    """#12 (fragments): share of the recent interval n-grams (transposition-invariant) already played
    earlier in the session (BebopNet §6 n-gram overlap, with the player's own playing as the corpus)."""

    name = "fragment_reuse"
    label = "Reused fragments"

    def __init__(self, window_seconds: float, n: int = 3):
        super().__init__(window_seconds)
        self.n = n
        self.recent = deque(maxlen=n + 1)
        self.seen = Counter()
        self.reused = TimedValues(window_seconds)

    def add(self, time: float, midi: int) -> None:
        self.recent.append(midi)
        if len(self.recent) == self.n + 1:
            gram = tuple(np.diff(self.recent))
            self.reused.add(time, float(self.seen[gram] > 0))
            self.seen[gram] += 1

    def update(self, frame: Frame) -> None:
        super().update(frame)
        self.reused.trim(frame.time)

    @property
    def value(self) -> Optional[float]:
        values = self.reused.values
        return float(values.mean()) if len(values) else None


# ---------------------------------------------------------------------------------------------------------
# Variety
# ---------------------------------------------------------------------------------------------------------

class PitchClassEntropy(Metric):
    """#13 (pitch): normalised entropy (0 to 1) of the chroma summed over the last `window_frames`
    non-silent frames."""

    name = "pitch_class_entropy"
    label = "Pitch variety"

    def __init__(self, window_frames: int, silence_db: float = -50.0):
        self.window_frames = window_frames
        self.silence_db = silence_db
        self.frames = deque()
        self.total = np.zeros(12)

    def update(self, frame: Frame) -> None:
        if frame.rms_db < self.silence_db:
            return
        chroma = frame.chroma / (frame.chroma.sum() or 1.0)
        self.frames.append(chroma)
        self.total += chroma
        if len(self.frames) > self.window_frames:
            self.total -= self.frames.popleft()

    @property
    def distribution(self) -> Optional[np.ndarray]:
        s = self.total.sum()
        return self.total / s if self.frames and s > 0 else None

    @property
    def value(self) -> Optional[float]:
        p = self.distribution
        return entropy(p) if p is not None else None
