"""Offline backing-track analysis: chords, key, chroma and beats.

- Chords: chord-template matching on chroma per segment (Fujishima 1999). Vocabulary: seventh chords only,
  as in BebopNet (Haviv Hakimi et al. 2020, §4.1.1). Each quality has its chord tones (1-3-5-7) and its
  chord-scale (chord-scale system, as used for BebopNet's scale match).
- Key: Krumhansl-Schmuckler key finding (Krumhansl & Kessler 1982 profiles).
- Beats: dynamic-programming beat tracking on a spectral-flux onset envelope (Ellis 2007).
"""
from collections import Counter
from dataclasses import dataclass
from typing import List, Optional, Tuple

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

# Pentatonic scale of the chord (Gregorio et al. 2015 §3.4.1): major for major-3rd chords, minor for m7.
PENTATONIC = {"maj7": (0, 2, 4, 7, 9), "7": (0, 2, 4, 7, 9), "m7": (0, 3, 5, 7, 10)}

# Gregorio et al. 2015 §3.4.1: avoid tones are 3rds/7ths of the other chord qualities; dissonant tones are
# the b2 and #4 above the root. Chord tones are excluded from both.
THIRDS_AND_SEVENTHS = (3, 4, 10, 11)
DISSONANT = (1, 6)

MAJOR_SCALE = (0, 2, 4, 5, 7, 9, 11)
MINOR_SCALE = (0, 2, 3, 5, 7, 8, 10)
KK_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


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

    @property
    def guide_tones(self) -> List[int]:
        """3rd and 7th."""
        return [self.tones[1], self.tones[3]]

    @property
    def pentatonic(self) -> List[int]:
        return [(self.root + i) % 12 for i in PENTATONIC.get(self.quality, ())]

    @property
    def clashes(self) -> List[int]:
        """Avoid tones and dissonant tones."""
        intervals = set(THIRDS_AND_SEVENTHS + DISSONANT) - set(QUALITIES[self.quality][0])
        return [(self.root + i) % 12 for i in sorted(intervals)]


CHORDS = [Chord(root, q) for q in QUALITIES for root in range(12)]
TEMPLATES = np.array([np.isin(np.arange(12), c.tones).astype(float) for c in CHORDS])
TEMPLATES /= np.linalg.norm(TEMPLATES, axis=1, keepdims=True)


class BackingTrack:
    """A backing track's analysis: one chord (or None for silence) and one normalised chroma per `segment`
    seconds, beat times in seconds, and the key as (tonic pitch class, "major" | "minor")."""

    def __init__(self, chords: List[Optional[Chord]], segment: float, chroma: Optional[np.ndarray] = None,
                 beats: Optional[np.ndarray] = None, key: Optional[Tuple[int, str]] = None,
                 tracked_beats: Optional[np.ndarray] = None, downbeats: Optional[np.ndarray] = None,
                 duration: Optional[float] = None):
        self.chords = chords
        self.segment = segment
        self.chroma = np.zeros((len(chords), 12)) if chroma is None else chroma
        self.beats = np.zeros(0) if beats is None else beats
        self.key = key
        self.tracked_beats = np.zeros(0) if tracked_beats is None else tracked_beats
        self.downbeats = np.zeros(0) if downbeats is None else downbeats
        self.duration = len(chords) * segment if duration is None else duration

    def repeat_times(self, times: np.ndarray, end: float) -> np.ndarray:
        """Repeat backing timestamps through the end of the take, including the next boundary."""
        if not self.duration or not len(times):
            return np.zeros(0)
        repeated = np.concatenate([times + i * self.duration for i in range(int(end / self.duration) + 2)])
        return repeated[:np.searchsorted(repeated, end, side="right") + 1]

    def chord_at(self, time: float) -> Optional[Chord]:
        i = int(time / self.segment)
        return self.chords[i] if 0 <= i < len(self.chords) else None

    def chroma_at(self, time: float) -> Optional[np.ndarray]:
        i = int(time / self.segment)
        return self.chroma[i] if 0 <= i < len(self.chroma) and self.chroma[i].any() else None

    @property
    def key_scale(self) -> List[int]:
        if self.key is None:
            return []
        tonic, mode = self.key
        return [(tonic + i) % 12 for i in (MAJOR_SCALE if mode == "major" else MINOR_SCALE)]

    @property
    def beat_period(self) -> Optional[float]:
        return float(np.median(np.diff(self.beats))) if len(self.beats) > 1 else None

    def changes(self) -> List[Tuple[float, Chord, Chord]]:
        """Chord changes as (time, previous chord, next chord), between non-silent segments."""
        return [(i * self.segment, a, b) for i, (a, b) in enumerate(zip(self.chords, self.chords[1:]), 1)
                if a is not None and b is not None and a != b]

    def summary(self) -> str:
        """Chord changes as 'time chord' pairs."""
        out, prev = [], object()
        for i, c in enumerate(self.chords):
            if c != prev:
                out.append(f"{i * self.segment:.1f}s {c.name if c else '-'}")
                prev = c
        return ", ".join(out)


