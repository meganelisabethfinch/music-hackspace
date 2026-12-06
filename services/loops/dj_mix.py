"""The middle of a live transition: the model's inpainted gap laid over a DJ-style mix of A and B.

Inpainting alone doesn't morph A into B: the model picks one side and jumps to the other at a join (it stays A-like
and snaps to B, or goes B-like at once). So the gap is built in layers, all on the bar grid:

1. A bed: A keeps playing (its loop continues) while B's bars that lead into its start come in under it. B's
   mids/highs arrive under a low-pass that opens, A's go out under a rising high-pass, and the bass is swapped on a
   downbeat (A's lows out, B's lows in), so there are never two basslines at once.
2. The model's gap on top of the bed. Both ends are the bed alone (exact loop continuations, so the joins are
   seamless); in the middle the model is mostly what you hear, and wherever it goes quiet (a break, a fade) the bed
   comes up to fill.
3. A noise riser into B's downbeat, and a loudness line from A's level to B's.

Needs A and B at the same tempo, with loops that start on a downbeat. Everything works on [channels, samples].
"""
import numpy as np
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from scipy.signal import istft, stft

NFFT, HOP = 2048, 512
XOVER = 180.0       # bass-swap crossover, Hz
KILL_EDGE = 0.06    # seconds: a fast but click-free EQ kill
PAD = 2 * NFFT      # extra samples either side of a segment while filtering, cropped after
MODEL_FLOOR = 0.35  # the model's share of the gap's edges: the bed alone at the joins, the model in the middle
RISER_GAIN = 0.3


def _rms(x) -> float:
    return float(np.sqrt(np.mean(x ** 2)))


def _loop_seg(x: np.ndarray, start: int, n: int) -> np.ndarray:
    """n samples of loop x from `start` (may be negative), wrapping round."""
    return x[:, np.arange(start, start + n) % x.shape[1]]


def _ramp(t, t0, t1):
    """0 before t0, 1 after t1, linear between."""
    if t1 <= t0:
        return (t >= t0).astype(np.float32)
    return np.clip((t - t0) / (t1 - t0), 0, 1).astype(np.float32)


def _shape(audio: np.ndarray, gain_fn, sr: int) -> np.ndarray:
    """Apply a time-frequency gain via STFT: gain_fn(freqs[:, None], times[None, :]) with times in samples from the
    start of the segment without its PAD either side (which is cropped after)."""
    f, t, Z = stft(audio, sr, nperseg=NFFT, noverlap=NFFT - HOP, boundary="even")
    G = gain_fn(f[:, None], (t * sr - PAD)[None, :]).astype(np.float32)
    _, y = istft(Z * G[None], sr, nperseg=NFFT, noverlap=NFFT - HOP, boundary=True)
    return y[:, PAD:audio.shape[1] - PAD].astype(np.float32)


def _lowband(f):
    """Low band of a complementary crossover: low + (1 - low) = 1, so the bands add back exactly."""
    return 1.0 / (1.0 + (f / XOVER) ** 8)


def _hp(f, fc):
    return 1.0 / np.sqrt(1.0 + (fc / np.maximum(f, 1.0)) ** 4)


def _lp(f, fc):
    return 1.0 / np.sqrt(1.0 + (np.maximum(f, 1.0) / fc) ** 4)


def _sweep(p, lo, hi):
    """Exponential cutoff sweep lo -> hi as p goes 0 -> 1."""
    return lo * (hi / lo) ** np.clip(p, 0, 1)


