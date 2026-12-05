"""Offline backing-track analysis: chord per segment, by chord-template matching on chroma (Fujishima 1999).

Chord vocabulary: seventh chords only, as in BebopNet (Haviv Hakimi et al. 2020, §4.1.1). Each quality has
its chord tones (1-3-5-7) and its chord-scale (chord-scale system, as used for BebopNet's scale match).
"""
from collections import Counter
from dataclasses import dataclass
from typing import List, Optional

import numpy as np

from services.metrics.features import FeatureExtractor, FrameBuffer

PITCH_CLASSES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

# quality: (chord tones, chord-scale), as semitones above the root
QUALITIES = {
    "maj7": ((0, 4, 7, 11), (0, 2, 4, 5, 7, 9, 11)),      # ionian
    "m7": ((0, 3, 7, 10), (0, 2, 3, 5, 7, 9, 10)),        # dorian
    "7": ((0, 4, 7, 10), (0, 2, 4, 5, 7, 9, 10)),         # mixolydian
    "m7b5": ((0, 3, 6, 10), (0, 1, 3, 5, 6, 8, 10)),      # locrian
    "dim7": ((0, 3, 6, 9), (0, 2, 3, 5, 6, 8, 9, 11)),    # whole-half diminished
}


@dataclass(frozen=True)
class Chord:
    root: int
    quality: str

    @property
    def name(self) -> str:
        return PITCH_CLASSES[self.root] + self.quality

    @property
    def tones(self) -> List[int]:
        return [(self.root + i) % 12 for i in QUALITIES[self.quality][0]]

    @property
    def scale(self) -> List[int]:
        return [(self.root + i) % 12 for i in QUALITIES[self.quality][1]]


CHORDS = [Chord(root, q) for q in QUALITIES for root in range(12)]
TEMPLATES = np.array([np.isin(np.arange(12), c.tones).astype(float) for c in CHORDS])
TEMPLATES /= np.linalg.norm(TEMPLATES, axis=1, keepdims=True)


class BackingTrack:
    """Chord sequence of a backing track: one chord (or None for silence) per `segment` seconds."""

    def __init__(self, chords: List[Optional[Chord]], segment: float):
        self.chords = chords
        self.segment = segment

    def chord_at(self, time: float) -> Optional[Chord]:
        i = int(time / self.segment)
        return self.chords[i] if 0 <= i < len(self.chords) else None

    def summary(self) -> str:
        """Chord changes as 'time chord' pairs."""
        out, prev = [], object()
        for i, c in enumerate(self.chords):
            if c != prev:
                out.append(f"{i * self.segment:.1f}s {c.name if c else '-'}")
                prev = c
        return ", ".join(out)


def analyse(audio: np.ndarray, sample_rate: int, segment: float = 0.5, smooth: int = 1,
            silence_db: float = -50.0, frame_size: int = 8192, hop: int = 2048) -> BackingTrack:
    """Labels each `segment` of mono audio with the best-matching chord template (cosine similarity of
    summed chroma), then takes the most common label over ±`smooth` segments."""
    extract = FeatureExtractor(sample_rate, frame_size, fmin=40, fmax=2000, exponent=1)
    n_segments = int(np.ceil(len(audio) / sample_rate / segment))
    chroma = np.zeros((n_segments, 12))
    for frame, centre in FrameBuffer(frame_size, hop).push(audio):
        f = extract(frame, centre / sample_rate)
        if f.rms_db >= silence_db and f.chroma.sum() > 0:
            chroma[min(int(f.time / segment), n_segments - 1)] += f.chroma / f.chroma.sum()

    raw = []
    for c in chroma:
        norm = np.linalg.norm(c)
        raw.append(CHORDS[int(np.argmax(TEMPLATES @ (c / norm)))] if norm > 0 else None)

    chords = []
    for i in range(n_segments):
        votes = Counter(raw[max(0, i - smooth): i + smooth + 1])
        best, count = votes.most_common(1)[0]
        chords.append(raw[i] if votes[raw[i]] == count else best)
    return BackingTrack(chords, segment)


def load(path: str, **kwargs) -> BackingTrack:
    import soundfile as sf

    audio, sr = sf.read(path, dtype="float32", always_2d=True)
    return analyse(audio.mean(axis=1), sr, **kwargs)
