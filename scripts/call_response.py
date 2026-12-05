#!/usr/bin/env python
"""Call-and-response by INPAINTING THE BASE TRACK.

1. Base: text-to-audio backing (or --base <wav>, then --base-prompt must describe it).
2. Calls: the base itself is the inpaint source; the call regions are masked, so the model
   regenerates those bars with a lead over the top while hearing the base around them.
3. The inpaint redraws WHOLE call bars, so its backing is only similar to the base (or missing). Its backing is
   thrown away: the lead stem is separated out (demucs htdemucs_6s, see demucs_lead) and added over the UNTOUCHED
   base. The base is identical in every bar; the calls only add the lead.

The base is already the inpaint source, so the call prompt (lead_prompt) asks only for the lead, never repeats the
backing's prompt. The session backend (services/loops/generate.py, POST /api/loops in call mode) uses lead_prompt and
call_bars from here, so the app and this script make calls the same way.

Outputs in --out: base.wav (no C&R), with_cr.wav (base + lead), call_layer.wav (lead only), steps.txt.

needs stable_audio_3 (local backend, see README) and demucs installed.

usage: python scripts/call_response.py --out audio/cr_4s \
         --bpm 120 --bars 8 --pattern CCGG --key "E major" --instrument "electric guitar"
"""
import importlib.util
from typing import Callable, Optional, Sequence, Tuple

import numpy as np

FADE_SECONDS = 0.02
Span = Tuple[float, float]


def lead_prompt(instrument: str, bpm: float, key) -> str:
    """The call prompt: only the lead (the backing is heard through the inpaint source)."""
    lead = "a unique short drum fill" if "drum" in instrument else f"a unique solo {instrument} lead playing a short melodic lick"
    return f"{lead} over the top, instrumental {bpm:g} BPM, {key}"


