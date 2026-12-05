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
    """Deterministic audio, no model. Plays notes of the key named in the prompt. `off_key_takes` makes the first
    N text-to-audio calls / call phrases off key (to test retries). Inpaint also adds quiet noise over the WHOLE
    source (gaps included), so gating has something to remove."""

    def __init__(self, name="local", max_regions=None, fail_on=None, off_key_takes=0, off_key_backings=0):
        self.name, self.max_regions, self.sample_rate = name, max_regions, SR
        self.fail_on = fail_on
        self.off_key_takes, self.off_key_backings = off_key_takes, off_key_backings
        self.calls = []

    @staticmethod
    def _key(prompt):
        m = _KEY_IN_PROMPT.search(prompt)
        return Key.parse(f"{m.group(1)} {m.group(2)}")

    def _phrase(self, prompt, seconds):
        if self.off_key_takes > 0:
            self.off_key_takes -= 1
            return off_key(self._key(prompt), seconds)
        return in_key(self._key(prompt), seconds)

    def text_to_audio(self, prompt, seconds, seed, cfg=1.0):
        self.calls.append(("text_to_audio", seconds, seed))
        if self.fail_on == "text_to_audio":
            raise RuntimeError("fake failure")
        if prompt.startswith("solo"):  # a call phrase (API path)
            return self._phrase(prompt, seconds)
        if self.off_key_backings > 0:
            self.off_key_backings -= 1
            return off_key(self._key(prompt), seconds)
        return in_key(self._key(prompt), seconds)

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
