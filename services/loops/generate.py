"""Turn the start page's settings into one seamless backing loop, plus an optional call layer.

Call mode: the player's own instrument plays a phrase, then leaves an equal-length silent gap for the player to
answer. `variations` different calls take turns, then the loop (and the calls) repeat.
"""
import os
import random
import time
import uuid
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np

from . import checks
from .backends import ApiBackend, Backend, choose_backend
from .prompts import INSTRUMENTS, backing_prompt, call_prompt
from .types import CallPattern, Grid, Key, Loop, LoopCheck, LoopError, LoopSpec, Region, default_variations

OUTPUT_DIR = Path(__file__).resolve().parents[2] / "audio" / "loops"  # served by /media

BACKING_CFG = 1.0
CALL_CFG = 3.0
BACKING_GAIN, CALL_GAIN, PEAK = 0.6, 1.0, 0.95
FADE_SECONDS = 0.02
BPM_TOLERANCE = 0.04  # within 4% of the target counts as on tempo
GAP_RATIO_MAX = 0.1
BACKING_ATTEMPTS = 2  # backing regenerated (new seed) if its key doesn't match
CALL_ATTEMPTS = 4     # passes over the call phrases; each retry regenerates only the phrases that failed
MIN_CALL_RMS = 0.04   # a call phrase quieter than this counts as missing
SEED_STEP = 7919      # seed offset between attempts
TAIL_PAD = 0.5        # seconds generated past the loop end and trimmed off
PLAY_BARS = 8

_INSTRUMENT_ALIASES = {"saxophone": "sax", "vocal": "voice", "vocals": "voice", "keys": "piano", "drum": "drums"}


# ---------- Request -> spec ----------

def _as_list(value) -> Tuple[str, ...]:
    if not value:
        return ()
    items = value.split(",") if isinstance(value, str) else value
    return tuple(s.strip() for s in items if s and s.strip())


def _number(data: dict, name: str, default=None, cast=float):
    value = data.get(name, default)
    if value is None or value == "":
        return default
    try:
        return cast(value)
    except (TypeError, ValueError):
        raise LoopError(f"{name} must be a number, got {value!r}")


def spec_from_params(data: dict) -> LoopSpec:
    """Parse the start page's sessionParams (query string or JSON body). Raises LoopError on bad input."""
    instrument = str(data.get("instrument") or "").strip().lower()
    instrument = _INSTRUMENT_ALIASES.get(instrument, instrument)
    mode = str(data.get("mode") or "play").lower()
    if mode not in ("play", "call"):
        raise LoopError(f"mode must be 'play' or 'call', got {mode!r}")

    grid = Grid(_number(data, "tempo", 100), Key.parse(str(data.get("key") or "C major")))
    artists, genres = _as_list(data.get("artists")), _as_list(data.get("genres"))
    call = None
    if mode == "call":
        if instrument not in INSTRUMENTS:
            raise LoopError(f"call mode needs one of these instruments: {', '.join(INSTRUMENTS)}; got {instrument!r}")
        bars = _number(data, "bars", 2, int)
        variations = _number(data, "variations", None, int) or default_variations(bars if bars in (1, 2, 4) else 2)
        call = CallPattern(bars, instrument, variations)

    seed = _number(data, "seed", None, int)
    spec = LoopSpec(
        style=backing_prompt(grid, instrument, artists, genres, data.get("prompt") or None),
        grid=grid, instrument=instrument, call=call, bars=PLAY_BARS,
        seed=seed if seed is not None else random.randrange(2 ** 31),
    )
    spec.validate()
    return spec


# ---------- Audio helpers ----------

def _samples(seconds: float, sr: int) -> int:
    return int(round(seconds * sr))


