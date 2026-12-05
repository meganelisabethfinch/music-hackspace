"""Live transitions: while a loop (or a multi-section track) plays, move to a new loop in another style.

Same join as the sections of one track (generate.join_sections / inpaint_transition):
1. The new loop is made on its own (generate._render, one section), so it is fully the new style and is saved like
   any loop (a live transition can start from it next).
2. Track = [old track][new loop]. The old track's last `bars` (default TRANSITION_BARS) are inpainted with the new
   style's prompt, the model hearing CONTEXT_BARS of the old track before and of the new loop after, so they lead
   out of one into the other.
3. The clip the page plays: [old track exactly as heard, up to the transition][transition][one pass of the new
   loop exactly as its mix.wav]. The page can switch to it at the same position, and loop the new mix after it.
"""
import json
import re
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from . import generate as gen
from .types import Loop, LoopError, Region

_LOOP_ID = re.compile(r"^[0-9a-f]{12}$")
# /api/loops fields that set the next style; any of them given means the old prompt no longer fits.
_STYLE_FIELDS = ("artists", "genres", "key", "tempo", "instrument")
_PARAM_FIELDS = _STYLE_FIELDS + ("prompt", "mode", "bars", "variations", "seed")
MAX_TRANSITION_BARS = 4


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
        params.update(bars=spec.call.bars, variations=spec.call.variations)
    return params


def save_meta(loop: Loop, folder: Path) -> None:
    (Path(folder) / "loop.json").write_text(json.dumps({
        "params": spec_to_params(loop.spec), "backend": loop.backend, "sample_rate": loop.sample_rate,
        "calls": [r.to_json() for r in loop.calls]}))


def _folder(loop_id, out_dir: Path) -> Path:
    if not isinstance(loop_id, str) or not _LOOP_ID.match(loop_id):
        raise LoopError(f"'from' must be a loop id from /api/loops, got {loop_id!r}")
    folder = Path(out_dir) / loop_id
    if not (folder / "loop.json").is_file():
        raise UnknownLoop(f"no loop {loop_id} (or it was made before live transitions)")
    return folder


def next_spec(prev_params: dict, data: dict):
    """The new loop: the old loop's settings, overridden by what the request gives. The old prompt is dropped when
    the style changes (it names the old artists, key and tempo); a new artist without a genre drops the old genre."""
    given = {k: data[k] for k in _PARAM_FIELDS if data.get(k) not in (None, "")}
    params = {**prev_params, **given}
    if "prompt" not in given and any(k in given for k in _STYLE_FIELDS):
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


@dataclass
class LiveTransition:
    from_id: str
    new_loop: Loop
    clip_path: str
    old_seconds: float
    region: Region  # the transition, in the clip (and in the old track)
    prompt: str
    warnings: List[str] = field(default_factory=list)
    timings: dict = field(default_factory=dict)

    def to_json(self, url_for_path=lambda p: p) -> dict:
        new = self.new_loop.seconds
        return {
            "id": self.new_loop.id, "from": self.from_id, "clip_url": url_for_path(self.clip_path),
            "old_seconds": round(self.old_seconds, 4), "new_seconds": round(new, 4),
            "seconds": round(self.old_seconds + new, 4), "switch_at": round(self.old_seconds, 4),
            "bridge": self.region.to_json(), "prompt": self.prompt, "warnings": self.warnings,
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
    n1 = old_backing.shape[1]
    old_seconds, bar = n1 / sr, old_spec.grid.bar_seconds
    total_bars = round(old_seconds / bar)
    if total_bars < bars + gen.CONTEXT_BARS:
        raise LoopError(f"the old loop is too short for a {bars}-bar transition")
    first = total_bars - bars + 1
    region = Region(old_seconds - bars * bar, old_seconds, (first, total_bars))

    # 2. Inpaint the old track's last bars in [old][new], with the new style's prompt (as join_sections does).
    t = time.perf_counter()
    track = np.concatenate([old_backing, gen._match_channels(new_backing, old_backing.shape[0])], axis=1)
    seed = new_spec.seed + 3
    middle = gen.inpaint_transition(replace(old_spec, style=new_spec.style), backend, track, region, seed)
    timings["transition"] = time.perf_counter() - t

    # 3. The clip, in the mixes' level: the transition's level ramps from the old mix's to the new one's.
    old_calls = [Region(r["start"], r["end"], tuple(r["bars"])) for r in meta.get("calls", [])]
    gain = np.linspace(mix_scale(old_backing, old_mix, old_calls, sr),
                       mix_scale(new_backing, new_mix, new_loop.calls, sr), middle.shape[1], dtype=np.float32)
    a = gen._samples(region.start, sr)
    middle = middle * gain
    fade = min(gen._samples(gen.FADE_SECONDS, sr), middle.shape[1])
    ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
    middle[:, :fade] = old_mix[:, a:a + fade] * (1 - ramp) + middle[:, :fade] * ramp
    clip = np.clip(np.concatenate([old_mix[:, :a], middle, gen._match_channels(new_mix, old_mix.shape[0])], axis=1),
                   -1.0, 1.0)
    clip_path = gen._save(Path(new_loop.mix_path).parent / "transition.wav", clip, sr)

    result = LiveTransition(prev_id, new_loop, clip_path, old_seconds, region, new_spec.style.prompt,
                            warnings + new_loop.warnings, timings)
    (Path(clip_path).parent / "transition.json").write_text(json.dumps(result.to_json()))
    return result

