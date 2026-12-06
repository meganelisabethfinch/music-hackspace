"""Live transitions: while loop A (a loop or a multi-section track) plays, move to a new loop B in another style.

The approach: A and B are both finished loops; we generate a transition that smoothly shifts from A to B.
1. B is made on its own (generate._render, one section), so it is fully the new style and is saved like any loop
   (a live transition can start from it next).
2. The transition is generated between them by Stable Audio inpainting: the model gets [the end of A][the gap,
   `bars` long][the start of B] (CONTEXT_BARS either side) and regenerates only the gap, from the audio and a
   prompt describing B (transition_prompt), so B's sound comes in early in the transition rather than at its end. The gap holds A's last bars, not silence: silence
   leaks into the context and the model starts the transition with a pause.
3. The clip the page plays: [A exactly as heard][transition][one pass of B exactly as its mix.wav]. The page can
   switch to it at the same position, and loop B after it.
   If A has sections, its last transition (back to A's first section) is replaced: A's audio stops where that
   transition starts and the new transition takes its place, so A1 -> [a1->a2] -> A2 -> [a2->b] -> B. A single
   loop has no transition of its own, so the transition comes after the whole of A.
   The model alone doesn't morph A into B (it picks one side and jumps to the other at a join), so at the same tempo
   the transition is the model's gap laid over a beat-matched DJ mix of A and B (dj_mix.py): both joins are exact
   loop continuations and the mix fills in wherever the model goes quiet. If the tempo changes, the beats don't line
   up, so each join instead gets a FADE_SECONDS crossfade with the model's own render either side of the gap (it is
   continuous across the gap's edges); transition_nofade.wav is that clip with hard cuts, to compare by ear.
"""
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from . import dj_mix
from . import generate as gen
from .prompts import band, join_and, tags_for
from .types import Loop, LoopError, Region

_LOOP_ID = re.compile(r"^[0-9a-f]{12}$")
_PARAM_FIELDS = ("artists", "genres", "key", "tempo", "instrument", "prompt", "mode", "bars", "variations", "seed",
                 "separation")
MAX_TRANSITION_BARS = 4
TRANSITION_ATTEMPTS = 3
MAX_SILENCE_SECONDS = 0.5  # a transition quieter than SILENCE_LEVEL for this long has a pause in it
SILENCE_LEVEL = 0.05       # of the level of A and B around it
TRANSITION_CFG = 2.0  # with something to bring in: enough pull towards B to bring it in early; the audio still leads


class UnknownLoop(LookupError):
    """No saved loop with that id."""


def spec_to_params(spec) -> dict:
    """What spec_from_params needs to make the same loop again (one section: a live transition starts a new plan).
    Saved next to each loop as loop.json."""
    params = {
        "instrument": spec.instrument, "artists": ",".join(spec.style.artists), "genres": ",".join(spec.style.genres),
        "key": str(spec.grid.key), "tempo": spec.grid.bpm, "mode": "call" if spec.call else "play",
        "prompt": spec.style.prompt, "seed": spec.seed,
    }
    if spec.call:
        params.update(bars=spec.call.bars, variations=spec.call.variations, separation=spec.call.separate)
    return params


def save_meta(loop: Loop, folder: Path) -> None:
    (Path(folder) / "loop.json").write_text(json.dumps({
        "params": spec_to_params(loop.spec), "backend": loop.backend, "sample_rate": loop.sample_rate,
        "calls": [r.to_json() for r in loop.calls],
        "transitions": [r.to_json() for r in loop.transitions]}))  # a live transition replaces the last one


def _folder(loop_id, out_dir: Path) -> Path:
    if not isinstance(loop_id, str) or not _LOOP_ID.match(loop_id):
        raise LoopError(f"'from' must be a loop id from /api/loops, got {loop_id!r}")
    folder = Path(out_dir) / loop_id
    if not (folder / "loop.json").is_file():
        raise UnknownLoop(f"no loop {loop_id} (or it was made before live transitions)")
    return folder


