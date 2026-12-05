"""Improvisation metrics, each updated one Frame at a time over a rolling window (see METRICS.md)."""
import math
from collections import deque
from typing import List, Optional, Tuple

import numpy as np

from services.metrics.backing import BackingTrack, Chord
from services.metrics.features import Frame


class Metric:
    name = "metric"
    label = "Metric"
    range: Tuple[float, float] = (0.0, 1.0)  # expected range, for display

    def update(self, frame: Frame) -> None:
        raise NotImplementedError

    @property
    def value(self) -> Optional[float]:
        raise NotImplementedError


class PitchClassEntropy(Metric):
    """Normalised entropy (0 to 1) of the chroma summed over the last `window_frames` non-silent frames."""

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
        if p is None:
            return None
        p = p[p > 0]
        return float(-(p * np.log(p)).sum() / math.log(12))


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
    """METRICS.md #2: share on the current chord's chord-scale (BebopNet scale match; NIME 2015 diatonic)."""

    name = "chord_fit"
    label = "Fits the chord"

    def pitch_classes(self, chord: Chord) -> List[int]:
        return chord.scale


class ChordToneShare(ChordShare):
    """METRICS.md #3: share on the current chord's tones 1-3-5-7 (BebopNet chord match; NIME 2015 chord tones)."""

    name = "chord_tones"
    label = "Chord tones"

    def pitch_classes(self, chord: Chord) -> List[int]:
        return chord.tones


class NoteDensity(Metric):
    """METRICS.md #7: note onsets per second over the last `window_seconds` (NIME 2015 note density)."""

    name = "note_density"
    label = "Note density (notes/s)"
    range = (0.0, 10.0)

    def __init__(self, window_seconds: float, silence_db: float = -50.0):
        self.window_seconds = window_seconds
        self.silence_db = silence_db
        self.onsets = deque()
        self.first_time = None
        self.time = 0.0

    def update(self, frame: Frame) -> None:
        if self.first_time is None:
            self.first_time = frame.time
        self.time = frame.time
        if frame.onset and frame.rms_db >= self.silence_db:
            self.onsets.append(frame.time)
        while self.onsets and self.onsets[0] < frame.time - self.window_seconds:
            self.onsets.popleft()

    @property
    def value(self) -> Optional[float]:
        span = min(self.window_seconds, self.time - self.first_time) if self.first_time is not None else 0
        return len(self.onsets) / span if span > 0 else None
