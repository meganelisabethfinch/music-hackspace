"""The take, processed while it is played: /session streams the mic to the server, which separates and transcribes it
10 s at a time, so that after Finish only the last few seconds are left to do.

    take = live_take.create(48000, "guitar", separate=True)   # POST /api/live-takes
    take.push(samples_int16)                                  # POST /api/live-takes/<id>/audio, every few seconds
    path = take.finish(TAKES_DIR)                             # Finish: the take as a WAV (the one /complete analyses)
    stem, heard, stem_name, notes = take.complete()           # /api/analyse: the tail, then everything put together

Segments are SEGMENT s long, a multiple of MuScriptor's 5 s chunks, so its chunks fall where they would on the whole
take; Demucs gets CONTEXT s of audio either side of each segment, cut off afterwards. A note held across a segment
boundary comes out as two, which are joined again (join_across). Takes are kept in memory for KEEP s.
"""

from __future__ import annotations

import logging
import os
import tempfile
import threading
import time
import uuid
from contextvars import Context

import numpy as np

from services.accelerator import request_priority

from .notes import Note

SEGMENT = 10.0   # s, a multiple of MuScriptor's 5 s chunks (shorter: starts sooner, but Demucs hears more context)
CONTEXT = 2.0    # s of audio either side of a segment that Demucs hears
KEEP = 3600.0    # s a take is kept after it was last touched
JOIN = 0.03      # s: a note ending and the same note starting this close to a segment boundary are one note

log = logging.getLogger(__name__)
_takes: dict[str, "LiveTake"] = {}
_registry_lock = threading.Lock()


class LiveTake:
    def __init__(self, sample_rate: int, instrument: str | None, separate: bool, transcribe: bool = True):
        self.id = uuid.uuid4().hex
        self.sr, self.instrument, self.separate = int(sample_rate), instrument, separate
        self.requested_separate = separate  # self.separate goes off if Demucs turns out to be unavailable
        self.transcribe = transcribe        # off: the audio is only kept (for the take), not processed
        self.chunks: list[np.ndarray] = []  # int16, as received
        self.length = 0                     # samples received
        self.next_seq = 0
        self.done = 0                       # samples processed (a whole number of segments)
        self.stems: list[np.ndarray] = []   # the processed audio (the stem, or the take), segment by segment
        self.heard: list[tuple[str, Note]] = []
        self.stem_name: str | None = None
        self.notes: list[str] = []
        self.failed = False                 # MuScriptor couldn't run: the analysis does it all the usual way
        self.touched = time.time()
        self.lock = threading.Lock()        # one segment at a time
        self.data_lock = threading.Lock()   # the received audio
        self.worker: threading.Thread | None = None

    # ---- receiving ----------------------------------------------------------------------------------------

    def push(self, samples: np.ndarray, seq: int) -> bool:
        """Append the next chunk (False if it isn't the one expected: a resend or a gap)."""
        with self.data_lock:
            if seq != self.next_seq:
                return False
            self.chunks.append(samples.astype(np.int16, copy=False))
            self.length += len(samples)
            self.next_seq += 1
        self.touched = time.time()
        if self.transcribe and self.length - self.done >= (SEGMENT + CONTEXT) * self.sr and not self._busy():
            context = Context()
            context.run(request_priority.set, request_priority.get())
            self.worker = threading.Thread(target=context.run, args=(self._catch_up,), daemon=True)
            self.worker.start()
        return True

    def audio(self) -> np.ndarray:
        with self.data_lock:
            if len(self.chunks) > 1:
                self.chunks = [np.concatenate(self.chunks)]
            return self.chunks[0] if self.chunks else np.zeros(0, np.int16)

    def finish(self, folder) -> str:
        """Write the take as a 16-bit WAV in `folder`; returns its path."""
        import soundfile as sf

        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{self.id}.wav")
        sf.write(path, self.audio(), self.sr, subtype="PCM_16")
        return path

    # ---- processing ---------------------------------------------------------------------------------------

    def _busy(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    def _catch_up(self) -> None:
        """Process every whole segment that has its context after it."""
        seg, ctx = int(SEGMENT * self.sr), int(CONTEXT * self.sr)
        while not self.failed and self.length - self.done >= seg + ctx:
            self._process(self.done, self.done + seg)

    def _process(self, a: int, b: int) -> None:
        from . import lead, stems

        with self.lock:
            if a != self.done:  # done meanwhile
                return
            y = self.audio().astype(np.float32) / 32768
            ctx = int(CONTEXT * self.sr)
            part = y[a:b]
            if self.separate:
                lo, hi = max(0, a - ctx), min(len(y), b + ctx)
                try:
                    stem, self.stem_name = stems.separate(y[lo:hi], self.sr, self.instrument)
                    part = stem[a - lo:a - lo + (b - a)]
                except stems.StemsUnavailable as e:
                    self.separate = False
                    self.notes.append(f"stem separation unavailable ({e}); analysed the take as recorded")
            fd, path = tempfile.mkstemp(suffix=".wav")
            os.close(fd)
            try:
                import soundfile as sf

                sf.write(path, part, self.sr)
                groups = lead.conditioning(self.instrument, self.stem_name is not None)
                start = a / self.sr
                heard = lead.transcribe_all(path, groups)
                self.heard += [(g, Note(n.start + start, n.end + start, n.pitch, n.velocity)) for g, n in heard]
            except lead.LeadUnavailable:
                self.failed = True
                return
            except Exception:
                log.exception("live take %s: processing %.1f-%.1f s failed", self.id, a / self.sr, b / self.sr)
                self.failed = True
                return
            finally:
                os.unlink(path)
            self.stems.append(part.astype(np.float32))
            self.done = b

    def complete(self) -> tuple[np.ndarray, list[tuple[str, Note]], str | None, list[str]]:
        """Process what is left and put it all together: (the processed audio as float32, every note heard with its
        instrument group, the stem kept or None, notes). Raises RuntimeError if the take couldn't be processed."""
        if self.worker is not None:
            self.worker.join()
        if not self.failed and self.done < self.length:
            self._process(self.done, self.length)
        if self.failed:
            raise RuntimeError("the take couldn't be processed while it was played")
        boundaries = [i * SEGMENT for i in range(1, len(self.stems))]
        heard = join_across(sorted(self.heard, key=lambda p: p[1].start), boundaries)
        audio = np.concatenate(self.stems) if self.stems else np.zeros(0, np.float32)
        return audio, heard, self.stem_name, list(self.notes)


def join_across(heard: list[tuple[str, Note]], boundaries: list[float]) -> list[tuple[str, Note]]:
    """Join each note cut at a segment boundary (it ends there, and the same note starts there again) back into one."""
    out = list(heard)
    for t in boundaries:
        used: set[int] = set()
        for i, (g, n) in enumerate(out):
            if i in used or abs(n.end - t) > JOIN:
                continue
            for j, (h, m) in enumerate(out):
                if j != i and j not in used and h == g and m.pitch == n.pitch and abs(m.start - t) <= JOIN:
                    out[i] = (g, Note(n.start, m.end, n.pitch, n.velocity))
                    used.add(j)
                    break
        out = [p for k, p in enumerate(out) if k not in used]
    return out


def create(sample_rate: int, instrument: str | None, separate: bool, transcribe: bool = True) -> LiveTake:
    now = time.time()
    with _registry_lock:
        for k in [k for k, t in _takes.items() if now - t.touched > KEEP]:
            del _takes[k]
        take = LiveTake(sample_rate, instrument, separate, transcribe)
        _takes[take.id] = take
    return take


def get(take_id: str | None) -> LiveTake | None:
    return _takes.get(take_id or "")