def next_spec(prev_params: dict, data: dict):
    """The new loop: the old loop's settings, overridden by what the request gives. Its prompt is written from those
    settings (prompts.backing_prompt), like the first loop's, unless the request gives one; a new artist without a
    genre drops the old genre."""
    given = {k: data[k] for k in _PARAM_FIELDS if data.get(k) not in (None, "")}
    params = {**prev_params, **given}
    if "prompt" not in given:
        params.pop("prompt", None)
    if "artists" in given and "genres" not in given:
        params.pop("genres", None)
    if "bars" in given and "variations" not in given:
        params.pop("variations", None)
    if "seed" not in given:
        params.pop("seed", None)
    return gen.spec_from_params(params)  # no "transitions": one section


def _read(path: Path, sr: int) -> np.ndarray:
    import soundfile as sf

    audio, file_sr = sf.read(str(path), dtype="float32", always_2d=True)
    audio = audio.T
    if file_sr != sr:  # linear resample keeps the grid right
        n = round(audio.shape[1] * sr / file_sr)
        x = np.linspace(0, audio.shape[1] - 1, n)
        audio = np.stack([np.interp(x, np.arange(audio.shape[1]), c) for c in audio]).astype(np.float32)
    return audio


def mix_scale(backing: np.ndarray, mix: np.ndarray, calls: List[Region], sr: int) -> float:
    """mix ≈ backing * scale outside the call bars (gains and peak normalisation): least squares."""
    keep = np.ones(min(backing.shape[1], mix.shape[1]), bool)
    for r in calls:
        keep[gen._samples(r.start, sr):gen._samples(r.end, sr)] = False
    b, m = backing[:, :keep.size][:, keep], mix[:, :keep.size][:, keep]
    denom = float((b * b).sum())
    return float((b * m).sum() / denom) if denom > 0 else 1.0


def longest_silence(audio: np.ndarray, sr: int, level: float, block_seconds: float = 0.1) -> float:
    """Seconds of the longest run of blocks quieter than SILENCE_LEVEL x level."""
    n = max(1, round(block_seconds * sr))
    blocks = audio.shape[1] // n
    rms = np.sqrt((audio[:, :blocks * n].reshape(audio.shape[0], blocks, n) ** 2).mean(axis=(0, 2)))
    run = longest = 0
    for quiet in rms < SILENCE_LEVEL * level:
        run = run + 1 if quiet else 0
        longest = max(longest, run)
    return longest * block_seconds


def new_in(a, b) -> list:
    """What B brings that A doesn't have, for the transition to bring in early: B's new genres if it has any,
    otherwise its new band parts, otherwise its new artist tags (a few). Empty if B sounds like A."""
    genres = [g.lower() for g in b.style.genres if g not in a.style.genres]
    if genres:
        return genres
    parts = [p for p in band(b.instrument, b.style.genres) if p not in band(a.instrument, a.style.genres)]
    if parts:
        return parts
    old = set(tags_for(a.style.artists, a.instrument))
    return [t for t in tags_for(b.style.artists, b.instrument) if t not in old][:3]


def transition_prompt(a, b) -> Tuple[str, float]:
    """The transition's prompt and guidance: B's own backing prompt, as the transitions between a track's sections
    use. If B brings something new, "one steady groove throughout" becomes "smooth gradual transition, bringing in
    <what's new> early" (only here, in the inpainted bars), with stronger guidance so it arrives during the
    transition rather than at its end."""
    new = new_in(a, b)
    if not new:
        return b.style.prompt, gen.TRANSITION_CFG
    change = f"smooth gradual transition, bringing in {join_and(new)} early"
    text = b.style.prompt.replace("one steady groove throughout", change)
    if change not in text:
        text += f", {change}"
    return text, TRANSITION_CFG


