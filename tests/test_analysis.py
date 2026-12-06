"""Tests for player analysis (services/improv and POST /api/analyse).

    pytest tests/test_analysis.py            # everything
    pytest tests/test_analysis.py -m "not slow"   # skip the end-to-end run (loads models, ~1 min)

The end-to-end and WASABI tests are skipped when the data is missing (scripts/setup_analysis_data.sh).
"""

import io
import re
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import app  # noqa: E402
from services.improv import features  # noqa: E402
from services.improv.matching import GRAPHS, WSIM  # noqa: E402
from services.improv.notes import Note  # noqa: E402

HAVE_DATA = (WSIM / "encoder" / "encoder.pt").exists() and GRAPHS.exists()
needs_data = pytest.mark.skipif(not HAVE_DATA, reason="WASABI data missing: run scripts/setup_analysis_data.sh")


def phrase(pitches, beat=0.6, swing=True, start=0.0):
    """Notes and onsets for a line of eighth notes, swung 2:1 or straight."""
    notes, t = [], start
    for i, p in enumerate(pitches):
        d = beat * ((2 / 3 if i % 2 == 0 else 1 / 3) if swing else 0.5)
        notes.append(Note(t, t + d * 0.9, p, 0.7))
        t += d
    return notes, np.array([n.start for n in notes]), np.arange(start, t + beat, beat)


# ---------- features ----------

def test_clean_notes_drops_ring_outs():
    ns = [Note(0.0, 1.0, 60, 0.8), Note(0.5, 0.9, 60, 0.4), Note(0.5, 0.9, 64, 0.6)]
    assert [n.pitch for n in features.clean_notes(ns)] == [60, 64]


def test_swung_line_is_tagged_swing():
    notes, onsets, beats = phrase([62, 65, 67, 69, 72, 71, 69, 65, 62, 64, 65, 67] * 2, swing=True)
    f = features.compute(notes, onsets, beats, key_root=2, scale="dorian")
    assert f["swing_ratio"] == pytest.approx(2.0, abs=0.15)
    assert "swing" in features.to_tags(f)


def test_straight_line_is_not_swing():
    notes, onsets, beats = phrase([62, 65, 67, 69, 72, 71, 69, 65] * 3, swing=False)
    f = features.compute(notes, onsets, beats, key_root=2, scale="dorian")
    assert f["swing_ratio"] == pytest.approx(1.0, abs=0.15)
    assert "swing" not in features.to_tags(f)


def test_fast_runs_are_virtuoso_not_swing():
    notes, onsets, beats = phrase(list(range(52, 88)) * 2, beat=0.25, swing=True)  # ~6 notes per second
    tags = features.to_tags(features.compute(notes, onsets, beats, key_root=4, scale="minor_pentatonic"))
    assert "virtuoso" in tags and "swing" not in tags


def test_blue_notes_are_tagged_blues():
    # C major key, lots of Eb (b3), Gb (b5), Bb (b7)
    notes, onsets, beats = phrase([63, 66, 70, 63, 60, 66, 70, 63, 66, 60] * 2)
    f = features.compute(notes, onsets, beats, key_root=0, scale="major")
    assert f["blue_share"] > 0.5 and "blues" in features.to_tags(f)


def test_too_few_notes_gives_no_tags():
    assert features.to_tags(features.compute([Note(0, 1, 60, 1)], np.array([0.0]), np.array([0.0, 1.0]), 0, "major")) == {}


# ---------- API: input checks (no models needed) ----------

@pytest.fixture
def client():
    app.config["TESTING"] = True
    return app.test_client()


def test_analyse_requires_audio(client):
    r = client.post("/api/analyse", data={"root": "D"})
    assert r.status_code == 400 and "audio" in r.get_json()["error"]


def test_analyse_rejects_unknown_mode(client):
    r = client.post("/api/analyse", data={"audio": (io.BytesIO(b"RIFF"), "take.wav"), "mode": "lydian-ish"},
                    content_type="multipart/form-data")
    assert r.status_code == 422 and "mode" in r.get_json()["error"]


def test_list_fields_accept_json_comma_and_repeats():
    from app import _list_field

    for form in ({"artists": '["Miles Davis", "Oasis"]'}, {"artists": "Miles Davis, Oasis"},
                 {"artists": ["Miles Davis", "Oasis"]}):
        with app.test_request_context("/api/analyse", method="POST", data=form):
            assert _list_field("artists") == ["Miles Davis", "Oasis"]


