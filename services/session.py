"""Server side of the /session page: waveform peaks for the playback widget, and live metric sessions."""
import itertools
import threading
from functools import lru_cache
from typing import Dict, Optional, Sequence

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


# harmony.py's chord labels (madmom) -> backing.py's qualities. A plain triad is read as its diatonic seventh chord
# (major -> maj7) so it has guide tones; "N" (no chord) stays None.
_QUALITY = {"": "maj7", "maj7": "maj7", "7": "7", "m": "m7", "m7": "m7", "m7b5": "m7b5"}


def chord_of(label: str):
    from services.harmony import MADMOM_ROOTS
    from services.metrics.backing import Chord

    if label == "N":
        return None
    root = label[:2] if label[1:2] in ("b", "#") else label[:1]
    return Chord(MADMOM_ROOTS[root], _QUALITY[label[len(root):]])


def backing_with_chords(path: str, found: Optional[list[dict]] = None, *,
                        madmom_chords: bool = True, beat_info: Optional[dict] = None) -> BackingTrack:
    """Build the backing grid with optional madmom chord labels, beat times and bar lines."""
    from services import harmony

    b = backing_for(path)
    if found is None and madmom_chords and harmony.available()["chords"]:
        found = harmony.analyse(path)["chords"]
    chords = b.chords
    if found:
        mids = (np.arange(len(b.chords)) + 0.5) * b.segment
        chords = [next((chord_of(c["label"]) for c in found if c["start"] <= t < c["end"]), None) for t in mids]
    audio, sample_rate = read_mono(path)
    duration = len(audio) / sample_rate
    marks = [m for m in (beat_info or {}).get("beats", []) if 0 <= m["time"] < duration]
    return BackingTrack(chords, b.segment, b.chroma, beats=b.beats, key=b.key, duration=duration,
                        tracked_beats=np.unique([m["time"] for m in marks]),
                        downbeats=np.unique([m["time"] for m in marks if m["beat"] == 1]))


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


def metric_descriptions(names: Optional[Sequence[str]] = None, with_backing: bool = True,
                        instrument: str = "other") -> list:
    """Name, label and display range of each metric a session will report (all available, or `names`)."""
    placeholder = BackingTrack([], 1.0, beats=np.zeros(0), key=(0, "major")) if with_backing else None
    instrument = instrument if instrument in INSTRUMENT_RANGES else "other"
    engine = MetricsEngine(48000, instrument, backing=placeholder, metrics=names)
    return [{"name": m.name, "label": m.label, "range": list(m.range),
             "expertRange": list(m.expert_range) if m.expert_range else None,
             "expertSource": m.expert_source} for m in engine.metrics]


def prepare_backing(path: str) -> None:
    """Start the chord analysis of a backing track in the background, so it is cached by the time it is needed."""
    threading.Thread(target=backing_for, args=(path,), daemon=True).start()


class MetricsSession:
    """A MetricsEngine fed with audio chunks from the browser.

    Each chunk comes with the backing-track playback position at its end. A jump in that position (a seek)
    restarts the engine at the new position, so chord lookups stay aligned with the backing track.
    """

    SEEK_TOLERANCE = 0.5  # seconds

    def __init__(self, sample_rate: int, instrument: str, backing: Optional[BackingTrack],
                 metrics: Optional[Sequence[str]] = None):
        self.sample_rate = sample_rate
        self.metrics = metrics
        self.instrument = instrument if instrument in INSTRUMENT_RANGES else "other"
        self.backing = backing
        self.lock = threading.Lock()
        self._restart(0.0)

    def _restart(self, time: float) -> None:
        self.engine = MetricsEngine(self.sample_rate, self.instrument, backing=self.backing, start_time=time,
                                    metrics=self.metrics)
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


def create_session(sample_rate: int, instrument: str, backing_path: Optional[str],
                   metrics: Optional[Sequence[str]] = None) -> str:
    session_id = str(next(_ids))
    backing = backing_for(backing_path) if backing_path else None
    _sessions[session_id] = MetricsSession(sample_rate, instrument, backing, metrics)
    while len(_sessions) > MAX_SESSIONS:
        _sessions.pop(next(iter(_sessions)))
    return session_id


def get_session(session_id: str) -> Optional[MetricsSession]:
    return _sessions.get(session_id)
