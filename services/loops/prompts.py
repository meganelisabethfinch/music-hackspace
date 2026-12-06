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

# The start page's buildPrompt used to ask for sections that change every N bars (older links and saved settings may
# still carry it). A loop, and each section, must be one steady groove.
_SECTIONS = re.compile(r"moving through distinct sections, changing every \d+ bars")
_BPM = re.compile(r"\b\d+(\.\d+)? BPM\b")


@lru_cache(maxsize=1)
def artist_tags() -> dict:
    return json.loads(ARTISTS_JSON.read_text(encoding="utf-8"))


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


def backing_prompt(grid: Grid, instrument: str, artists=(), genres=(), prompt: Optional[str] = None) -> Style:
    """The start page already builds a good prompt (band without the player's instrument, artist tags, key, tempo):
    use it when given, made loop-safe. Otherwise build an equivalent one here from artists and genres."""
    artists, genres = tuple(artists), tuple(genres)
    if prompt:
        text = _SECTIONS.sub("one steady groove throughout", prompt)
        # The tempo always reaches the model, so the loop it makes fits the grid it is cut to.
        if not _BPM.search(text):
            text += f", {grid.bpm:g} BPM"
    else:
        desc = f"a {' and '.join(g.lower() for g in genres)} backing track" if genres else "a backing track"
        parts = ["TrackType: Music"]
        if genres:
            parts.append(f"Genre: {', '.join(genres)}")
        parts.append(f"{desc} for a soloist to improvise over")
        tags = tags_for(artists, instrument)
        if tags:
            parts.append(", ".join(tags))
        name = INSTRUMENTS.get(instrument, (instrument,))[0]
        if name:
            parts.append(f"no {name}")
        parts += ["one steady groove throughout", "no lead melody", f"{grid.bpm:g} BPM", str(grid.key)]
        text = ", ".join(parts)
    return Style(text, artists, genres)


def call_prompt(call: CallPattern, grid: Grid) -> str:
    """Verified on guitar: this wording plus masking on a silent source leaves silent gaps."""
    name = INSTRUMENTS.get(call.instrument, (call.instrument,))[0]
    if call.instrument == "drums":
        body = f"solo {name}, short drum fill phrase, no other instruments"
    else:
        body = f"solo {name}, short melodic lick phrase, no drums, no bass, no backing"
    return f"{body}, instrumental, {grid.bpm:g} BPM, {grid.key}"
