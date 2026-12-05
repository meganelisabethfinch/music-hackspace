"""Turn the start page's settings into one seamless backing loop, plus optional calls.

Call mode: the player's own instrument plays a phrase, then the band plays on alone for the same length while the
player answers. `variations` different calls take turns, then the loop (and the calls) repeat.

Order: 1) the backing loop from the start page's prompt; 2) the calls made FROM that backing (local model: the
backing goes back in and the call bars are regenerated with a lead, so the calls follow the band's chords, key and
groove; only that lead is kept (stem-separated) and added over the original backing, which is untouched in every bar).
"""
import os
import random
import time
import uuid
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np

from scripts import call_response

from . import checks
from .backends import ApiBackend, Backend, choose_backend
from .prompts import INSTRUMENTS, backing_prompt, call_prompt
from .types import CallPattern, Grid, Key, Loop, LoopCheck, LoopError, LoopSpec, Region, default_variations

OUTPUT_DIR = Path(__file__).resolve().parents[2] / "audio" / "loops"  # served by /media

BACKING_CFG = 1.0
CALL_CFG = 3.0
BACKING_GAIN, CALL_GAIN, PEAK = 0.6, 1.0, 0.95
LEAD_GAIN = 1.5       # local: separated lead over the untouched backing (louder than the model plays it)
FADE_SECONDS = 0.02
BPM_TOLERANCE = 0.04  # within 4% of the target counts as on tempo
BACKING_ATTEMPTS = 3  # backing regenerated (new seed) if its key is wrong or it fades out
CALL_ATTEMPTS = 4     # passes over the calls; each retry regenerates only the calls that failed
MIN_CALL_RMS = 0.04   # API: a call phrase quieter than this counts as missing
MIN_ADDED_RMS = 0.02  # local: a call bar must change the backing at least this much (the lead was added)
KEY_FIT_SLACK = 0.1   # local: a call bar passes if its key fit is within this of the backing's in the same bars
SEED_STEP = 7919      # seed offset between attempts
TAIL_BARS = 2         # bars generated past the loop end and cut off: the model fades out near the end it was given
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


def _normalise(audio: np.ndarray) -> np.ndarray:
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    return (audio * (PEAK / peak)).astype(np.float32) if peak > 0 else audio.astype(np.float32)


def mix(backing: np.ndarray, call: Optional[np.ndarray]) -> np.ndarray:
    """A separate call layer over the backing, peak-normalised (API path)."""
    return _normalise(backing * BACKING_GAIN + (call * CALL_GAIN if call is not None else 0))


def _mono(audio: np.ndarray) -> np.ndarray:
    return audio.mean(axis=0) if audio.ndim == 2 else audio


def _match_channels(audio: np.ndarray, channels: int) -> np.ndarray:
    if audio.shape[0] == channels:
        return audio
    return np.repeat(_mono(audio)[None, :], channels, axis=0)


# ---------- Steps ----------

def _phrase_score(y: np.ndarray, sr: int, key: Key) -> Tuple[bool, float]:
    """API phrases: (acceptable, key fit); acceptable = in key and loud enough to hear.
    Compares so that any acceptable take beats any unacceptable one, then the higher fit wins."""
    y = _mono(y)
    fit = checks.key_fit(y, sr, key)
    return fit >= checks.MIN_KEY_FIT and checks.rms(y) >= MIN_CALL_RMS, fit


