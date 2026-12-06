"""Player analysis: a recording + the start-page settings -> the player's style and their matches.

    from services.improv import analyse_take
    result = analyse_take("take.wav", root="D", mode="minor", tempo=100, artists=["Miles Davis"])

The result is plain JSON-able data (see docs/player-analysis.md for the format).
"""

from __future__ import annotations

import logging
import threading
import warnings

PITCH_CLASS = {"C": 0, "B#": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "Fb": 4, "E#": 5, "F": 5,
               "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11, "Cb": 11}

# Start-page instrument ids -> vocabulary tags (a weak hint; the sound decides the rest)
INSTRUMENTS = {"guitar": "guitar", "piano": "piano", "keys": "piano", "bass": "bass", "drums": "drums",
               "sax": "saxophone", "saxophone": "saxophone", "trumpet": "trumpet", "voice": "vocal",
               "violin": "violin", "flute": "flute"}
N_SIMILAR = 5  # how many "you sound like" artists

MODES = ("mirror", "stretch", "foil")


class AnalysisError(ValueError):
    """The recording could not be analysed (e.g. too few notes); safe to show to the user."""


def parse_key(key: str) -> tuple[str, str]:
    """The start page's key, "D minor" or "F# major" -> ("D", "minor"). A bare root means major."""
    root, _, mode = key.strip().partition(" ")
    if not root:
        raise AnalysisError("empty key")
    return root[0].upper() + root[1:], mode.strip() or "major"


def _scale(mode: str) -> str:
    from .features import SCALES

    mode = (mode or "major").lower().replace(" ", "_")
    if mode not in SCALES:
        raise AnalysisError(f"unknown mode {mode!r}; expected one of {sorted(SCALES)}")
    return mode


def analyse_take(audio_path: str, root: str = "C", mode: str = "major", tempo: float = 100,
                 artists: list[str] | None = None, genres: list[str] | None = None,
                 instrument: str | None = None, grid_start: float | None = None, latency: float = 0.0,
                 debug: bool = False, hero: str | None = None) -> dict:
    """Analyse one take and return the player's style, who they sound like, and their three matches.

    root/mode/tempo/artists/genres/instrument: as chosen on the start page.
    grid_start: time (s) of the backing's first beat in the recording, if it was recorded over our backing;
                enables the "behind / ahead of the beat" feature. Otherwise the beat is estimated.
    hero: the artist the player wants to sound like (default: the first chosen artist); adds the journey
          (who to jam with, in order, to get there) and a 2D style map.
    debug: also return what was heard (notes, onsets, beat grid), e.g. to draw a piano roll.
    """
    wait_for_warm_up()  # if the models are still loading in the background, finish that rather than load twice

    import librosa
    import numpy as np

    from . import features, matching, sound
    from .notes import transcribe

    if root not in PITCH_CLASS:
        raise AnalysisError(f"unknown root {root!r}")
    scale = _scale(mode)
    notes_out: list[str] = []

    # 1-2. notes and onsets
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        notes = transcribe(audio_path)
        y, sr = librosa.load(audio_path, sr=22050)
    kept = features.clean_notes(notes)
    if len(kept) < 4:
        raise AnalysisError("not enough notes in the recording; play a little longer or closer to the mic")
    onsets = librosa.onset.onset_detect(y=y, sr=sr, units="time") - latency
    if grid_start is not None:
        beat = 60 / tempo
        beats = np.arange(grid_start, len(y) / sr + beat, beat)
    else:
        _, beats = librosa.beat.beat_track(y=y, sr=sr, start_bpm=tempo, units="time")

    # 3. features -> tags
    f = features.compute(notes, onsets, beats, PITCH_CLASS[root], scale, grid_is_real=grid_start is not None)
    note_tags = features.to_tags(f)

    # 4. sound tags, instrument hint, genre context from the chosen genres and artists
    clap_tags = sound.to_tags(sound.scores(audio_path))
    hint = INSTRUMENTS.get((instrument or "").strip().lower())
    context = {g.lower(): 1.0 for g in genres or []}
    for a in artists or []:
        prompt, gs = matching.genres_from_artist(a)
        if prompt is None:
            notes_out.append(f"artist not in WASABI: {a}")
        for g, w in gs.items():
            context.setdefault(g.lower(), w)

    tags: dict[str, tuple[float, str]] = {t: (w, "sound") for t, w in clap_tags.items()}
    if hint:
        tags[hint] = (max(0.3, tags.get(hint, (0, ""))[0]), "instrument")
    for t, w in note_tags.items():
        if w >= tags.get(t, (0, ""))[0]:
            tags[t] = (w, "notes")

    # 5. place the player and pick matches
    z, unknown = matching.embed({t: w for t, (w, _) in tags.items()}, context)
    if unknown:
        notes_out.append("ignored (not in the WASABI vocabulary): " + ", ".join(unknown))

    def card(m: dict, why: str | None = None) -> dict:
        return {"name": m["name"], "score": m["score"], "tags": m["tags"][:6]} | ({"why": why} if why else {})

    cands = matching.nearest(z, matching.POOL)
    picked = {mode_: matching.pick_match(z, mode_, genres=context or None, cands=cands) for mode_ in MODES}
    matches = {mode_: card(m, why) for mode_, (m, why) in picked.items()}

    result = {
        "settings": {"key": root, "scale": scale, "tempo": tempo, "genre_context": context,
                     "beat_grid": "backing" if grid_start is not None else "estimated"},
        "your_style": {
            "tags": [{"tag": t, "weight": w, "source": src} for t, (w, src) in sorted(tags.items(), key=lambda kv: -kv[1][0])],
            "features": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in f.items()},
        },
        "you_sound_like": [card(m) for m in cands[:N_SIMILAR]],
        "matches": matches,
        "notes": notes_out,
    }
    hero = hero or (artists[0] if artists else None)
    if hero:
        from . import journey

        path, route = journey.hero_path(z, hero, list(tags), start=picked["mirror"][0]["i"])
        if path is None:
            notes_out.append(f"hero not in WASABI: {hero}")
        else:
            result["journey"] = path
            result["map"] = journey.style_map(z, route, {m["i"]: k for k, (m, _) in picked.items()})
    if debug:
        result["debug"] = {
            "transcription": [{"start": round(n.start, 3), "end": round(n.end, 3), "pitch": n.pitch, "name": n.name,
                               "degree": (n.pitch - PITCH_CLASS[root]) % 12} for n in kept],
            "onsets": [round(float(t), 3) for t in onsets],
            "beats": [round(float(t), 3) for t in beats],
            "duration": round(len(y) / sr, 3),
        }
    return result


