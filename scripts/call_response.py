#!/usr/bin/env python
"""Call-and-response by INPAINTING THE BASE TRACK.

1. Base: text-to-audio backing (or --base <wav>, then --base-prompt must describe it).
2. Calls: the base itself is the inpaint source; the call regions are masked, so the model
   regenerates those bars as "backing + lead lick" while hearing the base around them.
3. Gap regions are copied back from the base (20 ms crossfades), so the gaps are the base exactly.

Outputs in --out: base.wav (no C&R), with_cr.wav (C&R), call_layer_approx.wav (with_cr - base,
only in call regions; approximate because the backing inside call bars is regenerated), steps.txt.

needs stable_audio_3 installed (local backend, see README).

usage: python scripts/call_response.py --out audio/cr_4s \
         --bpm 120 --bars 8 --pattern CCGG --key "E major" --instrument "electric guitar"
"""
import argparse, pathlib, time
import numpy as np, soundfile as sf, torch
from stable_audio_3 import StableAudioModel

ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True)
ap.add_argument("--base", help="existing backing wav (else one is generated)")
ap.add_argument("--base-prompt", default="pop backing track, piano chords, electric bass and drums, one steady groove")
ap.add_argument("--bpm", type=float, default=120); ap.add_argument("--bars", type=int, default=8)
ap.add_argument("--pattern", default="CCGG", help="C = call bar, G = gap bar; repeats to fill --bars")
ap.add_argument("--key", default="E major"); ap.add_argument("--instrument", default="electric guitar")
ap.add_argument("--seed", type=int, default=7); ap.add_argument("--cfg", type=float, default=3.0)
ap.add_argument("--call-gain", type=float, default=2.0, help="boost of the call (with_cr - base) in call bars; 1 = raw model output")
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
tail = f"instrumental {a.bpm:g} BPM, {a.key}"
base_prompt = f"{a.base_prompt}, no lead melody, {tail}"
# the base is already in the inpaint source, so the call prompt only asks for the lead, not the backing again
call_prompt = f"a unique solo {a.instrument} lead playing a short melodic lick over the top, {tail}"
t0 = time.time(); log = []

if a.base:
    y, sr = sf.read(a.base, always_2d=True, dtype="float32"); assert sr == SR, (sr, SR)
    base = y.T[:, :N]; assert base.shape[1] == N, f"base shorter than {dur:.2f} s"
    if base.shape[0] == 1: base = np.repeat(base, 2, 0)
    log.append(f"BASE   loaded {a.base} (prompt assumed: {base_prompt})")
else:
    base = gen(prompt=base_prompt, cfg_scale=1.0)
    log.append(f"BASE   text-to-audio, seed {a.seed}, cfg 1.0\n       prompt: {base_prompt}")

raw = gen(prompt=call_prompt, cfg_scale=a.cfg, inpaint_audio=(SR, torch.from_numpy(np.ascontiguousarray(base))),
          inpaint_mask_start_seconds=[s for s, _ in regions], inpaint_mask_end_seconds=[e for _, e in regions])
log.append(f"CALLS  inpaint of the BASE, mask {regions}, seed {a.seed}, cfg {a.cfg}, {a.model}\n       prompt: {call_prompt}")

env = np.zeros(N); f = int(0.02 * SR); ramp = np.linspace(0, 1, f)  # 1 = model output (call bars), 0 = base (gaps)
for s, e in regions:
    s, e = round(s * SR), round(e * SR); env[s:e] = 1
    if s > 0: env[s:s + f] = ramp
    if e < N: env[e - f:e] = ramp[::-1]
call = (raw - base) * env  # what the inpaint added/changed in the call bars (lead + regenerated backing)
with_cr = base + a.call_gain * call

def rms(x, s, e): return float(np.sqrt((x.mean(0)[round(s * SR):round(e * SR)] ** 2).mean()))
rows = [("call" if pat[b] == "C" else "gap ", b * bar, (b + 1) * bar) for b in range(a.bars)]
log.append("PER-BAR RMS   base  with_cr  call_approx")
log += [f"  {k} {s:5.2f}-{e:5.2f}s  {rms(base, s, e):.4f}  {rms(with_cr, s, e):.4f}  {rms(call, s, e):.4f}" for k, s, e in rows]

def limit(x, t=0.9):  # soft knee above t, untouched below (so the gaps, which never exceed t, stay identical)
    m = np.abs(x); return np.where(m <= t, x, np.sign(x) * (t + (1 - t) * np.tanh((m - t) / (1 - t))))
g = 0.9 / np.abs(base).max()  # one shared gain set by the base; call peaks are soft-limited instead of turning everything down
sf.write(out / "base.wav", (base * g).T, SR, subtype="PCM_16")
sf.write(out / "with_cr.wav", limit(with_cr * g).T, SR, subtype="PCM_16")
sf.write(out / "call_layer_approx.wav", (call * 0.9 / (np.abs(call).max() + 1e-9)).T, SR, subtype="PCM_16")
log.append(f"MIX    gaps copied from base (20 ms crossfades); call gain x{a.call_gain:g}; shared gain {g:.4f}, peaks over 0.9 soft-limited ({(np.abs(with_cr * g) > 0.9).mean():.2%} of samples); {time.time() - t0:.0f} s total")
(out / "steps.txt").write_text("\n".join(log) + "\n"); print("\n".join(log))
