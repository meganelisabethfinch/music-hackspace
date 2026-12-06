"""Text prompts for the backing loop and the call layer."""
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

from .types import CallPattern, Grid, Style

ARTISTS_JSON = Path(__file__).resolve().parents[2] / "static" / "start" / "artists.json"
MAX_TAGS = 10

# Session-page instrument id -> (words for the call prompt, keyword that marks a tag as "this instrument").
INSTRUMENTS = {
    "guitar": ("electric guitar", "guitar"),
    "piano": ("piano", "piano"),
    "bass": ("electric bass guitar", "bass"),
    "drums": ("drum kit", "drum"),
    "sax": ("tenor saxophone", "sax"),
    "trumpet": ("trumpet", "trumpet"),
    "voice": ("wordless scat vocal", "vocal"),
    "violin": ("violin", "violin"),
    "flute": ("flute", "flute"),
}

# Which part of the sound the player's instrument plays in: the backing keeps it free (call mode).
REGISTERS = {"guitar": "mid and upper", "piano": "mid and upper", "bass": "low", "sax": "mid and upper",
             "trumpet": "upper", "voice": "mid", "violin": "upper", "flute": "upper"}


# The start page's buildPrompt asks for sections that change every N bars. A loop must be one steady groove.
_SECTIONS = re.compile(r"moving through distinct sections, changing every \d+ bars")


@lru_cache(maxsize=1)
def artist_tags() -> dict:
    return json.loads(ARTISTS_JSON.read_text())


def _instrument_keyword(instrument: str) -> Optional[str]:
    return INSTRUMENTS.get(instrument, (None, instrument or None))[1]


def tags_for(artists: Iterable[str], instrument: str = "") -> list:
    """Artist tags interleaved so each artist counts equally; drops tags naming the player's instrument."""
    kw = _instrument_keyword(instrument)
    lists = [artist_tags().get(a, []) for a in artists]
    kept = []
    for i in range(max((len(x) for x in lists), default=0)):
        for tags in lists:
            if i < len(tags):
                t = tags[i]
                if t != "instrumental" and t not in kept and not (kw and kw in t):
                    kept.append(t)
    return kept[:MAX_TAGS]


def backing_prompt(grid: Grid, instrument: str, artists=(), genres=(), prompt: Optional[str] = None,
                   for_calls: bool = False) -> Style:
    """The start page already builds a good prompt (band without the player's instrument, artist tags, key, tempo):
    use it when given, made loop-safe. Otherwise build an equivalent one here from artists and genres.
    `for_calls` (call mode: the player's instrument is added over the backing) changes two things:
    - the tempo is asked for firmly, because the calls are cut on the tempo grid. A plain "100 BPM" came out at 106.7 BPM
      on every seed for a folk pop prompt; with the sentence below it came out at 100.0;
    - the arrangement is kept sparse and the player's register free, so the added instrument has room."""
    tempo = f"exactly {grid.bpm:g} BPM, 4/4, metronome-steady tempo" if for_calls else f"{grid.bpm:g} BPM"
    name = INSTRUMENTS.get(instrument, (instrument,))[0]
    room = ""
    if for_calls:
        if instrument == "drums":
            room = f"sparse arrangement that leaves space for a lead {name}, no drums or percussion"
        else:
            room = (f"sparse arrangement that leaves space for a lead {name}, rhythm section and low end only, "
                    f"keeping the {REGISTERS.get(instrument, 'mid and upper')} range free")

    artists, genres = tuple(artists), tuple(genres)
    if prompt:
        text = _SECTIONS.sub("one steady groove throughout", prompt)
        if for_calls:
            text += f", {room}, {tempo}"
    else:
        desc = f"a {' and '.join(g.lower() for g in genres)} backing track" if genres else "a backing track"
        parts = ["TrackType: Music"]
        if genres:
            parts.append(f"Genre: {', '.join(genres)}")
        parts.append(f"{desc} for a soloist to improvise over")
        tags = tags_for(artists, instrument)
        if tags:
            parts.append(", ".join(tags))
        if name:
            parts.append(f"no {name}")
        parts += ["one steady groove throughout", "no lead melody"] + ([room] if room else []) + [tempo, str(grid.key)]
        text = ", ".join(parts)
    return Style(text, artists, genres)


def call_prompt(call: CallPattern, grid: Grid, genres: Iterable[str] = ()) -> str:
    """The solo take the calls are cut from: the player's instrument alone, for the whole loop, as a Stable Audio 3 stem
    (the model's `TrackType: Instrument` tag). Positive wording only: asking for "no drums, no bass" made it draw a
    guitar instead of the piano that was asked for."""
    name = INSTRUMENTS.get(call.instrument, (call.instrument,))[0]
    style = f"{' and '.join(g.lower() for g in genres)} style" if genres else "pop style"
    if call.instrument == "drums":
        body = f"a tight solo {name} track in a {style}, playing a steady groove with short rhythmic fills"
    else:
        body = (f"a warm expressive solo {name} track in a {style}, playing a catchy melodic lead line with clear single "
                f"notes and light chords, steady rhythm")
    key = "" if call.instrument == "drums" else f", {grid.key}"  # drums have no key
    return f"TrackType: Instrument, {body}, live-recorded in a studio, {grid.bpm:g} BPM{key}"