def test_start_page_key_is_parsed():
    from services.improv import parse_key

    assert parse_key("D minor") == ("D", "minor")
    assert parse_key("F# major") == ("F#", "major")
    assert parse_key("eb") == ("Eb", "major")


# ---------- contract with the start page (start-page/src/lib/jam.ts) ----------
# These read the start page's own source, so changing what it sends fails here, not silently in /api/analyse.

JAM_TS = Path(__file__).resolve().parents[1] / "start-page" / "src" / "lib" / "jam.ts"


def jam_ts() -> str:
    if not JAM_TS.exists():
        pytest.skip("start page source not found")
    return JAM_TS.read_text()


def ts_block(src: str, start: str) -> str:
    """The text between the braces that follow `start`, e.g. an exported object or a function body."""
    i = src.index("{", src.index(start))
    depth = 0
    for j in range(i, len(src)):
        depth += {"{": 1, "}": -1}.get(src[j], 0)
        if depth == 0:
            return src[i + 1 : j]
    raise AssertionError(f"unbalanced braces after {start!r}")


def top_level_keys(block: str) -> list[str]:
    """Keys of a TS object literal, ignoring nested objects: 'a: 1, "b c": { x: 2 }' -> ['a', 'b c']."""
    flat, depth = "", 0
    for ch in block:
        depth += {"{": 1, "}": -1}.get(ch, 0)
        flat += ch if depth == 0 and ch != "}" else ""
    return [m.group(2) for m in re.finditer(r'(^|,)\s*"?([^",:{}]+?)"?\s*:', flat)]


def test_contract_start_page_instruments_are_known():
    from services.improv.analyse import INSTRUMENTS

    ids = re.findall(r':\s*"([^"]+)"', ts_block(jam_ts(), "export const INSTRUMENT_IDS"))
    assert len(ids) >= 5, ids
    unknown = [i for i in ids if i not in INSTRUMENTS]
    assert not unknown, f"start page instrument ids not known to /api/analyse: {unknown} (add them to INSTRUMENTS)"


def test_contract_start_page_key_and_list_formats():
    from services.improv import parse_key
    from services.improv.analyse import PITCH_CLASS
    from services.improv.features import SCALES

    src = jam_ts()
    params = ts_block(src, "export function sessionParams")
    # sent only when a key is chosen (then /api/analyse is given it; otherwise it finds one)
    assert re.search(r"""(key:\s*|params\.set\("key",\s*)`\$\{s\.root\} \$\{s\.mode\}`""", params), \
        "the start page no longer sends key as `<root> <mode>`: update parse_key and the /api/analyse route"
    for field in ("artists", "genres"):
        assert re.search(rf'{field}:\s*(s\.{field}\.join\(","\)|JSON\.stringify\(s\.{field}\))', params), \
            f"the start page no longer sends {field} comma-separated or as JSON: update _list_field in app.py"
    for field in ("instrument", "tempo"):
        assert re.search(rf"""(\b{field}:|params\.set\("{field}")""", params), f"the start page no longer sends {field}"
    roots = re.findall(r'"([^"]+)"', src[src.index("export const ROOTS") :].split("\n", 1)[0])
    modes = re.findall(r'"([^"]+)"', src[src.index("export type Mode") :].split("\n", 1)[0])
    assert roots and modes
    for r in roots:
        for m in modes:
            root, scale = parse_key(f"{r} {m}")
            assert root in PITCH_CLASS and scale in SCALES, f"start page key {r} {m!r} not understood by /api/analyse"


@needs_data
def test_contract_start_page_genres_have_a_foil():
    from services.improv.matching import graph_genre

    block = jam_ts()[jam_ts().index("export const GENRES"):]
    genres = re.findall(r'^\s+"([^"]+)",$', block[:block.index("];")], re.M)  # a list of names
    assert len(genres) >= 5, genres
    missing = [g for g in genres if not graph_genre({g.lower(): 1.0})]
    assert not missing, f"start page genres with no Foil genre in WASABI: {missing} (see matching.graph_genre)"


# ---------- WASABI matching ----------

@needs_data
def test_genre_mapping_to_graph_genres():
    from services.improv.matching import graph_genre

    assert graph_genre({"jazz": 1.0}) == "jazz"
    assert graph_genre({"cool jazz": 1.0}) == "jazz"
    assert graph_genre({"blues rock": 1.0, "electric blues": 0.8}) == "blues rock"
    assert graph_genre({"metal": 1.0}) == "heavy metal"  # the graph only has metal subgenres


@needs_data
def test_artist_choice_gives_genre_context():
    from services.improv.matching import genres_from_artist

    prompt, genres = genres_from_artist("Miles Davis")
    assert prompt and "cool jazz" in genres
    assert genres_from_artist("Not A Real Artist 123") == (None, {})