def envelope(n: int, sr: int, regions: Sequence[Span], fade: float = FADE_SECONDS) -> np.ndarray:
    """1 inside the call regions (with short fades at the edges), exactly 0 everywhere else."""
    env = np.zeros(n, dtype=np.float32)
    for s, e in regions:
        a, b = round(s * sr), min(n, round(e * sr))
        env[a:b] = 1
        f = min(round(fade * sr), (b - a) // 2)
        if f:
            ramp = np.linspace(0, 1, f, dtype=np.float32)
            if a > 0:
                env[a:a + f] = ramp
            if b < n:
                env[b - f:b] = ramp[::-1]
    return env


def lead_stem(instrument: str) -> str:
    """Which htdemucs_6s stem holds the lead for this instrument."""
    i = instrument.lower()
    if "drum" in i: return "drums"
    if "bass" in i: return "bass"
    if "guitar" in i: return "guitar"
    if "piano" in i or "keys" in i: return "piano"
    if "vocal" in i or "voice" in i: return "vocals"
    return "other"  # sax, trumpet, violin, flute, synth: demucs's catch-all stem (some backing can leak in)


_SEPARATOR = None


def demucs_available() -> bool:
    return importlib.util.find_spec("demucs") is not None


def demucs_lead(instrument: str) -> Optional[Callable[[np.ndarray, int], np.ndarray]]:
    """lead(audio [channels, samples], sr) -> that instrument's stem of the audio, same shape. Loads demucs once.
    None if demucs is not installed: call_bars then keeps everything the inpaint changed instead."""
    if not demucs_available():
        return None
    stem = lead_stem(instrument)

    def lead(audio: np.ndarray, sr: int) -> np.ndarray:
        global _SEPARATOR
        import torch
        from demucs.apply import apply_model
        from demucs.pretrained import get_model
        if _SEPARATOR is None:
            _SEPARATOR = get_model("htdemucs_6s")
        assert sr == _SEPARATOR.samplerate, (sr, _SEPARATOR.samplerate)
        x = audio if audio.shape[0] == 2 else np.repeat(audio[:1], 2, 0)
        with torch.no_grad():
            y = apply_model(_SEPARATOR, torch.from_numpy(np.ascontiguousarray(x, dtype=np.float32))[None], device="cpu")[0]
        y = y[_SEPARATOR.sources.index(stem)].numpy()
        return y if audio.shape[0] == 2 else y.mean(0, keepdims=True)
    return lead


def call_bars(inpaint: Callable[..., np.ndarray], base: np.ndarray, sr: int, regions: Sequence[Span], prompt: str,
              seed: int, cfg: float, gain: float = 1.0,
              lead: Optional[Callable[[np.ndarray, int], np.ndarray]] = None) -> np.ndarray:
    """`base` ([channels, samples]) with a lead added in the call regions; outside them it is exactly the base.
    inpaint(audio, regions, prompt, seed, cfg) regenerates the call regions while hearing the base around them.
    The inpaint redraws the whole region, so only its lead is kept: lead(raw, sr) separates it (demucs_lead) and it is
    added over the untouched base at `gain`. lead=None keeps everything the inpaint changed (raw - base) instead."""
    raw = inpaint(base, list(regions), prompt, seed, cfg)
    added = lead(raw, sr) if lead is not None else raw - base
    return base + gain * added * envelope(base.shape[1], sr, regions)[None, :]


def main():
    import argparse, pathlib, time
    import soundfile as sf, torch
    from stable_audio_3 import StableAudioModel

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--base", help="existing backing wav (else one is generated)")
    ap.add_argument("--base-prompt", default="pop backing track, piano chords, electric bass and drums, one steady groove")
    ap.add_argument("--bpm", type=float, default=120); ap.add_argument("--bars", type=int, default=8)
    ap.add_argument("--pattern", default="CCGG", help="C = call bar, G = gap bar; repeats to fill --bars")
    ap.add_argument("--key", default="E major"); ap.add_argument("--instrument", default="electric guitar")
    ap.add_argument("--seed", type=int, default=7); ap.add_argument("--cfg", type=float, default=3.0)
    ap.add_argument("--call-gain", type=float, default=1.5, help="level of the separated lead over the base; 1 = as the model played it")
    ap.add_argument("--model", default="small-music"); ap.add_argument("--device", default="cpu")
    a = ap.parse_args()

    out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
    bar = 240 / a.bpm; dur = a.bars * bar
    pat = (a.pattern * a.bars)[:a.bars]
    regions, i = [], 0  # runs of C bars -> (start_s, end_s)
    while i < a.bars:
        if pat[i] == "C":
            j = i
            while j < a.bars and pat[j] == "C": j += 1
            regions.append((i * bar, j * bar)); i = j
        else: i += 1
    assert regions, "pattern has no C bars"

    M = StableAudioModel.from_pretrained(a.model, device=a.device); SR = M.model.sample_rate; N = round(dur * SR)
    gen = lambda **kw: M.generate(duration=dur, steps=8, seed=a.seed, batch_size=1,
                                  sample_size=M.model_config["sample_size"], **kw)[0].float().cpu().numpy()[:, :N]
    inpaint = lambda audio, spans, prompt, seed, cfg: gen(
        prompt=prompt, cfg_scale=cfg, inpaint_audio=(SR, torch.from_numpy(np.ascontiguousarray(audio))),
        inpaint_mask_start_seconds=[s for s, _ in spans], inpaint_mask_end_seconds=[e for _, e in spans])
    base_prompt = f"{a.base_prompt}, no lead melody, instrumental {a.bpm:g} BPM, {a.key}"
    call_prompt = lead_prompt(a.instrument, a.bpm, a.key)
    t0 = time.time(); log = []

    if a.base:
        y, sr = sf.read(a.base, always_2d=True, dtype="float32"); assert sr == SR, (sr, SR)
        base = y.T[:, :N]; assert base.shape[1] == N, f"base shorter than {dur:.2f} s"
        if base.shape[0] == 1: base = np.repeat(base, 2, 0)
        log.append(f"BASE   loaded {a.base} (prompt assumed: {base_prompt})")
    else:
        base = gen(prompt=base_prompt, cfg_scale=1.0)
        log.append(f"BASE   text-to-audio, seed {a.seed}, cfg 1.0\n       prompt: {base_prompt}")

    with_cr = call_bars(inpaint, base, SR, regions, call_prompt, a.seed, a.cfg, a.call_gain, demucs_lead(a.instrument))
    call = (with_cr - base) / a.call_gain  # the separated lead, call bars only
    log.append(f"CALLS  inpaint of the BASE, mask {regions}, seed {a.seed}, cfg {a.cfg}, {a.model}\n       prompt: {call_prompt}")

    def rms(x, s, e): return float(np.sqrt((x.mean(0)[round(s * SR):round(e * SR)] ** 2).mean()))
    rows = [("call" if pat[b] == "C" else "gap ", b * bar, (b + 1) * bar) for b in range(a.bars)]
    log.append(f"LEAD   stem '{lead_stem(a.instrument)}' (demucs htdemucs_6s) added x{a.call_gain:g} over the UNTOUCHED base")
    log.append("PER-BAR RMS   base  with_cr  lead")
    log += [f"  {k} {s:5.2f}-{e:5.2f}s  {rms(base, s, e):.4f}  {rms(with_cr, s, e):.4f}  {rms(call, s, e):.4f}" for k, s, e in rows]

    def limit(x, t=0.9):  # soft knee above t, untouched below (so the gaps, which never exceed t, stay identical)
        m = np.abs(x); return np.where(m <= t, x, np.sign(x) * (t + (1 - t) * np.tanh((m - t) / (1 - t))))
    g = 0.9 / np.abs(base).max()  # one shared gain set by the base; call peaks are soft-limited instead of turning everything down
    sf.write(out / "base.wav", (base * g).T, SR, subtype="PCM_16")
    sf.write(out / "with_cr.wav", limit(with_cr * g).T, SR, subtype="PCM_16")
    sf.write(out / "call_layer.wav", (call * 0.9 / (np.abs(call).max() + 1e-9)).T, SR, subtype="PCM_16")
    log.append(f"MIX    base untouched everywhere; lead gain x{a.call_gain:g}; shared gain {g:.4f}, peaks over 0.9 soft-limited ({(np.abs(with_cr * g) > 0.9).mean():.2%} of samples); {time.time() - t0:.0f} s total")
    (out / "steps.txt").write_text("\n".join(log) + "\n"); print("\n".join(log))


if __name__ == "__main__":
    main()
