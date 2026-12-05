"""Step 2: audio -> notes with Spotify's Basic Pitch."""

from __future__ import annotations

import contextlib
import io
from dataclasses import dataclass
from functools import lru_cache

NOTE_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]


@dataclass
class Note:
    start: float  # seconds
    end: float
    pitch: int  # MIDI number, 60 = middle C
    velocity: float  # 0-1 loudness estimate

    @property
    def name(self) -> str:
        return f"{NOTE_NAMES[self.pitch % 12]}{self.pitch // 12 - 1}"


@lru_cache
def _model():
    """Basic Pitch's model, loaded once (predict() would reload it from disk on every call)."""
    from basic_pitch import ICASSP_2022_MODEL_PATH
    from basic_pitch.inference import Model

    return Model(ICASSP_2022_MODEL_PATH)


def transcribe(audio_path: str, min_note_ms: float = 80, min_hz: float = 70, max_hz: float = 1500) -> list[Note]:
    """Run Basic Pitch on a recording and return its notes, sorted by start time.

    min_hz / max_hz bound the pitch range (guitar ~80-1200 Hz) to cut spurious notes.
    """
    from basic_pitch.inference import predict

    with contextlib.redirect_stdout(io.StringIO()):  # Basic Pitch prints debug shapes
        _, _, events = predict(
            audio_path,
            _model(),
            minimum_note_length=min_note_ms,
            minimum_frequency=min_hz,
            maximum_frequency=max_hz,
        )
    notes = [Note(float(s), float(e), int(p), float(a)) for s, e, p, a, *_ in events]
    return sorted(notes, key=lambda n: n.start)