@needs_data
def test_matches_are_well_known_and_distinct():
    from services.improv import matching

    z, unknown = matching.embed({"swing": 0.8, "saxophone": 0.5}, {"jazz": 1.0})
    assert not unknown
    picks = {m: matching.pick_match(z, m, genres={"jazz": 1.0})[0]["name"] for m in ("mirror", "stretch", "foil")}
    assert len(set(picks.values())) == 3, picks


@needs_data
def test_hero_path_runs_through_neighbours_to_the_hero():
    from services.improv import journey, matching

    z, _ = matching.embed({"virtuoso": 1.0, "heavy metal": 0.3, "electric guitar": 0.3}, {"rock": 1.0})
    p, route = journey.hero_path(z, "Jimi Hendrix", ["virtuoso", "heavy metal", "electric guitar"])
    names = [s["name"] for s in p["steps"]]
    assert names[-1] == "Jimi Hendrix" and 2 <= len(names) <= 7 and len(set(names)) == len(names)
    assert p["via"] == "cultural similarity graph"
    adj = journey._cultural()
    assert all(b in adj[a] for a, b in zip(route, route[1:]))  # every step is a real graph neighbour
    assert all(s["learn"] for s in p["steps"][1:])  # every step teaches something
    m = journey.style_map(z, route, {})
    hero = next(q for q in m["points"] if q["kind"] == "hero")
    assert (hero["x"], hero["y"]) == (1.0, 0.0)


@needs_data
def test_unknown_hero_gives_no_path():
    from services.improv import journey, matching

    z, _ = matching.embed({"blues": 1.0})
    assert journey.hero_path(z, "Not A Real Artist 123", []) == (None, None)


# ---------- end to end ----------

def write_take(path, sr=22050, bpm=100):
    """A synthetic plucked D dorian line, swung, two bars repeated: stands in for a real recording."""
    import soundfile as sf

    beat = 60 / bpm
    pitches = [62, 65, 67, 69, 72, 71, 69, 65, 62, 64, 65, 67, 69, 67, 65, 62]
    out = np.zeros(int(sr * (len(pitches) * beat / 2 * 2 + 2)))
    t0 = 0.0
    for rep in range(2):
        for i, p in enumerate(pitches):
            d = beat * (2 / 3 if i % 2 == 0 else 1 / 3)
            f, n = 440 * 2 ** ((p - 69) / 12), int(sr * 0.6)
            t = np.arange(n) / sr
            tone = sum((0.6 / k) * np.sin(2 * np.pi * f * k * t) for k in range(1, 6)) * np.exp(-t * 6)
            s = int(t0 * sr)
            out[s : s + n] += tone[: len(out) - s]
            t0 += d
    sf.write(path, out / np.abs(out).max() * 0.8, sr)


@pytest.mark.slow
@needs_data
def test_analyse_end_to_end(client, tmp_path):
    take = tmp_path / "take.wav"
    write_take(take)
    with open(take, "rb") as fh:
        r = client.post("/api/analyse", content_type="multipart/form-data", data={  # as the start page sends them
            "audio": (fh, "take.wav"), "key": "D dorian", "mode": "play", "tempo": "100",
            "artists": "Miles Davis", "genres": "Jazz", "instrument": "sax"})
    assert r.status_code == 200, r.get_json()
    res = r.get_json()
    assert set(res) == {"settings", "your_style", "you_sound_like", "matches", "notes", "journey", "map"}
    steps = res["journey"]["steps"]
    assert res["journey"]["hero"] == "Miles Davis" and steps[-1]["name"] == "Miles Davis"
    assert steps[0]["name"] == res["matches"]["mirror"]["name"]  # the path starts at your mirror match
    assert [s["progress"] for s in steps] == sorted(s["progress"] for s in steps)
    kinds = {p["kind"] for p in res["map"]["points"]}
    assert {"you", "hero", "stop"} <= kinds
    assert set(res["matches"]) == {"mirror", "stretch", "foil"}
    assert all(m["name"] and m["why"] for m in res["matches"].values())
    assert res["your_style"]["features"]["n_notes"] >= 20
    assert any(t["source"] == "notes" for t in res["your_style"]["tags"])
    assert "cool jazz" in res["settings"]["genre_context"]
    assert res["settings"]["scale"] == "dorian"
    assert {"tag": "saxophone", "source": "instrument"}.items() <= next(
        t for t in res["your_style"]["tags"] if t["tag"] == "saxophone").items()
