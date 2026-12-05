import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from services.loops import generate  # noqa: E402

SR = 8000


class FakeBackend:
    """Deterministic audio, no model. Text-to-audio: a sine chosen by the seed. Inpaint: noise over the WHOLE
    source (not just the masked regions), so gating has something to remove."""

    def __init__(self, name="local", max_regions=None, fail_on=None):
        self.name, self.max_regions, self.sample_rate = name, max_regions, SR
        self.fail_on = fail_on
        self.calls = []

    def text_to_audio(self, prompt, seconds, seed, cfg=1.0):
        self.calls.append(("text_to_audio", seconds, seed))
        if self.fail_on == "text_to_audio":
            raise RuntimeError("fake failure")
        n = int(round(seconds * SR))
        t = np.arange(n) / SR
        tone = 0.5 * np.sin(2 * np.pi * (220 + seed % 50) * t)
        return np.stack([tone, tone]).astype(np.float32)

    def inpaint(self, audio, regions, prompt, seed, cfg=3.0):
        self.calls.append(("inpaint", list(regions), seed))
        if self.fail_on == "inpaint":
            raise RuntimeError("fake failure")
        noise = np.random.default_rng(seed).uniform(-0.3, 0.3, audio.shape).astype(np.float32)
        return audio + noise


@pytest.fixture
def out_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(generate, "OUTPUT_DIR", tmp_path)
    return tmp_path
