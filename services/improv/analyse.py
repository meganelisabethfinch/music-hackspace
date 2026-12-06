"""Player analysis: a recording + the start-page settings -> the player's style and their matches.

    from services.improv import analyse_take
    result = analyse_take("take.wav", root="D", mode="minor", tempo=100, artists=["Miles Davis"])

The result is plain JSON-able data (see docs/player-analysis.md for the format).
"""

from __future__ import annotations

import logging
import os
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
                 debug: bool = False, hero: str | None = None, backing=None, separate: bool = False,
                 calls: list[tuple[float, float]] | None = None, loop_length: float | None = None,
                 live=None, transcribe: bool = True) -> dict:
    """Analyse one take and return the player's style, who they sound like, and their three matches.

    root/mode/tempo/artists/genres/instrument: as chosen on the start page.
    grid_start: time (s) of the backing's first beat in the recording, if it was recorded over our backing;
                enables the "behind / ahead of the beat" feature. Otherwise the beat is estimated.
    backing: the backing track's analysis (a services.metrics BackingTrack: chords and beats), if the take was
             recorded over it from its start; gives the beat grid and the chord-based metrics (quality.py).
    hero: the artist the player wants to sound like (default: the first chosen artist); adds the journey
          (who to jam with, in order, to get there) and a 2D style map.
    debug: also return what was heard (notes, onsets, beat grid), e.g. to draw a piano roll.
    separate: keep only the player's stem (Demucs, stems.py) before transcribing.
    calls/loop_length: call and response: the machine's calls ([start, end] in the backing loop, which is
                       loop_length s long). The take is transcribed whole; notes starting in a call are left out,
                       so only the player's answers are analysed (prepare.py).
    transcribe: transcribe the lead instrument (MuScriptor, lead.py), for the features, metrics and playback. Off
                (or without MuScriptor), the player is placed by their sound, instrument and chosen styles only.
    live: the take as processed while it was played (a live_take.LiveTake); used if it is this take, with these
          settings, so only its last seconds are left to separate and transcribe.
    """
    wait_for_warm_up()  # if the models are still loading in the background, finish that rather than load twice
    from .prepare import prepare_take

    if root not in PITCH_CLASS:  # the settings first: no point preparing the take for nothing
        raise AnalysisError(f"unknown root {root!r}")
    _scale(mode)
    work, prep, heard = _from_live(live if transcribe else None, audio_path, instrument, separate, calls, loop_length)
    if work is None:
        try:
            work, prep = prepare_take(audio_path, instrument, separate, calls, loop_length)
        except RuntimeError as e:  # soundfile can't read it
            raise AnalysisError(f"the recording could not be read ({e})") from e
    try:
        return _analyse(work, prep, root, mode, tempo, artists, genres, instrument, grid_start, latency, debug, hero,
                        backing, heard, transcribe)
    finally:
        if work != audio_path:
            os.unlink(work)


def _from_live(live, audio_path, instrument, separate, calls, loop_length):
    """(path to analyse, what was done, what MuScriptor heard) from a take processed while it was played, or
    (None, None, None) if there is none or it isn't this take with these settings."""
    import tempfile

    import soundfile as sf

    from .prepare import call_regions

    if live is None or not live.transcribe or live.instrument != instrument or live.requested_separate != separate:
        return None, None, None
    try:
        if abs(sf.info(audio_path).duration - live.length / live.sr) > 0.05:
            return None, None, None
        audio, heard, stem, notes = live.complete()
    except RuntimeError as e:
        logging.getLogger(__name__).warning("live take %s not used: %s", live.id, e)
        return None, None, None
    fd, work = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    sf.write(work, audio, live.sr)
    prep = {"stem": stem, "notes": notes, "skipped": call_regions(calls or [], loop_length, len(audio) / live.sr)}
    return work, prep, heard