def generate_calls_on_backing(spec: LoopSpec, backend: Backend, backing: np.ndarray,
                              prompt: str) -> Tuple[np.ndarray, List[float], int]:
    """Local: the backing with the calls in it, made by scripts/call_response.py's call_bars. The backing goes back
    into the model, the call bars are regenerated with a lead, and only the separated lead is added over the backing.
    Calls that are off key (compared with the scale and with the backing's own key fit in those bars) or whose lead is
    missing (the model played another instrument, so the stem is near silent: MIN_ADDED_RMS) are
    regenerated alone, in context, with a new seed.
    Returns (backing with calls, key fit per call, passes used). Outside the call bars it is exactly the backing, and
    inside them it is the backing plus the lead."""
    sr, n = backend.sample_rate, backing.shape[1]
    calls = spec.call.calls(spec.grid)
    spans = [(_samples(r.start, sr), min(n, _samples(r.end, sr))) for r in calls]
    current = backing.copy()
    lead = call_response.demucs_lead(INSTRUMENTS[spec.call.instrument][0])  # keep only the lead; backing untouched
    best = [(False, -1.0)] * len(calls)
    todo, attempt = list(range(len(calls))), 0
    while todo and attempt < CALL_ATTEMPTS:
        out = call_response.call_bars(backend.inpaint, current, sr, [(calls[i].start, calls[i].end) for i in todo],
                                      prompt, spec.seed + 1 + attempt * SEED_STEP, CALL_CFG, LEAD_GAIN, lead)
        for i in todo:
            a, b = spans[i]
            take, base = out[:, a:b], backing[:, a:b]
            fit = checks.key_fit(_mono(take), sr, spec.grid.key)
            base_fit = checks.key_fit(_mono(base), sr, spec.grid.key)
            ok = (fit >= checks.MIN_KEY_FIT or fit >= base_fit - KEY_FIT_SLACK) and \
                checks.rms(_mono(take - base)) >= MIN_ADDED_RMS
            if (ok, fit) > best[i]:
                current[:, a:b] = take
                best[i] = (ok, fit)
        attempt += 1
        todo = [i for i in todo if not best[i][0]]
    env = call_envelope(n, sr, calls)[None, :]  # 20 ms crossfades into and out of each call
    return current * env + backing * (1 - env), [round(f, 3) for _, f in best], attempt


def generate_call_phrases(spec: LoopSpec, backend: Backend, channels: int,
                          prompt: str) -> Tuple[np.ndarray, List[float], int]:
    """API: a separate call layer (silent outside the call bars). Inpaint is one region per request and costly
    (~270 credits), so each phrase is made on its own and placed in code; off-key or silent phrases are remade."""
    sr, n = backend.sample_rate, _samples(spec.seconds, backend.sample_rate)
    calls = spec.call.calls(spec.grid)
    spans = [(_samples(r.start, sr), min(n, _samples(r.end, sr))) for r in calls]
    layer = np.zeros((channels, n), dtype=np.float32)
    best = [(False, -1.0)] * len(calls)
    todo, attempt = list(range(len(calls))), 0
    while todo and attempt < CALL_ATTEMPTS:
        seed = spec.seed + 1 + attempt * SEED_STEP
        for i in todo:
            r = calls[i]
            a, b = spans[i]
            take = _match_channels(backend.text_to_audio(prompt, r.end - r.start, seed + r.variation, CALL_CFG),
                                   channels)[:, :b - a]
            score = _phrase_score(take, sr, spec.grid.key)
            if score > best[i]:
                layer[:, a:a + take.shape[1]] = take
                layer[:, a + take.shape[1]:b] = 0
                best[i] = score
        attempt += 1
        todo = [i for i in todo if not best[i][0]]
    return layer * call_envelope(n, sr, calls)[None, :], [round(f, 3) for _, f in best], attempt


def generate_backing(spec: LoopSpec, backend: Backend) -> Tuple[np.ndarray, "checks.KeyCheck", bool, int]:
    """The backing loop. The model writes an ending (fade or stop) near the length it is given, so it is asked for
    TAIL_BARS extra bars that are cut off. Regenerated with a new seed if the key is wrong or it still fades out.
    Returns (audio, key check, tail ok, attempts)."""
    n = _samples(spec.seconds, backend.sample_rate)
    extra = spec.grid.seconds(TAIL_BARS)
    best = None
    for attempt in range(BACKING_ATTEMPTS):
        audio = backend.text_to_audio(spec.style.prompt, spec.seconds + extra, spec.seed + attempt * SEED_STEP,
                                      BACKING_CFG)[:, :n]
        key = checks.check_key(audio, backend.sample_rate, spec.grid.key)
        tail_ok = not checks.fades_out(audio, backend.sample_rate, spec.grid.bar_seconds)
        score = (key.matches and tail_ok, tail_ok, key.matches, key.fit)
        if best is None or score > best[0]:
            best = (score, audio, key, tail_ok)
        if key.matches and tail_ok:
            break
    _, audio, key, tail_ok = best
    return audio, key, tail_ok, attempt + 1


