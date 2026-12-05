"""Server side of the /session page: waveform peaks for the playback widget, and live metric sessions."""
import itertools
import threading
from functools import lru_cache
from typing import Dict, Optional

import numpy as np

from services.metrics import MetricsEngine
from services.metrics.backing import BackingTrack, analyse
from services.metrics.features import INSTRUMENT_RANGES


@lru_cache(maxsize=8)
def read_mono(path: str):
    import soundfile as sf

    audio, sr = sf.read(path, dtype="float32", always_2d=True)
    return audio.mean(axis=1), sr


@lru_cache(maxsize=8)
def backing_for(path: str) -> BackingTrack:
    return analyse(*read_mono(path))


def waveform_peaks(path: str, start: float = 0.0, end: Optional[float] = None, per_second: int = 50) -> dict:
    """Peak absolute amplitude (0 to 1, relative to the file's loudest sample) per 1/per_second s in [start, end)."""
    audio, sr = read_mono(path)
    duration = len(audio) / sr
    end = duration if end is None else min(end, duration)
    hop = sr // per_second
    a, b = int(start * per_second) * hop, int(end * per_second) * hop
    segment = audio[a:b][: (b - a) // hop * hop]
    peaks = np.abs(segment).reshape(-1, hop).max(axis=1) / (np.abs(audio).max() or 1.0)
    return {"duration": duration, "start": a / sr, "per_second": per_second,
            "peaks": np.round(peaks, 3).tolist()}


def metric_descriptions(with_backing: bool) -> list:
    """Name, label and display range of each metric a session will report."""
    engine = MetricsEngine(48000, backing=BackingTrack([], 1.0) if with_backing else None)
    return [{"name": m.name, "label": m.label, "range": list(m.range)} for m in engine.metrics]


def prepare_backing(path: str) -> None:
    """Start the chord analysis of a backing track in the background, so it is cached by the time it is needed."""
    threading.Thread(target=backing_for, args=(path,), daemon=True).start()


class MetricsSession:
    """A MetricsEngine fed with audio chunks from the browser.

    Each chunk comes with the backing-track playback position at its end. A jump in that position (a seek)
    restarts the engine at the new position, so chord lookups stay aligned with the backing track.
    """

    SEEK_TOLERANCE = 0.5  # seconds

    def __init__(self, sample_rate: int, instrument: str, backing: Optional[BackingTrack]):
        self.sample_rate = sample_rate
        self.instrument = instrument if instrument in INSTRUMENT_RANGES else "other"
        self.backing = backing
        self.lock = threading.Lock()
        self._restart(0.0)

    def _restart(self, time: float) -> None:
        self.engine = MetricsEngine(self.sample_rate, self.instrument, backing=self.backing, start_time=time)
        self.position = time

    def push(self, samples: np.ndarray, end_time: float) -> Dict[str, Optional[float]]:
        with self.lock:
            start_time = end_time - len(samples) / self.sample_rate
            if abs(start_time - self.position) > self.SEEK_TOLERANCE:
                self._restart(start_time)
            self.engine.push(samples)
            self.position = end_time
            return self.engine.values()


_sessions: Dict[str, MetricsSession] = {}
_ids = itertools.count(1)
MAX_SESSIONS = 20


def create_session(sample_rate: int, instrument: str, backing_path: Optional[str]) -> str:
    session_id = str(next(_ids))
    _sessions[session_id] = MetricsSession(sample_rate, instrument, backing_for(backing_path) if backing_path else None)
    while len(_sessions) > MAX_SESSIONS:
        _sessions.pop(next(iter(_sessions)))
    return session_id


def get_session(session_id: str) -> Optional[MetricsSession]:
    return _sessions.get(session_id)