@dataclass
class LiveTransition:
    from_id: str
    new_loop: Loop
    clip_path: str
    old_seconds: float
    region: Region  # the transition, in the clip: where the old track's last transition was, or after the old track
    prompt: str
    replaced: Optional[Region] = None  # the old track's last transition, which the new one replaces (None: appended)
    warnings: List[str] = field(default_factory=list)
    timings: dict = field(default_factory=dict)

    def to_json(self, url_for_path=lambda p: p) -> dict:
        new = self.new_loop.seconds
        return {
            "id": self.new_loop.id, "from": self.from_id, "clip_url": url_for_path(self.clip_path),
            "old_seconds": round(self.old_seconds, 4), "new_seconds": round(new, 4),
            "seconds": round(self.region.end + new, 4), "switch_at": round(self.region.end, 4),
            "bridge": self.region.to_json(), "replaced": self.replaced.to_json() if self.replaced else None,
            "prompt": self.prompt, "warnings": self.warnings,
            "timings": {k: round(v, 2) for k, v in self.timings.items()},
        }


def live_transition(data: dict, out_dir: Optional[Path] = None) -> LiveTransition:
    """POST /api/transitions: {from: <loop id>, any /api/loops style field to change, bars (transition length,
    default TRANSITION_BARS), backend}."""
    out_dir = Path(out_dir or gen.OUTPUT_DIR)
    prev_id = data.get("from")
    folder = _folder(prev_id, out_dir)
    meta = json.loads((folder / "loop.json").read_text())
    old_spec = gen.spec_from_params(meta["params"])
    new_spec = next_spec(meta["params"], data)
    bars = gen._number(data, "transition_bars", gen.TRANSITION_BARS, int)
    if not 1 <= bars <= MAX_TRANSITION_BARS:
        raise LoopError(f"transition_bars must be 1-{MAX_TRANSITION_BARS}, got {bars}")

    warnings: List[str] = []
    timings: dict = {}
    pref = (data.get("backend") or ("api" if meta.get("backend") == "api" else "auto")).lower()
    if pref not in ("auto", "local", "api"):
        raise LoopError(f"backend must be auto, local or api, got {pref!r}")
    t = time.perf_counter()
    backend = gen.choose_backend(pref, warnings)
    timings["load"] = time.perf_counter() - t
    sr = backend.sample_rate

    if new_spec.grid.key != old_spec.grid.key:
        warnings.append(f"Key change: {old_spec.grid.key} → {new_spec.grid.key}.")
    if abs(new_spec.grid.bpm - old_spec.grid.bpm) > 0.01:
        warnings.append(f"Tempo change: {old_spec.grid.bpm:g} → {new_spec.grid.bpm:g} BPM.")

    # 1. The new loop, on its own (saved, with its own loop.json).
    new_loop = gen._render(new_spec, backend, out_dir, timings)
    save_meta(new_loop, Path(new_loop.mix_path).parent)

    old_backing, old_mix = _read(folder / "backing.wav", sr), _read(folder / "mix.wav", sr)
    new_backing, new_mix = _read(Path(new_loop.backing_path), sr), _read(Path(new_loop.mix_path), sr)
    channels = old_backing.shape[0]
    new_backing, new_mix = gen._match_channels(new_backing, channels), gen._match_channels(new_mix, channels)
    n1 = old_mix.shape[1]
    old_seconds, bar = n1 / sr, old_spec.grid.bar_seconds
    # Where A's audio stops: at the start of its last transition (which leads back to A's start, not to B), or at
    # its end if it has none.
    replaced = None
    if meta.get("transitions"):
        last = meta["transitions"][-1]
        replaced = Region(last["start"], last["end"], tuple(last["bars"]))
    cut = gen._samples(replaced.start, sr) if replaced else n1
    first_bar = (replaced.bars[0] if replaced else round(old_seconds / bar) + 1)
    gap = gen._samples(bars * bar, sr)  # at the old tempo
    region = Region(cut / sr, (cut + gap) / sr, (first_bar, first_bar + bars - 1))

    # 2. Inpaint the gap in [A up to the cut][gap][start of B], with a prompt describing B.
    t = time.perf_counter()
    context = gen._samples(gen.CONTEXT_BARS * bar, sr)
    before = old_backing[:, np.arange(cut - context, cut) % n1]  # wraps round if the old track is short
    after = new_backing[:, np.arange(context) % new_backing.shape[1]]
    # The gap is regenerated whatever it holds; A's bars before the cut, as silence there makes the model start
    # with a pause.
    filler = old_backing[:, np.arange(cut - gap, cut) % n1]
    window = np.concatenate([before, filler, after], axis=1)
    prompt, cfg = transition_prompt(old_spec, new_spec)
    # The model sometimes writes a break (a drop: the music stops for a few seconds) into the transition.
    # Regenerated with a new seed while it has one; the take with the shortest silence is kept.
    level = float(np.sqrt(np.mean(np.concatenate([before, after], axis=1) ** 2)))
    best = None
    for attempt in range(TRANSITION_ATTEMPTS):
        out = backend.inpaint(window, [(context / sr, (context + gap) / sr)], prompt,
                              new_spec.seed + 3 + attempt * gen.SECTION_SEED_STEP, cfg)
        silent = longest_silence(out[:, context:context + gap], sr, level)
        if best is None or silent < best[1]:
            best = (out, silent)
        if silent < MAX_SILENCE_SECONDS:
            break
    out, silent = best
    if silent >= MAX_SILENCE_SECONDS:
        warnings.append(f"The transition has a {silent:.1f} s pause (after {TRANSITION_ATTEMPTS} tries).")
    timings["transition"] = time.perf_counter() - t
    timings["transition_attempts"] = attempt + 1

    # 3. The clip, in the mixes' level: the transition's level ramps from the old mix's to the new one's.
    old_calls = [Region(r["start"], r["end"], tuple(r["bars"])) for r in meta.get("calls", [])]
    g_old = mix_scale(old_backing, old_mix, old_calls, sr)
    g_new = mix_scale(new_backing, new_mix, new_loop.calls, sr)
    folder_new = Path(new_loop.mix_path).parent
    if abs(new_spec.grid.bpm - old_spec.grid.bpm) <= 0.01:
        heard = old_mix[:, :cut]  # A as heard, up to where the transition starts
        middle = dj_mix.transition_middle(heard, new_mix, out, context, gap, old_spec.grid.bpm, g_old, g_new, sr)
        clip = np.concatenate([heard, middle, new_mix], axis=1)
    else:  # the beats of A and B don't line up: crossfade the model's own render in and out
        middle = out[:, context:context + gap] * np.linspace(g_old, g_new, gap, dtype=np.float32)
        hard = np.concatenate([old_mix[:, :cut], middle, new_mix], axis=1)
        clip = hard.copy()
        f = min(gen._samples(gen.FADE_SECONDS, sr), gap, context)
        ramp = np.linspace(0.0, 1.0, f, dtype=np.float32)
        # Into the transition: the old mix's last f samples before the cut -> the model's render of them.
        clip[:, cut - f:cut] = old_mix[:, cut - f:cut] * (1 - ramp) + out[:, context - f:context] * g_old * ramp
        # Out of it: the model's render of the new loop's first f samples -> the new mix.
        b = cut + gap
        clip[:, b:b + f] = out[:, context + gap:context + gap + f] * g_new * (1 - ramp) + new_mix[:, :f] * ramp
        gen._save(folder_new / "transition_nofade.wav", np.clip(hard, -1.0, 1.0), sr)
    clip_path = gen._save(folder_new / "transition.wav", np.clip(clip, -1.0, 1.0), sr)

    result = LiveTransition(prev_id, new_loop, clip_path, old_seconds, region, prompt,
                            warnings=warnings + new_loop.warnings, timings=timings, replaced=replaced)
    (Path(clip_path).parent / "transition.json").write_text(json.dumps(result.to_json()))
    return result

