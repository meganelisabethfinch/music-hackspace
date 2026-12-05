"""Feeds audio blocks through feature extraction into the metrics."""
from typing import Dict, List, Optional, Sequence

import numpy as np

from services.metrics.backing import BackingTrack
from services.metrics.features import (INSTRUMENT_RANGES, FeatureExtractor, FrameBuffer, NoteTracker,
                                       OnsetDetector, PitchTracker)
from services.metrics.metrics import (BackingMatch, ChordFit, ChordToneShare, ClashShare, Dynamics,
                                      FragmentReuse, InKeyShare, IntervalSize, Metric, NoteDensity,
                                      PitchClassEntropy, RepeatedNotes, RhythmEntropy, RhythmicVariability,
                                      Spread, Swing, TimingSpread, VoiceLeading)


class MetricsEngine:
    """Runs every metric the inputs allow, in METRICS.md's order of evidence: chord, key and beat metrics
    need a `backing` track analysis; melody metrics need pitch tracking (`track_pitch`; by default on for
    all but polyphonic instruments). `metrics` selects metrics by name."""

    POLYPHONIC = ("piano", "keys")

    def __init__(self, sample_rate: int, instrument: str = "other", window_seconds: float = 4.0,
                 backing: Optional[BackingTrack] = None, start_time: float = 0.0,
                 metrics: Optional[Sequence[str]] = None, track_pitch: Optional[bool] = None,
                 long_window_seconds: float = 30.0, frame_size: int = 8192, hop: int = 512):
        fmin, fmax = INSTRUMENT_RANGES[instrument]
        if track_pitch is None:
            track_pitch = instrument not in self.POLYPHONIC
        self.sample_rate = sample_rate
        self.frame_size = frame_size
        self.hop_seconds = hop / sample_rate
        self.frames = FrameBuffer(frame_size, hop)
        self.frames.start = round(start_time * sample_rate)  # the first sample pushed is at start_time
        self.extract = FeatureExtractor(sample_rate, frame_size, fmin, fmax)
        self.onsets = OnsetDetector(sample_rate, hop)
        self.pitch = PitchTracker(sample_rate, fmin, fmax) if track_pitch else None
        self.notes = NoteTracker()
        self.backing = backing
        self.time = start_time

        w, long = window_seconds, long_window_seconds
        frames = max(1, round(w / self.hop_seconds))
        candidates: List[Metric] = []
        if backing is not None:
            candidates += [
                Swing(backing, long),
                VoiceLeading(backing, "guide", "mean", 2 * long),
                VoiceLeading(backing, "pentatonic", "std", 2 * long),
                Spread(ChordToneShare(backing, frames), long, label="Chord-tone spread"),
                ChordFit(backing, frames),
            ]
        candidates += [NoteDensity(w)]
        if backing is not None:
            candidates += [TimingSpread(backing, long)]
        candidates += [Dynamics(w)]
        if backing is not None:
            candidates += [ChordToneShare(backing, frames), InKeyShare(backing, frames),
                           ClashShare(backing, frames), BackingMatch(backing, frames)]
        candidates += [RhythmicVariability(w), PitchClassEntropy(frames), RhythmEntropy(w)]
        if track_pitch:
            candidates += [IntervalSize(w), RepeatedNotes(w), FragmentReuse(long)]

        if metrics is not None:
            by_name = {m.name: m for m in candidates}
            candidates = [by_name[n] for n in metrics if n in by_name]
        self.metrics = candidates

    def push(self, block: np.ndarray) -> None:
        """Feed mono float audio in [-1, 1], any length."""
        for frame, centre in self.frames.push(block):
            self.time = centre / self.sample_rate
            end = self.time + self.frame_size / 2 / self.sample_rate  # onsets and pitch use the newest samples
            features = self.extract(frame, self.time)
            features.onset = self.onsets(frame, self.time, self.hop_seconds)
            if features.onset:
                attack = frame[-self.onsets.fft_size:]
                features.onset_time = end - self.onsets.fft_size / 2 / self.sample_rate - self.hop_seconds
                features.onset_db = 10 * np.log10(max(float(np.mean(attack ** 2)), 1e-12))
            if self.pitch is not None:
                f0 = self.pitch(frame) if features.rms_db >= -50 else None
                features.note = self.notes(end - self.pitch.size / 2 / self.sample_rate,
                                           features.onset_time, f0)
            for m in self.metrics:
                m.update(features)

    def values(self) -> Dict[str, Optional[float]]:
        return {m.name: m.value for m in self.metrics}