def estimate_key(chroma: np.ndarray) -> Optional[Tuple[int, str]]:
    """Key whose rotated Krumhansl-Kessler profile correlates best with the total chroma."""
    total = chroma.sum(axis=0)
    if not total.any():
        return None
    scores = [(np.corrcoef(total, np.roll(profile, tonic))[0, 1], tonic, mode)
              for mode, profile in (("major", KK_MAJOR), ("minor", KK_MINOR)) for tonic in range(12)]
    _, tonic, mode = max(scores)
    return tonic, mode


def onset_envelope(audio: np.ndarray, sample_rate: int, hop: int = 512, fft_size: int = 2048):
    """Spectral flux of the log-magnitude spectrum per hop; returns (envelope, frame times in seconds)."""
    window = np.hanning(fft_size)
    starts = np.arange(0, max(0, len(audio) - fft_size) + 1, hop)
    flux, prev = np.zeros(len(starts)), None
    for i in range(0, len(starts), 1024):
        frames = np.stack([audio[s:s + fft_size] for s in starts[i:i + 1024]])
        mag = np.log1p(100 * np.abs(np.fft.rfft(frames * window, axis=1)))
        diff = np.diff(mag, axis=0, prepend=mag[:1] if prev is None else prev[None])
        flux[i:i + len(frames)] = np.maximum(diff, 0).sum(axis=1)
        prev = mag[-1]
    return flux, (starts + fft_size / 2) / sample_rate


def estimate_tempo(envelope: np.ndarray, frame_rate: float, prior_bpm: float = 120.0) -> float:
    """Ellis 2007 §3.1: autocorrelation of the onset envelope, weighted by a log-Gaussian around the prior."""
    env = envelope - envelope.mean()
    lags = np.arange(1, int(frame_rate * 60 / 30))  # down to 30 BPM
    acf = np.array([np.dot(env[:-lag], env[lag:]) for lag in lags])
    weight = np.exp(-0.5 * np.log2(lags / (frame_rate * 60 / prior_bpm)) ** 2)  # 1 octave std
    return 60 * frame_rate / lags[int(np.argmax(acf * weight))]


def track_beats(envelope: np.ndarray, frame_rate: float, bpm: float, tightness: float = 100.0) -> np.ndarray:
    """Ellis 2007 §3.2: beat frames maximising onset strength plus a penalty, -tightness * log(gap /
    period)^2, for gaps that differ from the beat period."""
    period = 60 * frame_rate / bpm
    env = envelope / (envelope.std() or 1.0)
    gaps = np.arange(max(1, int(round(period / 2))), int(round(2 * period)) + 1)
    penalty = -tightness * np.log(gaps / period) ** 2
    score, previous = env.copy(), np.full(len(env), -1)
    for t in range(gaps[0], len(env)):
        valid = gaps <= t
        candidates = score[t - gaps[valid]] + penalty[valid]
        best = int(np.argmax(candidates))
        if candidates[best] > 0:
            score[t] += candidates[best]
            previous[t] = t - gaps[valid][best]
    tail = max(0, len(env) - int(round(period)))
    beats = [tail + int(np.argmax(score[tail:]))]
    while previous[beats[-1]] >= 0:
        beats.append(previous[beats[-1]])
    return np.array(beats[::-1])


def analyse(audio: np.ndarray, sample_rate: int, segment: float = 0.5, smooth: int = 1,
            silence_db: float = -50.0, frame_size: int = 8192, hop: int = 2048,
            bpm: Optional[float] = None) -> BackingTrack:
    """Labels each `segment` of mono audio with the best-matching chord template (cosine similarity of
    summed chroma), then takes the most common label over ±`smooth` segments. Also estimates the key and
    the beats (`bpm`, if known, sets the beat period)."""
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
    norms = chroma.sum(axis=1, keepdims=True)
    envelope, times = onset_envelope(audio, sample_rate)
    frame_rate = 1 / (times[1] - times[0]) if len(times) > 1 else 1.0
    beats = (times[track_beats(envelope, frame_rate, bpm or estimate_tempo(envelope, frame_rate))]
             if len(envelope) > 2 * frame_rate else np.zeros(0))
    return BackingTrack(chords, segment, chroma / np.where(norms > 0, norms, 1.0), beats,
                        estimate_key(chroma))


def load(path: str, **kwargs) -> BackingTrack:
    import soundfile as sf

    audio, sr = sf.read(path, dtype="float32", always_2d=True)
    return analyse(audio.mean(axis=1), sr, **kwargs)
