import re
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from services.loops import generate  # noqa: E402
from services.loops.checks import scale_pitch_classes  # noqa: E402
from services.loops.types import Key  # noqa: E402

SR = 8000
_KEY_IN_PROMPT = re.compile(r"\b([A-G][b#]?) (major|minor)\b")
_BPM_IN_PROMPT = re.compile(r"(\d+(?:\.\d+)?) BPM")


def tones(pitch_classes, seconds, sr=SR, amp=0.3):
    """A chord of sines, one per pitch class (octave 4), [2, samples]."""
    t = np.arange(int(round(seconds * sr))) / sr
    y = sum(np.sin(2 * np.pi * 440 * 2 ** ((pc - 9) / 12) * t) for pc in pitch_classes) * amp / len(pitch_classes)
    return np.stack([y, y]).astype(np.float32)


def in_key(key: Key, seconds):
    return tones(scale_pitch_classes(key)[0:5:2], seconds)  # tonic triad: 1st, 3rd, 5th degrees


def off_key(key: Key, seconds):
    out = sorted(set(range(12)) - set(scale_pitch_classes(key)))
    return tones(out, seconds)


class FakeBackend:
    """Deterministic audio, no model. Plays notes of the key named in the prompt. A solo prompt (`TrackType: Instrument`)
    gets one note per beat, each starting `note_offset` seconds after the beat. `off_key_takes` makes the first N solo
    takes off key (to test retries). `fail_on` is "text_to_audio", "solo" (only the call take) or "inpaint". Inpaint adds
    quiet noise everywhere (like the model re-playing the whole clip), so keeping the untouched audio exact is tested."""

    def __init__(self, name="local", max_regions=None, fail_on=None, off_key_takes=0, off_key_backings=0,
                 fading_backings=0, note_offset=0.0, off_tempo_backings=0, off_tempo_takes=0):
        self.name, self.max_regions, self.sample_rate = name, max_regions, SR
        self.fail_on, self.note_offset = fail_on, note_offset
        self.off_tempo_backings, self.off_tempo_takes = off_tempo_backings, off_tempo_takes  # first N play 7% too fast
        self.off_key_takes, self.off_key_backings = off_key_takes, off_key_backings
        self.fading_backings = fading_backings  # first N backings go silent over their last 2.5 s
        self.calls = []

    @staticmethod
    def _key(prompt):
        m = _KEY_IN_PROMPT.search(prompt)
        return Key.parse(f"{m.group(1)} {m.group(2)}" if m else "C major")  # no prompt (live transitions)

    def _phrase(self, prompt, seconds):
        if self.off_key_takes > 0:
            self.off_key_takes -= 1
            return off_key(self._key(prompt), seconds)
        return in_key(self._key(prompt), seconds)

    @staticmethod
    def _beat(prompt, fast):
        m = _BPM_IN_PROMPT.search(prompt)
        return 60 / (float(m.group(1)) * (1.07 if fast else 1)) if m else 0.6

    def _solo(self, prompt, seconds):
        tone = self._phrase(prompt, seconds)
        fast = self.off_tempo_takes > 0
        self.off_tempo_takes -= fast
        t = np.arange(tone.shape[1]) / SR
        return (tone * np.exp(-((t - self.note_offset) % self._beat(prompt, fast)) * 4)[None, :]).astype(np.float32)

    def text_to_audio(self, prompt, seconds, seed, cfg=1.0):
        self.calls.append(("text_to_audio", seconds, seed))
        solo = prompt.startswith("TrackType: Instrument")  # the call take: the player's instrument alone
        if self.fail_on == "text_to_audio" or (self.fail_on == "solo" and solo):
            raise RuntimeError("fake failure")
        if solo:
            return self._solo(prompt, seconds)
        if self.off_key_backings > 0:
            self.off_key_backings -= 1
            return off_key(self._key(prompt), seconds)
        audio = in_key(self._key(prompt), seconds)
        fast = self.off_tempo_backings > 0
        self.off_tempo_backings -= fast
        t = np.arange(audio.shape[1]) / SR  # a pulse on every beat, so there is a tempo to measure
        audio = (audio * (0.5 + 0.5 * np.exp(-(t % self._beat(prompt, fast)) * 4))[None, :]).astype(np.float32)
        if self.fading_backings > 0:  # like the model writing an ending just before the extra bars
            self.fading_backings -= 1
            cut = int(round(seconds * SR)) - int(round((2.5 + 4.8) * SR))  # silent from 2.5 s before the cut point
            audio[:, max(0, cut):] = 0
        return audio

    def inpaint(self, audio, regions, prompt, seed, cfg=3.0):
        self.calls.append(("inpaint", list(regions), seed))
        if self.fail_on == "inpaint":
            raise RuntimeError("fake failure")
        out = audio + np.random.default_rng(seed).uniform(-0.05, 0.05, audio.shape).astype(np.float32)
        for start, end in regions:
            a, b = int(round(start * SR)), int(round(end * SR))
            out[:, a:b] += self._phrase(prompt, (b - a) / SR)[:, :b - a]
        return out


@pytest.fixture
def out_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(generate, "OUTPUT_DIR", tmp_path)
    return tmp_path

