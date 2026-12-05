"""Feeds audio blocks through feature extraction into the metrics."""
from typing import Dict, List, Optional

import numpy as np

from services.metrics.backing import BackingTrack
from services.metrics.features import INSTRUMENT_RANGES, FeatureExtractor, FrameBuffer, OnsetDetector
from services.metrics.metrics import (ChordFit, ChordToneShare, Metric, NoteDensity,
                                      PitchClassEntropy)


class MetricsEngine:
    """Chord-relative metrics are included only when a `backing` track analysis is given."""

    def __init__(self, sample_rate: int, instrument: str = "other", window_seconds: float = 4.0,
                 backing: Optional[BackingTrack] = None, start_time: float = 0.0,
                 frame_size: int = 8192, hop: int = 512):
        fmin, fmax = INSTRUMENT_RANGES[instrument]
        self.sample_rate = sample_rate
        self.hop_seconds = hop / sample_rate
        self.frames = FrameBuffer(frame_size, hop)
        self.frames.start = round(start_time * sample_rate)  # the first sample pushed is at start_time
        self.extract = FeatureExtractor(sample_rate, frame_size, fmin, fmax)
        self.onsets = OnsetDetector(sample_rate, hop)
        self.backing = backing

        window_frames = max(1, round(window_seconds / self.hop_seconds))
        self.metrics: List[Metric] = [PitchClassEntropy(window_frames), NoteDensity(window_seconds)]
        if backing is not None:
            self.metrics += [ChordFit(backing, window_frames), ChordToneShare(backing, window_frames)]
        self.time = start_time

    def push(self, block: np.ndarray) -> None:
        """Feed mono float audio in [-1, 1], any length."""
        for frame, centre in self.frames.push(block):
            self.time = centre / self.sample_rate
            features = self.extract(frame, self.time)
            features.onset = self.onsets(frame, self.time, self.hop_seconds)
            for m in self.metrics:
                m.update(features)

    def values(self) -> Dict[str, Optional[float]]:
        return {m.name: m.value for m in self.metrics}
