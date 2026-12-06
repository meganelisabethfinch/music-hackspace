"""Turn the start page's settings into one seamless backing loop, plus optional calls.

Sections (the start page's Transitions): each section is its own loop (a steady groove, generated separately with
its own seed), repeated for the section's length; the last bars of each section are inpainted into a transition to
the next, and the last section leads back into the first, so the whole track still loops seamlessly.

Call mode: the player's own instrument plays a phrase, then the band plays on alone for the same length while the
player answers. `variations` different calls take turns, then the loop (and the calls) repeat.

Order: 1) the backing loop from the start page's prompt, without the player's instrument; 2) the calls: the player's
instrument alone, as one solo take as long as the loop (a Stable Audio 3 `TrackType: Instrument` stem in the loop's key and
tempo), cut into the call bars on note boundaries (notes.py) and laid over the backing, which is untouched in every bar.
Every call is a different stretch of the one take, so the calls differ. The same on both backends: text-to-audio only.
"""
import os
import random
import time
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np

from . import checks, notes
from .backends import ApiBackend, Backend, choose_backend
from .prompts import INSTRUMENTS, backing_prompt, band, call_band, call_prompt
from .types import (MAX_SECTIONS, CallPattern, Grid, Key, Loop, LoopCheck, LoopError, LoopSpec, Region,
                    default_variations)

OUTPUT_DIR = Path(__file__).resolve().parents[2] / "audio" / "loops"  # served by /media

BACKING_CFG = 1.0
SOLO_CFG = 1.0        # the stem prompt is followed at 1; higher values only help the base models
PEAK = 0.95
CALL_LEVEL = 1.2      # the calls' level over the backing's in the call bars (1 = as loud as the band)
FADE_SECONDS = 0.02
BPM_TOLERANCE = 0.04  # within 4% of the target counts as on tempo (the warning)
TEMPO_ACCEPT = 0.02   # a backing or a solo take further from the target than this is made again: the calls are cut on the
                      # target's bar grid, and a take that drifts from it falls out of step with the backing's beat
TEMPO_SEARCH = 0.12   # how far from the target the tempo is looked for
BACKING_ATTEMPTS = 3  # backing regenerated (new seed) if its key is wrong or it fades out
CALL_ATTEMPTS = 4     # solo takes tried; each new take (new seed) is used only for the calls that failed
MIN_CALL_RMS = 0.04   # a call quieter than this counts as missing
CALL_FADE_IN, CALL_FADE_OUT = 0.008, 0.025  # seconds, at the note-aligned cuts
SEED_STEP = 7919      # seed offset between attempts
TAIL_BARS = 2         # bars generated past the loop end and cut off: the model fades out near the end it was given
PLAY_BARS = 8
DEFAULT_LENGTH_MINUTES = 5.0
SECTION_SEED_STEP = 104729  # seed offset between sections, so each section is a different take
TRANSITION_BARS = 2         # the last bars of each section are inpainted into a transition to the next
CONTEXT_BARS = 4            # bars either side of a transition the model hears while inpainting it
TRANSITION_CFG = BACKING_CFG

_INSTRUMENT_ALIASES = {"saxophone": "sax", "vocal": "voice", "vocals": "voice", "keys": "piano", "drum": "drums"}


# ---------- Request -> spec ----------

def random_key(seed: int) -> Key:
    """The key when none is asked for: picked from the seed, so the same seed gives the same key. It goes into the
    backing's prompt and the calls', and the checks use it, as if it had been chosen."""
    rng = random.Random(seed)
    return Key(rng.randrange(12), rng.choice(("major", "minor")))