def _lead_part(audio_path, prep, instrument, heard, latency, tempo, grid_start, backing, notes_out):
    """The lead's notes and what is measured from them: (notes, onsets, beats, transcription summary, grid_start,
    duration). Raises lead.LeadUnavailable without MuScriptor."""
    import librosa
    import numpy as np

    from . import features, lead, quality

    notes, transcription, said = lead.lead_notes(audio_path, instrument, separated=prep["stem"] is not None,
                                                 heard=heard)
    transcription["while_playing"] = heard is not None
    transcription["stem"] = prep["stem"]
    notes_out.extend(said)
    notes = [n for n in notes if not any(a <= n.start < b for a, b in prep["skipped"])]  # nothing from the calls
    kept = features.clean_notes(notes)
    if len(kept) < 4:
        raise AnalysisError("not enough notes in the recording; play a little longer or closer to the mic")
    onsets = quality.strokes(kept) - latency  # the lead's own note starts, a chord or strum as one
    y, sr = librosa.load(audio_path, sr=22050)
    duration = len(y) / sr
    tracked = grid_start is None and backing is not None and len(backing.tracked_beats) >= 2
    if tracked:
        beats = backing.repeat_times(backing.tracked_beats, duration)
        grid_start = float(beats[0])
    else:
        if grid_start is None and backing is not None:
            grid_start = float(backing.beats[0] % (60 / tempo)) if len(backing.beats) else 0.0
        if grid_start is not None:
            beats = np.arange(grid_start, duration + 60 / tempo, 60 / tempo)
        else:
            _, beats = librosa.beat.beat_track(y=y, sr=sr, start_bpm=tempo, units="time")
    return kept, onsets, beats, transcription, grid_start, duration


def _analyse(audio_path, prep, root, mode, tempo, artists, genres, instrument, grid_start, latency, debug, hero,
             backing, heard=None, transcribe=True) -> dict:
    """analyse_take, on the prepared audio. prep: what prepare_take did."""

    import librosa
    import numpy as np

    from . import features, lead, matching, quality, sound

    if root not in PITCH_CLASS:
        raise AnalysisError(f"unknown root {root!r}")
    scale = _scale(mode)
    notes_out: list[str] = list(prep["notes"])
    skipped = prep["skipped"]

    # 1-3. the lead instrument's notes (MuScriptor) -> onsets, beats, features, note tags. Without transcription (off
    # in the site menu, or MuScriptor not available) there are none: the player is placed by their sound alone, and
    # there are no metrics or playback.
    heard_notes = None
    if transcribe:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                heard_notes = _lead_part(audio_path, prep, instrument, heard, latency, tempo, grid_start, backing,
                                         notes_out)
            except lead.LeadUnavailable as e:
                notes_out.append(f"transcription unavailable ({e}); placed by sound only")
    if heard_notes is not None:
        kept, onsets, beats, transcription, grid_start, duration = heard_notes
        f = features.compute(kept, onsets, beats, PITCH_CLASS[root], scale, grid_is_real=grid_start is not None)
        note_tags = features.to_tags(f)
    else:
        kept, transcription, f, note_tags = [], None, {}, {}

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
                     "beat_grid": None if not transcription else "backing" if grid_start is not None else "estimated"},
        "transcription": transcription,
        "metrics": quality.compute(kept, onsets, beats, backing, skipped) if transcription else None,
        "playback": {**quality.playback(kept, backing), "skipped": skipped} if transcription else None,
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
    if debug and transcription:
        result["debug"] = {
            "transcription": [{"start": round(n.start, 3), "end": round(n.end, 3), "pitch": n.pitch, "name": n.name,
                               "degree": (n.pitch - PITCH_CLASS[root]) % 12} for n in kept],
            "onsets": [round(float(t), 3) for t in onsets],
            "beats": [round(float(t), 3) for t in beats],
            "duration": round(duration, 3),
        }
    return result


def warm_up() -> None:
    """Load the models and WASABI data ahead of the first request (takes ~30-60 s the first time)."""
    from . import journey, lead, matching, sound

    matching._encoder(); matching._rows(); matching.musical_graph(); matching.contrast_graph(); matching.genre_members()
    journey._cultural(); journey._facets()
    sound._load()
    try:
        lead._model()
    except lead.LeadUnavailable as e:
        logging.getLogger(__name__).warning("%s: analysis will proceed without transcribed notes", e)
    _warm_stems()
    _warm_librosa()


def _warm_stems() -> None:
    """Load Demucs and separate a second of quiet noise (its first run on the GPU is ~2x slower than the rest)."""
    import numpy as np

    from . import stems

    try:
        stems.separate((np.random.default_rng(0).standard_normal(44100) * 0.01).astype(np.float32), 44100, None)
    except stems.StemsUnavailable as e:
        logging.getLogger(__name__).warning("%s: stem separation is off", e)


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
