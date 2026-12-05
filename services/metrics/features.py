"""Per-frame audio features shared by all metrics."""
import math
from collections import deque
from dataclasses import dataclass

import numpy as np

# Approximate fundamental-frequency range (Hz) of each instrument.
INSTRUMENT_RANGES = {
    "voice": (80, 1100),
    "guitar": (80, 1400),
    "bass": (40, 400),
    "piano": (27.5, 4200),
    "keys": (27.5, 4200),
    "violin": (196, 3500),
    "flute": (260, 2100),
    "sax": (100, 900),
    "trumpet": (165, 1000),
    "other": (55, 2000),
}


@dataclass
class Frame:
    time: float          # seconds, centre of the frame
    rms_db: float        # loudness in dBFS
    chroma: np.ndarray   # (12,) energy per pitch class, C..B
    onset: bool = False  # a note onset was detected at this frame


class FrameBuffer:
    """Collects audio blocks of any size and yields frames of `frame_size` samples every `hop` samples."""

    def __init__(self, frame_size: int, hop: int):
        self.frame_size = frame_size
        self.hop = hop
        self.buffer = np.zeros(0, dtype=np.float32)
        self.start = 0  # sample index of buffer[0]

    def push(self, block: np.ndarray):
        self.buffer = np.concatenate([self.buffer, block.astype(np.float32)])
        while len(self.buffer) >= self.frame_size:
            yield self.buffer[: self.frame_size], self.start + self.frame_size / 2
            self.buffer = self.buffer[self.hop:]
            self.start += self.hop


class FeatureExtractor:
    """Computes loudness and an STFT chroma (FFT bin magnitude**exponent summed per pitch class, within
    [fmin, fmax]; exponent 2 = power)."""

    def __init__(self, sample_rate: int, frame_size: int, fmin: float, fmax: float, exponent: float = 2):
        self.exponent = exponent
        self.window = np.hanning(frame_size).astype(np.float32)
        freqs = np.fft.rfftfreq(frame_size, d=1.0 / sample_rate)
        self.mask = (freqs >= fmin) & (freqs <= min(fmax, sample_rate / 2))
        midi = 69 + 12 * np.log2(freqs[self.mask] / 440.0)
        self.pitch_class = np.mod(np.round(midi).astype(int), 12)

    def __call__(self, frame: np.ndarray, time: float) -> Frame:
        rms = float(np.sqrt(np.mean(frame ** 2)))
        spectrum = np.abs(np.fft.rfft(frame * self.window)) ** self.exponent
        return Frame(
            time=time,
            rms_db=20 * math.log10(rms) if rms > 0 else -math.inf,
            chroma=np.bincount(self.pitch_class, weights=spectrum[self.mask], minlength=12),
        )


class OnsetDetector:
    """Spectral-flux onset detection (Bello et al. 2005; Dixon 2006).

    Flux is the summed positive change in log magnitude spectrum between consecutive frames. A frame is
    an onset if its flux is a local maximum (one frame of look-ahead), exceeds `threshold` x the median
    flux of the last `median_seconds` plus `delta` x the peak flux of the last `peak_seconds`, and is
    at least `min_gap` seconds after the previous onset.
    """

    def __init__(self, sample_rate: int, hop: int, fft_size: int = 2048, threshold: float = 1.5,
                 median_seconds: float = 0.5, delta: float = 0.1, peak_seconds: float = 2.0,
                 min_gap: float = 0.05):
        self.fft_size = fft_size
        self.window = np.hanning(fft_size).astype(np.float32)
        self.threshold = threshold
        self.delta = delta
        self.min_gap = min_gap
        self.history = deque(maxlen=max(3, round(median_seconds * sample_rate / hop)))
        self.peaks = deque(maxlen=max(3, round(peak_seconds * sample_rate / hop)))
        self.prev_mag = None
        self.prev_flux = [0.0, 0.0]  # flux at t-2, t-1
        self.last_onset = -math.inf

    def __call__(self, samples: np.ndarray, time: float, hop_seconds: float) -> bool:
        """Takes the newest samples of the frame; returns True if the *previous* frame was an onset."""
        mag = np.log1p(100 * np.abs(np.fft.rfft(samples[-self.fft_size:] * self.window)))
        flux = 0.0 if self.prev_mag is None else float(np.maximum(mag - self.prev_mag, 0).sum())
        self.prev_mag = mag

        before, candidate = self.prev_flux
        self.prev_flux = [candidate, flux]
        floor = (self.threshold * float(np.median(self.history)) + self.delta * max(self.peaks)
                 if self.history else math.inf)
        self.history.append(flux)
        self.peaks.append(flux)

        candidate_time = time - hop_seconds
        if candidate > before and candidate >= flux and candidate > floor \
                and candidate_time - self.last_onset >= self.min_gap:
            self.last_onset = candidate_time
            return True
        return False
