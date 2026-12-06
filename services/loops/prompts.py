"""Text prompts for the backing loop and the call layer."""
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional, Tuple

from .types import CallPattern, Grid, Style

ARTISTS_JSON = Path(__file__).resolve().parents[2] / "static" / "start" / "artists.json"
MAX_TAGS = 10

# Every backing prompt is written here, and only here: the start page shows the one /api/prompt returns, the first
# loop and every live section are built from the same settings, and transitions reuse it (live.transition_prompt).

# Session-page instrument id -> (who the backing is for, what it must leave out: the instrument itself, so the
# backing has none of it at all, not just no lead part on it).
LEAD = {
    "guitar": ("a guitar soloist", "no guitar"),
    "piano": ("a piano soloist", "no piano"),
    "bass": ("a bass soloist", "no bass"),
    "drums": ("a drum soloist", "no drums"),
    "sax": ("a saxophone soloist", "no saxophone"),
    "trumpet": ("a trumpet soloist", "no trumpet"),
    "voice": ("a singer", "no vocals"),
    "violin": ("a violin soloist", "no violin"),
    "flute": ("a flute soloist", "no flute"),
}

# The band: one part per family, from the first chosen genre that has one, leaving out the player's own family.
FAMILIES = ("keys", "guitar", "bass", "drums")
FAMILY = {"guitar": "guitar", "piano": "keys", "bass": "bass", "drums": "drums"}  # instruments that have a family
DEFAULT_BAND = {"keys": "piano chords", "bass": "electric bass", "drums": "drums"}
GENRE_BANDS = {
    "Bossa Nova": {"guitar": "nylon guitar comping", "bass": "upright bass", "drums": "light bossa percussion"},
    "Rock": {"guitar": "crunchy rhythm guitar", "bass": "electric bass", "drums": "driving drums"},
    "Progressive Rock": {"keys": "analog synth pads", "guitar": "clean arpeggiated guitar", "bass": "melodic electric bass", "drums": "dynamic drums with odd-meter fills"},
    "Latin": {"keys": "piano montuno", "guitar": "tres guitar", "bass": "baby bass", "drums": "congas and timbales"},
    "Jazz": {"keys": "comping piano chords", "bass": "walking upright bass", "drums": "brushed drums"},
    "Blues": {"keys": "Hammond organ comping", "guitar": "shuffle rhythm guitar", "bass": "electric bass", "drums": "shuffle drums"},
    "Funk": {"keys": "clavinet", "guitar": "muted rhythm guitar", "bass": "slap bass", "drums": "crisp tight drums"},
    "Neo-soul": {"keys": "Rhodes electric piano chords", "bass": "deep bass", "drums": "laid-back drums"},
    "Pop": {"keys": "piano chords", "guitar": "acoustic guitar strumming", "bass": "electric bass", "drums": "pop drums"},
    "Reggae": {"keys": "organ bubble", "guitar": "offbeat skank guitar", "bass": "deep bass", "drums": "one drop drums"},
    "Hip hop": {"keys": "dusty Rhodes chords", "bass": "deep sub bass", "drums": "boom bap drums"},
    "Electronic": {"keys": "analog synth pads and arpeggios", "bass": "synth bass", "drums": "four-on-the-floor electronic drums"},
    "Soul": {"keys": "Hammond organ", "guitar": "clean rhythm guitar", "bass": "warm electric bass", "drums": "tight pocket drums"},
    "Metal": {"guitar": "heavy distorted rhythm guitar", "bass": "distorted electric bass", "drums": "double kick drums"},
}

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


def join_and(items) -> str:
    """["a", "b", "c"] -> "a, b and c"."""
    items = list(items)
    return ", ".join(items[:-1]) + " and " + items[-1] if len(items) > 1 else "".join(items)


def band(instrument: str, genres: Iterable[str] = ()) -> list:
    """The parts the band plays: for each family (keys, guitar, bass, drums) but the player's own, the first chosen
    genre's part, or the default band's when no genre is chosen. Always something to comp chords."""
    own = FAMILY.get(instrument)
    sources = [GENRE_BANDS[g] for g in genres if g in GENRE_BANDS] or [DEFAULT_BAND]
    parts = {}
    for f in FAMILIES:
        part = next((src[f] for src in sources if f in src), None)
        if f != own and part:
            parts[f] = part
    if "keys" not in parts and "guitar" not in parts:
        if own == "keys":
            parts["guitar"] = "rhythm guitar comping"
        else:
            parts["keys"] = "electric piano comping"
    return [parts[f] for f in FAMILIES if f in parts]


def lead_parts(instrument: str) -> Tuple[str, list]:
    """Who the backing is for and what it leaves out: ("a piano soloist", ["no lead melody", "no piano"])."""
    soloist, no_lead = LEAD.get(instrument, ("a soloist", None))
    return soloist, ["no lead melody"] + ([no_lead] if no_lead else [])


def _with_lead(text: str, instrument: str) -> str:
    """A prompt given as text (the API's prompt field, or an older link's) with the soloist named and the
    steady-groove and no-lead parts present, each once."""
    soloist, leave_out = lead_parts(instrument)
    text = text.replace("for a soloist to improvise over", f"for {soloist} to improvise over")
    for part in ["one steady groove throughout"] + leave_out:
        if part.lower() in text.lower():
            continue
        if part != "no lead melody" and "no lead melody" in text:
            text = text.replace("no lead melody", f"no lead melody, {part}", 1)
        else:
            text += f", {part}"
    return text


def backing_prompt(grid: Grid, instrument: str, artists=(), genres=(), prompt: Optional[str] = None) -> Style:
    """The backing's prompt, from the settings: e.g. "TrackType: Music, Genre: Jazz, a jazz backing track for a piano
    soloist to improvise over, walking upright bass and brushed drums, <artist tags>, one steady groove throughout,
    no lead melody, no piano, 100 BPM, Eb minor". A prompt given as text (the API's prompt field) is used
    instead, made loop-safe."""
    artists, genres = tuple(artists), tuple(genres)
    if prompt:
        text = _with_lead(_SECTIONS.sub("one steady groove throughout", prompt), instrument)
        if not _BPM.search(text):  # the tempo always reaches the model, so the loop fits the grid it is cut to
            text += f", {grid.bpm:g} BPM"
        return Style(text, artists, genres)
    desc = f"a {join_and(g.lower() for g in genres)} backing track" if genres else "a backing track"
    parts = ["TrackType: Music"]
    if genres:
        parts.append(f"Genre: {', '.join(genres)}")
    soloist, leave_out = lead_parts(instrument)
    parts += [f"{desc} for {soloist} to improvise over", join_and(band(instrument, genres))]
    tags = tags_for(artists, instrument)
    if tags:
        parts.append(", ".join(tags))
    # Each section is generated on its own, so each is one groove; the change comes from the sections.
    parts += ["one steady groove throughout"] + leave_out + [f"{grid.bpm:g} BPM", str(grid.key)]
    return Style(", ".join(parts), artists, genres)


def call_prompt(call: CallPattern, grid: Grid) -> str:
    """Verified on guitar: this wording plus masking on a silent source leaves silent gaps."""
    name = INSTRUMENTS.get(call.instrument, (call.instrument,))[0]
    if call.instrument == "drums":
        body = f"solo {name}, short drum fill phrase, no other instruments"
    else:
        body = f"solo {name}, short melodic lick phrase, no drums, no bass, no backing"
    return f"{body}, instrumental, {grid.bpm:g} BPM, {grid.key}"