def _calls_passed(spec: LoopSpec, sr: int, backing: np.ndarray, heard: np.ndarray, fits: List[float],
                  in_context: bool) -> bool:
    """Same rule the generators retry on: in key (scale fit, or for calls on the backing, close to the backing's own
    fit in those bars)."""
    if not in_context:
        return all(f >= checks.MIN_KEY_FIT for f in fits)
    out = []
    for r, f in zip(spec.call.calls(spec.grid), fits):
        base = backing[:, _samples(r.start, sr):_samples(r.end, sr)]
        out.append(f >= checks.MIN_KEY_FIT or f >= checks.key_fit(_mono(base), sr, spec.grid.key) - KEY_FIT_SLACK)
    return all(out)


def check_loop(spec: LoopSpec, sr: int, backing: np.ndarray, key: "checks.KeyCheck") -> LoopCheck:
    y = _mono(backing)
    target = spec.grid.bpm
    bpm = checks.detect_bpm(y, sr, target)
    check = LoopCheck(
        bpm_found=round(bpm, 1) if bpm else None,
        bpm_ok=abs(bpm - target) / target <= BPM_TOLERANCE if bpm else None,
        key_found=str(key.found), key_ok=key.matches, key_fit=round(key.fit, 3),
    )
    return check


def _warnings_for(check: LoopCheck, spec: LoopSpec) -> List[str]:
    out = []
    if check.bpm_ok is False:
        out.append(f"Tempo check: found {check.bpm_found} BPM, asked for {spec.grid.bpm:g}.")
    if check.key_ok is False:
        out.append(f"Key check: backing sounds like {check.key_found}, asked for {spec.grid.key} "
                   f"(after {check.backing_attempts} tries).")
    if check.calls_in_key is False:
        out.append(f"Key check: some calls are still off key after {check.call_attempts} tries "
                   f"(key fits {check.call_key_fits}).")
    if check.tail_ok is False:
        out.append(f"The backing fades out in its last bar (after {check.backing_attempts} tries); the loop dips there.")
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
    backing, backing_key, tail_ok, backing_attempts = generate_backing(spec, backend)
    timings["backing"] = time.perf_counter() - t

    call = None
    heard = backing  # what the player hears
    call_fits = call_attempts = None
    if spec.call:
        t = time.perf_counter()
        if backend.max_regions is None:  # local: calls made on the backing itself
            prompts["call"] = call_response.lead_prompt(INSTRUMENTS[spec.call.instrument][0], spec.grid.bpm,
                                                        spec.grid.key)
            heard, call_fits, call_attempts = generate_calls_on_backing(spec, backend, backing, prompts["call"])
            call = heard - backing  # exactly the separated lead (x LEAD_GAIN); the backing is untouched
        else:  # API: separate phrases placed on the grid
            prompts["call"] = call_prompt(spec.call, spec.grid)
            call, call_fits, call_attempts = generate_call_phrases(spec, backend, backing.shape[0], prompts["call"])
            heard = backing * BACKING_GAIN + call * CALL_GAIN
        timings["call"] = time.perf_counter() - t

    t = time.perf_counter()
    check = check_loop(spec, sr, backing, backing_key)
    check.backing_attempts, check.tail_ok = backing_attempts, tail_ok
    if spec.call:
        check.call_key_fits, check.call_attempts = call_fits, call_attempts
        check.calls_in_key = _calls_passed(spec, sr, backing, heard, call_fits, backend.max_regions is None)
    timings["checks"] = time.perf_counter() - t

    t = time.perf_counter()
    loop_id = uuid.uuid4().hex[:12]
    folder = out_dir / loop_id
    folder.mkdir(parents=True, exist_ok=True)
    loop = Loop(
        id=loop_id, spec=spec, backend=backend.name, sample_rate=sr, seconds=backing.shape[1] / sr,
        backing_path=_save(folder / "backing.wav", backing, sr),
        call_path=_save(folder / "call.wav", call, sr) if call is not None else None,
        mix_path=_save(folder / "mix.wav", _normalise(heard), sr),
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
