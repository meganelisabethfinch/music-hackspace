import numpy as np
import pytest

from services.loops import dj_mix

SR, BPM = 8000, 100
BEAT = 60.0 / BPM * SR


def _loop(freq, bars=4):
    t = np.arange(round(bars * 4 * BEAT)) / SR
    y = 0.3 * np.sin(2 * np.pi * freq * t) * (1 + 0.5 * np.sin(2 * np.pi * (BPM / 60) * t))
    return np.stack([y, y]).astype(np.float32)


@pytest.mark.parametrize("bars", [1, 2, 4])
def test_transition_middle_is_the_gap_long_and_in_range(bars):
    a, b = _loop(220), _loop(330)
    gap, context = round(bars * 4 * BEAT), round(4 * 4 * BEAT)
    render = np.random.default_rng(0).uniform(-0.2, 0.2, (2, 2 * context + gap)).astype(np.float32)
    mid = dj_mix.transition_middle(a, b, render, context, gap, BPM, 1.0, 1.0, SR)
    assert mid.shape == (2, gap) and mid.dtype == np.float32
    assert np.isfinite(mid).all() and np.abs(mid).max() <= 1.0


def test_a_silent_model_take_is_filled_by_the_mix():
    a, b = _loop(220), _loop(330)
    bars = 2
    gap, context = round(bars * 4 * BEAT), round(4 * 4 * BEAT)
    mid = dj_mix.transition_middle(a, b, np.zeros((2, 2 * context + gap), np.float32), context, gap, BPM, 1.0, 1.0, SR)
    # Nothing from the model: what you hear is still the A -> B mix, not a pause.
    assert np.sqrt(np.mean(mid ** 2)) > 0.2 * np.sqrt(np.mean(np.concatenate([a, b], 1) ** 2))