def warm_up() -> None:
    """Load the models and WASABI data ahead of the first request (takes ~30-60 s the first time)."""
    from . import journey, matching, notes, sound

    matching._encoder(); matching._rows(); matching.musical_graph(); matching.contrast_graph(); matching.genre_members()
    journey._cultural(); journey._facets()
    notes._model(); sound._load()
    _warm_librosa()


def _warm_librosa() -> None:
    """librosa's first load (it sets up resampling) and first beat tracking (numba compiles it) take ~10 s: do both
    once on a second of quiet noise."""
    import os
    import tempfile

    import librosa
    import numpy as np
    import soundfile as sf

    noise = (np.random.default_rng(0).standard_normal(44100) * 0.01).astype(np.float32)
    fd, path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        sf.write(path, noise, 44100)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            y, sr = librosa.load(path, sr=22050)
            librosa.onset.onset_detect(y=y, sr=sr, units="time")
            librosa.beat.beat_track(y=y, sr=sr, start_bpm=100, units="time")
    finally:
        os.unlink(path)


# The first analysis after the server starts spends ~45 s loading models and data (~1 s once they are loaded). The
# session page starts loading them in the background, so they are ready by the time the player presses Finish.
_warm_guard = threading.Lock()
_warm_thread: threading.Thread | None = None


def _warm_up_logged() -> None:
    try:
        warm_up()
    except Exception:  # e.g. the WASABI data is missing: the analysis itself will say so
        logging.getLogger(__name__).warning("could not preload the analysis models", exc_info=True)


def start_warm_up() -> None:
    """Load the models and data in a background thread (once per process; later calls do nothing)."""
    global _warm_thread
    with _warm_guard:
        if _warm_thread is None:
            _warm_thread = threading.Thread(target=_warm_up_logged, name="analysis-warm-up", daemon=True)
            _warm_thread.start()


def wait_for_warm_up() -> None:
    """If the background warm-up is running, wait for it to finish."""
    thread = _warm_thread
    if thread is not None and thread is not threading.current_thread():
        thread.join()