def _logmel_mean(x: np.ndarray, start: int, n: int, sr: int) -> np.ndarray:
    """Mean log spectrum (64 log-spaced bands) of loop x over [start, start + n), wrapping."""
    nperseg = min(NFFT, n)  # a short window (a low sample rate) still fits one frame
    f, _, Z = stft(_loop_seg(x, start, n).mean(0), sr, nperseg=nperseg, noverlap=nperseg * 3 // 4)
    edges = np.geomspace(30, min(16000, sr / 2), 65)
    power = np.abs(Z) ** 2
    return np.log(np.stack([power[(f >= lo) & (f < hi)].sum(0) for lo, hi in zip(edges[:-1], edges[1:])]).mean(1) + 1e-8)


def _best_bar(x: np.ndarray, bar: int, w: int, ref: np.ndarray, offset: int, sr: int) -> int:
    """Bar k of loop x whose `w`-sample window at round(k * bar) + offset sounds closest to `ref`. The loop's own
    start wins ties (a small bias)."""
    cost = [np.sqrt(np.mean((_logmel_mean(x, round(k * bar) + offset, w, sr) - ref) ** 2)) * (0.9 if k == 0 else 1)
            for k in range(max(1, round(x.shape[1] / bar)))]
    return int(np.argmin(cost))


def _beds(a_mix: np.ndarray, b_mix: np.ndarray, gap: int, bar: int, sr: int):
    """A's continuation into the gap and B's lead-in to its start, each with PAD extra samples either side.
    Like a DJ's loop roll, the bar A carries on from (and the bar B's lead-in ends on) is the bar boundary whose
    sound best continues across the join: the loops' own wrap points are not always seamless."""
    w = int(0.15 * sr)
    ka = _best_bar(a_mix, bar, w, _logmel_mean(a_mix, a_mix.shape[1] - w, w, sr), 0, sr)
    kb = _best_bar(b_mix, bar, w, _logmel_mean(b_mix, 0, w, sr), -w, sr)
    return (_loop_seg(a_mix, round(ka * bar) - PAD, gap + 2 * PAD),
            _loop_seg(b_mix, round(kb * bar) - gap - PAD, gap + 2 * PAD))


def _bed(a_bed: np.ndarray, b_bed: np.ndarray, gap: int, beat: float, sr: int) -> np.ndarray:
    """EQ mix over the gap: B's highs in over the first half or so, A's out over the second half, the bass swapped
    on a downbeat (mid-gap; half way for a 1-bar gap)."""
    bars = gap / (4 * beat)
    swap = round(bars / 2) * 4 * beat if bars >= 2 else gap / 2
    kill = KILL_EDGE * sr

    def ga(f, t):
        p = _ramp(t, swap - beat, gap)  # A's highs leave from a beat before the swap to the end
        low = 1 - _ramp(t, swap - kill, swap)
        high = np.cos(0.5 * np.pi * p) * _hp(f, _sweep(p, 20, 2000))
        return low * _lowband(f) + high * (1 - _lowband(f))

    def gb(f, t):
        p = _ramp(t, 0, swap + beat)  # B's highs arrive from the start to a beat past the swap
        low = _ramp(t, swap - kill, swap)
        high = np.sin(0.5 * np.pi * p) ** 2 * _lp(f, _sweep(p, 400, 20000))  # slow start: B sneaks in
        return low * _lowband(f) + high * (1 - _lowband(f))

    return _shape(a_bed, ga, sr) + _shape(b_bed, gb, sr)


def _over_bed(model: np.ndarray, bed: np.ndarray, a_mix: np.ndarray, b_mix: np.ndarray, beat: float,
              sr: int) -> np.ndarray:
    """The model's gap over the bed. The bed is all you hear at the joins and under the middle at MODEL_FLOOR;
    wherever the model gets quieter than the A -> B level line, the bed comes up to fill."""
    gap = model.shape[1]
    t = np.arange(gap)
    edge = min(beat, gap / 4)  # bed -> model over a beat at each end
    base = np.maximum(1 - _ramp(t, 0, edge), _ramp(t, gap - edge, gap))
    base = MODEL_FLOOR + (1 - MODEL_FLOOR) * base
    target = np.linspace(_rms(a_mix), _rms(b_mix), gap)
    rms = np.sqrt(uniform_filter1d((model ** 2).mean(0), int(beat / 2), mode="nearest"))
    deficit = np.clip(1 - rms / target, 0, 1)  # 0: the model is at level; 1: silent
    bed_share = np.clip(np.maximum(base, np.sqrt(deficit)), 0, 1)
    bed_share = uniform_filter1d(bed_share, int(0.05 * sr), mode="nearest")
    bed_share[0] = bed_share[-1] = 1
    model_share = np.sqrt(1 - bed_share ** 2)  # equal power: the model and the bed are different audio
    return model * model_share + bed * bed_share


def _riser(channels: int, gap: int, beat: float, level: float, sr: int) -> np.ndarray:
    """Band-passed noise sweeping up over the last (up to 4) beats of the gap, cut dead on B's downbeat."""
    noise = np.random.default_rng(0).standard_normal((channels, gap + 2 * PAD)).astype(np.float32)
    start = gap - min(4, gap / beat) * beat

    def gn(f, t):
        p = _ramp(t, start, gap)
        fc = _sweep(p, 400, 9000)
        return _hp(f, fc * 0.5) * _lp(f, fc * 2) * p ** 2 * (t < gap - 0.01 * sr)

    return _shape(noise, gn, sr) * RISER_GAIN * level / _rms(noise)


def _level(mid: np.ndarray, a_mix: np.ndarray, b_mix: np.ndarray, beat: float, sr: int) -> np.ndarray:
    """Keep the gap's loudness on a line from A's level to B's (short-term RMS over a beat; only turned down, never
    up, so breaks stay breaks), then a smooth peak limiter at 0.95."""
    target = np.linspace(_rms(a_mix), _rms(b_mix), mid.shape[1])
    rms = np.sqrt(uniform_filter1d((mid ** 2).mean(0), int(beat), mode="nearest")) + 1e-9
    g = np.minimum(1.0, 1.12 * target / rms)  # allow +1 dB over the line before turning down
    win = int(0.01 * sr)
    peak = maximum_filter1d(np.abs(mid * g).max(0), win, mode="nearest")
    g = g * np.minimum(1.0, 0.95 / np.maximum(peak, 1e-9))
    g = -maximum_filter1d(-g, win, mode="nearest")  # hold the minimum
    g = uniform_filter1d(g, win, mode="nearest")
    # The edges are loop continuations at full level: ease the gain in and out over 20 ms so the joins stay exact.
    e = int(0.02 * sr)
    g[:e] = np.linspace(1, g[e], e)
    g[-e:] = np.linspace(g[-e - 1], 1, e)
    return (mid * g).astype(np.float32)


def transition_middle(a_mix: np.ndarray, b_mix: np.ndarray, render: np.ndarray, context: int, gap: int, bpm: float,
                      g_old: float, g_new: float, sr: int) -> np.ndarray:
    """The transition between A and B, [channels, gap] samples, to go between a_mix and b_mix as heard.

    `render` is the model's inpainted window ([context][gap][context] samples); g_old and g_new scale it from the
    backing's level to A's and B's mixes. The loops' first beat is a downbeat."""
    beat = 60.0 / bpm * sr
    a_bed, b_bed = _beds(a_mix, b_mix, gap, round(4 * beat), sr)
    model = render[:, context - PAD:context + gap + PAD] * np.interp(
        np.arange(gap + 2 * PAD), [PAD, PAD + gap], [g_old, g_new]).astype(np.float32)
    mid = _over_bed(model[:, PAD:PAD + gap], _bed(a_bed, b_bed, gap, beat, sr), a_mix, b_mix, beat, sr)
    mid = mid + _riser(mid.shape[0], gap, beat, _rms(np.concatenate([a_mix, b_mix], 1)), sr)
    return _level(mid, a_mix, b_mix, beat, sr)
