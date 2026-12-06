"""Step 1: the take as recorded -> the audio the analysis listens to.

- Stem separation (stems.py, if on in the site menu): keeps the player's instrument, drops the backing that leaks in.
- Call and response: where the machine's calls are in the take. The models hear the whole take (calls included, for
  context); the notes that start in a call are then left out of the analysis (analyse.py), so only the player's
  answers (and anything else, such as a transition) are measured. The calls come from the backing loop (loop.json,
  in backing time); the take starts with the backing and the backing loops, so a call at [s, e) of the loop is at
  [k*L + s, k*L + e) in the take.
"""

from __future__ import annotations

import math
import os
import tempfile

ANTICIPATE = 0.1  # s before a call ends that already count as the player's: an answer may start a little early


def call_regions(calls: list[tuple[float, float]], loop_length: float | None, duration: float) -> list[list[float]]:
    """The calls' times in the take ([start, end] in seconds), pass after pass of the loop."""
    if not calls or not loop_length:
        return []
    out = []
    for k in range(math.ceil(duration / loop_length)):
        for s, e in calls:
            a, b = k * loop_length + s, min(k * loop_length + e - ANTICIPATE, duration)
            if b > a:
                out.append([round(a, 3), round(b, 3)])
    return out


def prepare_take(audio_path: str, instrument: str | None = None, separate: bool = False,
                 calls: list[tuple[float, float]] | None = None, loop_length: float | None = None) -> tuple[str, dict]:
    """(path to analyse, what was done). The path is a new temporary WAV holding the separated stem (the caller
    deletes it), else audio_path. What was done: {"stem": the stem kept or None, "skipped": the calls' [start, end]
    in the take, whose notes are left out, "notes": [why stem separation was skipped]}."""
    import soundfile as sf

    info: dict = {"stem": None, "skipped": [], "notes": []}
    if calls:
        info["skipped"] = call_regions(calls, loop_length, sf.info(audio_path).duration)
    if not separate:
        return audio_path, info
    y, sr = sf.read(audio_path, dtype="float32", always_2d=True)
    from . import stems

    try:
        y, info["stem"] = stems.separate(y.mean(axis=1), sr, instrument)
    except stems.StemsUnavailable as e:
        info["notes"].append(f"stem separation unavailable ({e}); analysed the take as recorded")
    if info["stem"] is None:
        return audio_path, info
    fd, path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    sf.write(path, y, sr)
    return path, info