def call_envelope(n: int, sr: int, calls: Sequence[Region], fade: float = FADE_SECONDS) -> np.ndarray:
    """1 inside call regions (with short fades at the edges), exactly 0 everywhere else."""
    env = np.zeros(n, dtype=np.float32)
    for r in calls:
        a, b = _samples(r.start, sr), min(n, _samples(r.end, sr))
        env[a:b] = 1.0
        f = min(_samples(fade, sr), (b - a) // 2)
        if f:
            ramp = np.linspace(0.0, 1.0, f, dtype=np.float32)
            env[a:a + f] = ramp
            env[b - f:b] = ramp[::-1]
    return env


def mix(backing: np.ndarray, call: Optional[np.ndarray]) -> np.ndarray:
    out = backing * BACKING_GAIN + (call * CALL_GAIN if call is not None else 0)
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    return (out * (PEAK / peak)).astype(np.float32) if peak > 0 else out.astype(np.float32)


def _mono(audio: np.ndarray) -> np.ndarray:
    return audio.mean(axis=0) if audio.ndim == 2 else audio


def _match_channels(audio: np.ndarray, channels: int) -> np.ndarray:
    if audio.shape[0] == channels:
        return audio
    return np.repeat(_mono(audio)[None, :], channels, axis=0)


# ---------- Steps ----------

def _phrase_score(y: np.ndarray, sr: int, key: Key) -> Tuple[bool, float]:
    """(acceptable, key fit) for one call phrase; acceptable = in key and loud enough to hear.
    Compares so that any acceptable take beats any unacceptable one, then the higher fit wins."""
    y = _mono(y)
    fit = checks.key_fit(y, sr, key)
    return fit >= checks.MIN_KEY_FIT and checks.rms(y) >= MIN_CALL_RMS, fit


def generate_call_layer(spec: LoopSpec, backend: Backend, channels: int,
                        prompt: str) -> Tuple[np.ndarray, List[float], int, float]:
    """The call layer, [channels, loop samples], built from the call regions only (gaps exactly silent), plus each
    phrase's key fit, the passes used, and the worst gap leak seen (local: loudest gap RMS / mean call RMS in the
    model's raw output; API: 0, phrases are placed). Off-key or silent phrases are regenerated with a new seed,
    keeping the best take of each."""
    sr, n = backend.sample_rate, _samples(spec.seconds, backend.sample_rate)
    calls = spec.call.calls(spec.grid)
    spans = [(_samples(r.start, sr), min(n, _samples(r.end, sr))) for r in calls]
    layer = np.zeros((channels, n), dtype=np.float32)
    best = [(False, -1.0)] * len(calls)  # (acceptable, fit) of the take kept for each phrase
    todo = list(range(len(calls)))
    attempt, leak = 0, 0.0
    while todo and attempt < CALL_ATTEMPTS:
        seed = spec.seed + 1 + attempt * SEED_STEP
        if backend.max_regions is None:
            # Local: inpaint every phrase still to do in one pass, on a silent source; unmasked audio stays silent.
            out = backend.inpaint(np.zeros((channels, n), dtype=np.float32),
                                  [(calls[i].start, calls[i].end) for i in todo], prompt, seed, CALL_CFG)
            takes = {i: out[:, spans[i][0]:spans[i][1]] for i in todo}
            leak = max(leak, checks.gap_ratio(_mono(out), sr, [calls[i] for i in todo], spec.call.gaps(spec.grid)))
        else:
            # API: inpaint is one region per request and costly, so make each phrase on its own and place it.
            takes = {}
            for i in todo:
                r = calls[i]
                phrase = _match_channels(backend.text_to_audio(prompt, r.end - r.start, seed + r.variation, CALL_CFG),
                                         channels)
                takes[i] = phrase[:, :spans[i][1] - spans[i][0]]
        for i, take in takes.items():
            score = _phrase_score(take, sr, spec.grid.key)
            if score > best[i]:  # acceptable beats not, then higher fit
                a, b = spans[i]
                layer[:, a:a + take.shape[1]] = take
                layer[:, a + take.shape[1]:b] = 0
                best[i] = score
        attempt += 1
        todo = [i for i in todo if not best[i][0]]
    return layer, [round(f, 3) for _, f in best], attempt, leak


def generate_backing(spec: LoopSpec, backend: Backend) -> Tuple[np.ndarray, "checks.KeyCheck", int]:
    """The backing loop; regenerated with a new seed if it isn't in the asked key (keeps the best fit)."""
    best = None
    for attempt in range(BACKING_ATTEMPTS):
        # The model ends clips with up to ~0.1 s of silence, which drops out at every loop repeat: generate a little
        # extra and keep exactly the loop length.
        audio = backend.text_to_audio(spec.style.prompt, spec.seconds + TAIL_PAD, spec.seed + attempt * SEED_STEP,
                                      BACKING_CFG)[:, :_samples(spec.seconds, backend.sample_rate)]
        key = checks.check_key(audio, backend.sample_rate, spec.grid.key)
        if best is None or (key.matches, key.fit) > (best[1].matches, best[1].fit):
            best = (audio, key, attempt + 1)
        if key.matches:
            break
    return best[0], best[1], attempt + 1


def check_loop(spec: LoopSpec, sr: int, backing: np.ndarray, gap_leak: Optional[float],
               key: "checks.KeyCheck") -> LoopCheck:
    y = _mono(backing)
    target = spec.grid.bpm
    bpm = checks.detect_bpm(y, sr, target)
    check = LoopCheck(
        bpm_found=round(bpm, 1) if bpm else None,
        bpm_ok=abs(bpm - target) / target <= BPM_TOLERANCE if bpm else None,
        key_found=str(key.found), key_ok=key.matches, key_fit=round(key.fit, 3),
    )
    if gap_leak is not None:
        check.gap_ratio, check.gaps_ok = round(gap_leak, 4), gap_leak < GAP_RATIO_MAX
    return check


def _warnings_for(check: LoopCheck, spec: LoopSpec) -> List[str]:
    out = []
    if check.bpm_ok is False:
        out.append(f"Tempo check: found {check.bpm_found} BPM, asked for {spec.grid.bpm:g}.")
    if check.key_ok is False:
        out.append(f"Key check: backing sounds like {check.key_found}, asked for {spec.grid.key} "
                   f"(after {check.backing_attempts} tries).")
    if check.calls_in_key is False:
        off = [i + 1 for i, f in enumerate(check.call_key_fits) if f < checks.MIN_KEY_FIT]
        out.append(f"Key check: call {', '.join(map(str, off))} still off key after {check.call_attempts} tries "
                   f"(fits {check.call_key_fits}, need {checks.MIN_KEY_FIT}).")
    if check.gaps_ok is False:
        out.append(f"The model played into the call gaps (ratio {check.gap_ratio}); only the call regions are kept.")
    return out


def _save(path: Path, audio: np.ndarray, sr: int) -> str:
    import soundfile as sf

    sf.write(str(path), audio.T, sr, subtype="PCM_16")
    return str(path)


def _render(spec: LoopSpec, backend: Backend, out_dir: Path, timings: dict) -> Loop:
    """Generate, check and save one loop with one backend (never mixes backends)."""
    sr = backend.sample_rate
    prompts = {"backing": spec.style.prompt}

    t = time.perf_counter()
    backing, backing_key, backing_attempts = generate_backing(spec, backend)
    timings["backing"] = time.perf_counter() - t

    call = None
    call_fits = call_attempts = leak = None
    if spec.call:
        prompts["call"] = call_prompt(spec.call, spec.grid)
        t = time.perf_counter()
        call, call_fits, call_attempts, leak = generate_call_layer(spec, backend, backing.shape[0], prompts["call"])
        call = call * call_envelope(call.shape[1], sr, spec.call.calls(spec.grid))[None, :]  # 20 ms edge fades
        timings["call"] = time.perf_counter() - t

    t = time.perf_counter()
    check = check_loop(spec, sr, backing, leak, backing_key)
    check.backing_attempts = backing_attempts
    if spec.call:
        check.call_key_fits, check.call_attempts = call_fits, call_attempts
        check.calls_in_key = all(f >= checks.MIN_KEY_FIT for f in call_fits)
    timings["checks"] = time.perf_counter() - t

    t = time.perf_counter()
    loop_id = uuid.uuid4().hex[:12]
    folder = out_dir / loop_id
    folder.mkdir(parents=True, exist_ok=True)
    loop = Loop(
        id=loop_id, spec=spec, backend=backend.name, sample_rate=sr, seconds=backing.shape[1] / sr,
        backing_path=_save(folder / "backing.wav", backing, sr),
        call_path=_save(folder / "call.wav", call, sr) if call is not None else None,
        mix_path=_save(folder / "mix.wav", mix(backing, call), sr),
        calls=spec.call.calls(spec.grid) if spec.call else [],
        gaps=spec.call.gaps(spec.grid) if spec.call else [],
        prompts=prompts, check=check, warnings=_warnings_for(check, spec), timings=timings,
    )
    timings["save"] = time.perf_counter() - t
    return loop


def generate_loop(spec: LoopSpec, preference: Optional[str] = None, out_dir: Optional[Path] = None,
                  choose: Optional[Callable[..., Backend]] = None,
                  api_fallback: Optional[Callable[[], Backend]] = None) -> Loop:
    """One loop. With backend auto, a local failure partway through redoes the whole loop on the API
    (if STABILITY_API_KEY is set), so a loop never mixes backends."""
    out_dir = Path(out_dir or OUTPUT_DIR)
    warnings: List[str] = []
    timings: dict = {}
    pref = (preference or os.getenv("STABLE_AUDIO_BACKEND") or "auto").lower()
    if pref not in ("auto", "local", "api"):
        raise LoopError(f"backend must be auto, local or api, got {pref!r}")

    t = time.perf_counter()
    backend = (choose or choose_backend)(pref, warnings)
    timings["load"] = time.perf_counter() - t
    try:
        loop = _render(spec, backend, out_dir, timings)
    except LoopError:
        raise
    except Exception as e:
        if backend.name != "local" or pref != "auto" or not os.getenv("STABILITY_API_KEY"):
            raise
        warnings.append(f"Local generation failed ({e}); redid the whole loop on the Stability API.")
        timings = {"load": timings["load"]}
        loop = _render(spec, (api_fallback or ApiBackend)(), out_dir, timings)
    loop.warnings = warnings + loop.warnings
    return loop