def plan_sections(grid: Grid, loop_bars: int, transitions: int, length_minutes: float) -> Tuple[int, int]:
    """Older start pages: Transitions (a new section every N bars, 0 = none) and Length (minutes) -> (sections,
    bars per section). The start page now sends sections and section_bars itself. A section is a whole number of loops, at least N bars. As many sections as fit the length
    (at least 2 when transitions are on, at most MAX_SECTIONS); the track then repeats."""
    if transitions <= 0:
        return 1, loop_bars
    section_bars = -(-transitions // loop_bars) * loop_bars
    fit = round(length_minutes * 60 / grid.seconds(section_bars))
    return min(MAX_SECTIONS, max(2, fit)), section_bars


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


def _section_bars(data, default: int) -> int:
    return max(1, _number(data, "section_bars", default, int))


def _style_settings(data):
    """What the backing's prompt is made from: (instrument, seed, key as asked or "", grid, artists, genres). With
    no key asked for, one is picked from the seed."""
    instrument = str(data.get("instrument") or "").strip().lower()
    instrument = _INSTRUMENT_ALIASES.get(instrument, instrument)
    seed = _number(data, "seed", None, int)
    if seed is None:
        seed = random.randrange(2 ** 31)
    key = str(data.get("key") or "").strip()  # none: any key will do, so one is picked
    grid = Grid(_number(data, "tempo", 100), Key.parse(key) if key else random_key(seed))
    return instrument, seed, key, grid, _as_list(data.get("artists")), _as_list(data.get("genres"))


def prompt_preview(data) -> dict:
    """The prompt and band the start page shows: the same text the loop will be generated from (send the same seed
    to /api/loops, and a randomly picked key is the same too)."""
    instrument, _, _, grid, artists, genres = _style_settings(data)
    for_calls = str(data.get("mode") or "").lower() == "call"
    parts = call_band if for_calls else band
    return {"prompt": backing_prompt(grid, instrument, artists, genres, for_calls=for_calls).prompt,
            "band": parts(instrument, genres),
            "key": str(grid.key)}


def spec_from_params(data: dict) -> LoopSpec:
    """Parse the start page's sessionParams (query string or JSON body). Raises LoopError on bad input."""
    instrument, seed, key, grid, artists, genres = _style_settings(data)
    mode = str(data.get("mode") or "play").lower()
    if mode not in ("play", "call"):
        raise LoopError(f"mode must be 'play' or 'call', got {mode!r}")

    prompt = data.get("prompt") or None  # text instead of the settings' prompt (the API; older start-page links)
    if prompt and not key:  # then it has no key: add the one picked (the calls use it too)
        prompt = f"{prompt}, {grid.key}"
    call = None
    if mode == "call":
        if instrument not in INSTRUMENTS:
            raise LoopError(f"call mode needs one of these instruments: {', '.join(INSTRUMENTS)}; got {instrument!r}")
        bars = _number(data, "bars", 2, int)
        variations = _number(data, "variations", None, int) or default_variations(bars if bars in (1, 2, 4) else 2)
        if data.get("sections") not in (None, ""):
            # As many different calls as fit a section: 4-bar trading in 8-bar sections is one exchange (4 bars
            # call, 4 bars you), so one call, not two.
            exchanges = max(1, _section_bars(data, 2 * bars) // (2 * bars))
            variations = max(v for v in range(1, variations + 1) if exchanges % v == 0)
        call = CallPattern(bars, instrument, variations)

    loop_bars = call.cycle_bars if call else PLAY_BARS
    if data.get("sections") not in (None, ""):  # the start page: N sections of section_bars bars each
        sections = _number(data, "sections", 1, int)
        section_bars = -(-_section_bars(data, loop_bars) // loop_bars) * loop_bars  # whole loops
    else:
        sections, section_bars = plan_sections(grid, loop_bars, _number(data, "transitions", 0, int),
                                               _number(data, "length", DEFAULT_LENGTH_MINUTES))
    spec = LoopSpec(
        style=backing_prompt(grid, instrument, artists, genres, prompt, for_calls=call is not None),
        grid=grid, instrument=instrument, call=call, bars=PLAY_BARS,
        seed=seed,
        sections=sections, section_bars=section_bars,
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


def _mono(audio: np.ndarray) -> np.ndarray:
    return audio.mean(axis=0) if audio.ndim == 2 else audio


def _match_channels(audio: np.ndarray, channels: int) -> np.ndarray:
    if audio.shape[0] == channels:
        return audio
    return np.repeat(_mono(audio)[None, :], channels, axis=0)


# ---------- Steps ----------

def _fade(n: int, fade_in: int, fade_out: int) -> np.ndarray:
    env = np.ones(n, dtype=np.float32)
    fade_in, fade_out = min(fade_in, n // 2), min(fade_out, n // 2)
    if fade_in:
        env[:fade_in] = np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
    if fade_out:
        env[n - fade_out:] = np.linspace(1.0, 0.0, fade_out, dtype=np.float32)
    return env


@dataclass
class Calls:
    layer: np.ndarray    # the calls only, silent outside them, at CALL_LEVEL times the backing's level there
    fits: List[float]    # key fit per call
    attempts: int        # solo takes used
    clean: List[bool]    # per call: comes in on a note and ends without chopping one off
    on_tempo: List[bool]  # per call: its solo take is on the target tempo


def generate_calls(spec: LoopSpec, backend: Backend, backing: np.ndarray, prompt: str, key: Key) -> Calls:
    """The calls: one solo take of the player's instrument as long as the loop, cut into the call bars. The take plays on
    the same tempo grid as the backing but does not hear it, so a call is checked on its own: in key (not for drums),
    loud enough, cut on note boundaries (notes.cut_call: it comes in on a note and ends before one is chopped off), and
    from a take on the target tempo (the backing is made on it too, so the two stay in step).
    A call that fails is taken from a new solo take (new seed); each call keeps its best try. `key` is the key the
    backing plays in (lead_key), not necessarily the one asked for: the calls have to fit what they are heard over."""
    sr, n, channels = backend.sample_rate, backing.shape[1], backing.shape[0]
    calls = spec.call.calls(spec.grid)
    pitched = spec.call.instrument != "drums"
    extra = spec.grid.seconds(TAIL_BARS)  # the model writes an ending near the length it is given
    best = [(False, -1.0)] * len(calls)
    placed: List[Optional[Tuple[int, np.ndarray]]] = [None] * len(calls)
    clean, tempo = [False] * len(calls), [False] * len(calls)
    todo, attempt = list(range(len(calls))), 0
    while todo and attempt < CALL_ATTEMPTS:
        solo = _match_channels(backend.text_to_audio(prompt, spec.seconds + extra, spec.seed + 1 + attempt * SEED_STEP,
                                                     SOLO_CFG)[:, :n], channels)
        y = _mono(solo)
        take_on_tempo = on_tempo(y, sr, spec.grid.bpm)
        starts = notes.note_starts(y, sr)
        for i in todo:
            cut = notes.cut_call(y, sr, calls[i].start, calls[i].end, starts)
            a, b = _samples(cut.start, sr), min(n, _samples(cut.end, sr))
            take = solo[:, a:b]
            fit = checks.key_fit(_mono(take), sr, key)
            cut_clean = cut.start_clean and cut.end_clean
            ok = (fit >= checks.MIN_KEY_FIT or not pitched) and checks.rms(_mono(take)) >= MIN_CALL_RMS \
                and cut_clean and take_on_tempo
            if (ok, fit) > best[i]:
                placed[i] = (a, take * _fade(b - a, _samples(CALL_FADE_IN, sr), _samples(CALL_FADE_OUT, sr))[None, :])
                best[i], clean[i], tempo[i] = (ok, fit), cut_clean, take_on_tempo
        attempt += 1
        todo = [i for i in todo if not best[i][0]]
    kept = [p for p in placed if p is not None]
    layer = np.zeros((channels, n), dtype=np.float32)
    for a, take in kept:
        layer[:, a:a + take.shape[1]] = take
    held = np.concatenate([layer[:, a:a + t.shape[1]] for a, t in kept], axis=1)
    over = np.concatenate([backing[:, a:a + t.shape[1]] for a, t in kept], axis=1)
    layer *= CALL_LEVEL * checks.rms(_mono(over)) / (checks.rms(_mono(held)) + 1e-9)
    return Calls(layer, [round(f, 3) for _, f in best], attempt, clean, tempo)


def on_tempo(y: np.ndarray, sr: int, target: float) -> bool:
    """True if the audio's tempo is within TEMPO_ACCEPT of the target (or there is no beat to measure)."""
    bpm = checks.detect_bpm(_mono(y), sr, target, TEMPO_SEARCH)
    return bpm is None or abs(bpm - target) / target <= TEMPO_ACCEPT


def lead_key(spec: LoopSpec, backing: "checks.KeyCheck") -> Key:
    """The key the calls are made in: the one asked for if the backing plays in it (or its relative, the same notes),
    else the key the backing was found in. A lead in the asked-for key over a backing in another key clashes."""
    return spec.grid.key if backing.matches else backing.found


def generate_backing(spec: LoopSpec, backend: Backend) -> Tuple[np.ndarray, "checks.KeyCheck", bool, int]:
    """The backing loop. The model writes an ending (fade or stop) near the length it is given, so it is asked for
    TAIL_BARS extra bars that are cut off. Regenerated with a new seed if the key is wrong, it still fades out or its tempo
    is off the target (the calls are cut on the target's grid). Returns (audio, key check, tail ok, attempts)."""
    n = _samples(spec.seconds, backend.sample_rate)
    extra = spec.grid.seconds(TAIL_BARS)
    best = None
    for attempt in range(BACKING_ATTEMPTS):
        audio = backend.text_to_audio(spec.style.prompt, spec.seconds + extra, spec.seed + attempt * SEED_STEP,
                                      BACKING_CFG)[:, :n]
        key = checks.check_key(audio, backend.sample_rate, spec.grid.key)
        tail_ok = not checks.fades_out(audio, backend.sample_rate, spec.grid.bar_seconds)
        tempo_ok = on_tempo(audio, backend.sample_rate, spec.grid.bpm)
        score = (key.matches and tail_ok and tempo_ok, tail_ok, key.matches, tempo_ok, key.fit)
        if best is None or score > best[0]:
            best = (score, audio, key, tail_ok)
        if key.matches and tail_ok and tempo_ok:
            break
    _, audio, key, tail_ok = best
    return audio, key, tail_ok, attempt + 1


def check_loop(spec: LoopSpec, sr: int, backing: np.ndarray, key: "checks.KeyCheck") -> LoopCheck:
    y = _mono(backing)
    target = spec.grid.bpm
    bpm = checks.detect_bpm(y, sr, target, TEMPO_SEARCH)
    check = LoopCheck(
        bpm_found=round(bpm, 1) if bpm else None,
        bpm_ok=abs(bpm - target) / target <= BPM_TOLERANCE if bpm else None,
        key_found=str(key.found), key_ok=key.matches, key_fit=round(key.fit, 3),
    )
    return check


def _warnings_for(check: LoopCheck, spec: LoopSpec) -> List[str]:
    out = []
    if check.bpm_ok is False:
        out.append(f"Tempo check: found {check.bpm_found} BPM, asked for {spec.grid.bpm:g} "
                   f"(after {check.backing_attempts} tries).")
    if check.key_ok is False:
        lead = f"; the lead was made in {check.lead_key} to match it" if check.lead_key else ""
        out.append(f"Key check: backing sounds like {check.key_found}, asked for {spec.grid.key} "
                   f"(after {check.backing_attempts} tries){lead}.")
    if check.calls_in_key is False:
        out.append(f"Key check: some calls are still off key after {check.call_attempts} tries "
                   f"(key fits {check.call_key_fits} to {check.lead_key}).")
    if check.calls_on_tempo is False:
        out.append(f"Some calls come from a take that is not on {spec.grid.bpm:g} BPM after {check.call_attempts} tries, "
                   f"so they may drift against the backing.")
    if check.calls_clean is False:
        out.append(f"Some calls still start or end in the middle of a note after {check.call_attempts} tries.")
    if check.tail_ok is False:
        out.append(f"The backing fades out in its last bar (after {check.backing_attempts} tries); the loop dips there.")
    return out


def _save(path: Path, audio: np.ndarray, sr: int) -> str:
    import soundfile as sf

    sf.write(str(path), audio.T, sr, subtype="PCM_16")
    return str(path)


@dataclass
class _Part:
    """One section's loop: the backing, what the player hears (backing plus calls, not normalised), the call layer."""
    backing: np.ndarray
    heard: np.ndarray
    call: Optional[np.ndarray]
    check: LoopCheck


def _time(timings: dict, step: str, t0: float) -> None:
    timings[step] = timings.get(step, 0.0) + time.perf_counter() - t0


def _render_part(spec: LoopSpec, backend: Backend, timings: dict, prompts: dict) -> _Part:
    """Generate and check one loop (one section) with one backend."""
    sr = backend.sample_rate

    t = time.perf_counter()
    backing, backing_key, tail_ok, backing_attempts = generate_backing(spec, backend)
    _time(timings, "backing", t)

    call = None
    heard = backing  # what the player hears
    calls_made: Optional[Calls] = None
    if spec.call:
        t = time.perf_counter()
        key = lead_key(spec, backing_key)  # the backing may have come out in another key than the one asked for
        prompts["call"] = call_prompt(spec.call, replace(spec.grid, key=key), spec.style.genres)
        calls_made = generate_calls(spec, backend, backing, prompts["call"], key)
        call = calls_made.layer
        heard = backing + call  # the backing is untouched in every bar; the calls are added over it
        _time(timings, "call", t)

    t = time.perf_counter()
    check = check_loop(spec, sr, backing, backing_key)
    check.backing_attempts, check.tail_ok = backing_attempts, tail_ok
    if spec.call:
        check.call_key_fits, check.call_attempts = calls_made.fits, calls_made.attempts
        if spec.call.instrument != "drums":  # drums have no key
            check.lead_key = str(key)
            check.calls_in_key = all(f >= checks.MIN_KEY_FIT for f in calls_made.fits)
        check.calls_clean, check.calls_on_tempo = all(calls_made.clean), all(calls_made.on_tempo)
    _time(timings, "checks", t)
    return _Part(backing, heard, call, check)


# ---------- Sections and transitions ----------

def _shift(region: Region, grid: Grid, bars: int) -> Region:
    return replace(region, start=region.start + grid.seconds(bars), end=region.end + grid.seconds(bars),
                   bars=(region.bars[0] + bars, region.bars[1] + bars))


def section_regions(spec: LoopSpec) -> List[Region]:
    n = spec.bars_per_section
    return [Region(spec.grid.seconds(i * n), spec.grid.seconds((i + 1) * n), (i * n + 1, (i + 1) * n), i)
            for i in range(spec.sections)]


def transition_regions(spec: LoopSpec) -> List[Region]:
    """The last TRANSITION_BARS of each section, inpainted to lead into the next (the last section leads back into
    the first, so the whole track loops). None with a single section."""
    if spec.sections < 2:
        return []
    return [replace(s, start=spec.grid.seconds(s.bars[1] - TRANSITION_BARS), bars=(s.bars[1] - TRANSITION_BARS + 1,
                                                                                 s.bars[1]))
            for s in section_regions(spec)]


def inpaint_transition(spec: LoopSpec, backend: Backend, track: np.ndarray, region: Region, seed: int) -> np.ndarray:
    """New audio for one transition. The model gets a window of the track, CONTEXT_BARS either side of the
    transition (wrapping round from the end to the start of the track), and regenerates only the transition, so
    it leads out of one section into the next. A short window keeps within the model's length limit, and is one
    region per request (all the API takes)."""
    sr, total = backend.sample_rate, track.shape[1]
    a, b = _samples(region.start, sr), min(total, _samples(region.end, sr))
    context = _samples(spec.grid.seconds(CONTEXT_BARS), sr)
    window = track[:, np.arange(a - context, b + context) % total]
    out = backend.inpaint(window, [(context / sr, (context + b - a) / sr)], spec.style.prompt, seed, TRANSITION_CFG)
    return out[:, context:context + b - a]


def join_sections(spec: LoopSpec, backend: Backend, backing: np.ndarray, heard: np.ndarray,
                  call: Optional[np.ndarray]) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray], List[Region]]:
    """Inpaint every transition (each from the untouched sections around it) and splice them in with short
    crossfades. During a transition the player hears the band only: no call."""
    sr, total = backend.sample_rate, backing.shape[1]
    regions = transition_regions(spec)
    filled = backing.copy()
    for j, r in enumerate(regions):
        a, b = _samples(r.start, sr), min(total, _samples(r.end, sr))
        filled[:, a:b] = inpaint_transition(spec, backend, backing, r, spec.seed + 3 + j * SECTION_SEED_STEP)
    env = call_envelope(total, sr, regions)[None, :]
    heard = filled * env + heard * (1 - env)
    call = call * (1 - env) if call is not None else None
    return filled * env + backing * (1 - env), heard, call, regions


def _render(spec: LoopSpec, backend: Backend, out_dir: Path, timings: dict) -> Loop:
    """Generate, check and save one track with one backend (never mixes backends): each section's loop, repeated to
    the section's length, then the transitions between sections."""
    sr = backend.sample_rate
    prompts = {"backing": spec.style.prompt}
    reps = spec.bars_per_section // spec.loop_bars
    parts = [_render_part(replace(spec, seed=spec.seed + i * SECTION_SEED_STEP), backend, timings, prompts)
             for i in range(spec.sections)]

    def track(name):
        if getattr(parts[0], name) is None:
            return None
        return np.concatenate([np.tile(getattr(p, name), (1, reps)) for p in parts], axis=1)

    backing, heard, call = track("backing"), track("heard"), track("call")
    transitions: List[Region] = []
    if spec.sections > 1:
        t = time.perf_counter()
        backing, heard, call, transitions = join_sections(spec, backend, backing, heard, call)
        prompts["transition"] = spec.style.prompt
        _time(timings, "transitions", t)

    # Calls and the player's bars, for every repeat of every section; a call inside a transition is gone.
    calls, gaps = [], []
    if spec.call:
        for k in range(spec.sections * reps):
            calls += [_shift(r, spec.grid, k * spec.loop_bars) for r in spec.call.calls(spec.grid)]
            gaps += [_shift(r, spec.grid, k * spec.loop_bars) for r in spec.call.gaps(spec.grid)]
        calls = [c for c in calls if not any(c.start < t.end and t.start < c.end for t in transitions)]

    warnings = []
    for i, p in enumerate(parts):
        prefix = f"Section {i + 1}: " if spec.sections > 1 else ""
        warnings += [prefix + w for w in _warnings_for(p.check, spec)]

    t = time.perf_counter()
    loop_id = uuid.uuid4().hex[:12]
    folder = out_dir / loop_id
    folder.mkdir(parents=True, exist_ok=True)
    loop = Loop(
        id=loop_id, spec=spec, backend=backend.name, sample_rate=sr, seconds=backing.shape[1] / sr,
        backing_path=_save(folder / "backing.wav", backing, sr),
        call_path=_save(folder / "call.wav", call, sr) if call is not None else None,
        mix_path=_save(folder / "mix.wav", _normalise(heard), sr),
        calls=calls, gaps=gaps, sections=section_regions(spec), transitions=transitions,
        prompts=prompts, check=parts[0].check, warnings=warnings, timings=timings,
    )
    _time(timings, "save", t)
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
