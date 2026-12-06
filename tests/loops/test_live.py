import numpy as np
import pytest
import soundfile as sf

from services.loops import generate

from .conftest import SR, FakeBackend

BASE = {"instrument": "guitar", "artists": "Ed Sheeran", "genres": "Pop", "key": "E major", "tempo": 100, "mode": "play"}


@pytest.fixture
def client(out_dir, monkeypatch):
    import app as app_module

    fake = FakeBackend()
    monkeypatch.setattr(app_module, "AUDIO_DIR", out_dir)
    monkeypatch.setattr(app_module.sessions, "prepare_backing", lambda path: None)
    monkeypatch.setattr(generate, "choose_backend", lambda pref, w: fake)
    c = app_module.app.test_client()
    c.fake = fake
    return c


def test_live_transition_inpaints_a_gap_between_the_loops(client, out_dir):
    first = client.post("/api/loops", json=BASE).get_json()
    client.fake.calls.clear()
    r = client.post("/api/transitions", json={"from": first["id"], "artists": "Oasis", "genres": "Rock"})
    assert r.status_code == 200, r.get_json()
    t, loop = r.get_json()["transition"], r.get_json()["loop"]

    # The new loop on its own, then one inpaint: a 2-bar gap with 4 bars of context either side.
    kinds = [c[0] for c in client.fake.calls]
    assert kinds[0] == "text_to_audio" and kinds[-1] == "inpaint"
    assert client.fake.calls[-1][1] == [pytest.approx((4 * 2.4, 6 * 2.4))]
    # Inserted after the old track (8 bars, 19.2 s), not over its end.
    assert t["bridge"] == {"start": pytest.approx(19.2), "end": pytest.approx(24.0), "bars": [9, 10]}
    assert t["from"] == first["id"] and t["id"] == loop["id"] and t["switch_at"] == pytest.approx(24.0)
    assert loop["artists"] == ["Oasis"] and loop["genres"] == ["Rock"]
    # The new loop's own prompt, with the change asked for in place of "one steady groove throughout".
    assert t["prompt"] == loop["prompts"]["backing"].replace("one steady groove throughout",
                                                             "smooth gradual transition, bringing in rock early")
    assert t["prompt"].endswith("100 BPM, E major")

    folder = out_dir / "loops" / loop["id"]
    old, _ = sf.read(out_dir / "loops" / first["id"] / "mix.wav", always_2d=True)
    new, _ = sf.read(folder / "mix.wav", always_2d=True)
    clip, _ = sf.read(folder / "transition.wav", always_2d=True)
    b = round(24.0 * SR)
    assert len(clip) == len(old) + round(4.8 * SR) + len(new)
    # Same tempo: the old and new mixes exactly as heard either side of the DJ-mixed transition.
    assert np.allclose(clip[:len(old)], old, atol=1e-4) and np.allclose(clip[b:], new, atol=1e-4)
    gap = clip[len(old):b]
    assert np.isfinite(gap).all() and np.abs(gap).max() <= 1.0 and np.abs(gap).max() > 0.01
    assert not (folder / "transition_nofade.wav").exists()

    # and it chains
    again = client.post("/api/transitions", json={"from": loop["id"], "artists": "Frank Sinatra"})
    assert again.status_code == 200


def test_live_transition_with_a_tempo_change_crossfades_the_models_render(client, out_dir):
    first = client.post("/api/loops", json=BASE).get_json()
    t = client.post("/api/transitions", json={"from": first["id"], "artists": "Oasis", "tempo": 120})
    assert t.status_code == 200, t.get_json()
    loop = t.get_json()["loop"]

    folder = out_dir / "loops" / loop["id"]
    old, _ = sf.read(out_dir / "loops" / first["id"] / "mix.wav", always_2d=True)
    new, _ = sf.read(folder / "mix.wav", always_2d=True)
    clip, _ = sf.read(folder / "transition.wav", always_2d=True)
    hard, _ = sf.read(folder / "transition_nofade.wav", always_2d=True)
    f, b = round(generate.FADE_SECONDS * SR), len(old) + round(4.8 * SR)
    assert len(clip) == len(hard) == b + len(new)
    # Exactly the old and new mixes outside the two short crossfades; the no-fade clip is exact right up to the joins.
    assert np.allclose(clip[:len(old) - f], old[:-f], atol=1e-4) and np.allclose(clip[b + f:], new[f:], atol=1e-4)
    assert np.allclose(hard[:len(old)], old, atol=1e-4) and np.allclose(hard[b:], new, atol=1e-4)


@pytest.mark.parametrize("body,code", [({"from": "0123456789ab"}, 404), ({"from": "../x"}, 400), ({}, 400)])
def test_live_transition_errors(client, body, code):
    assert client.post("/api/transitions", json=body).status_code == code


def test_longest_silence():
    from services.loops.live import longest_silence

    sr = 1000
    audio = np.full((2, 3 * sr), 0.5, np.float32)
    audio[:, 1000:1700] = 0.001  # 0.7 s quiet
    assert longest_silence(audio, sr, level=0.5) == pytest.approx(0.7)
    assert longest_silence(np.full((2, sr), 0.5, np.float32), sr, level=0.5) == 0


def test_live_transition_with_a_pause_is_regenerated(client):
    first = client.post("/api/loops", json=BASE).get_json()
    client.fake.calls.clear()
    real, takes = client.fake.inpaint, []

    def pause_first(audio, regions, prompt, seed, cfg=3.0):
        out = real(audio, regions, prompt, seed, cfg)
        if not takes:  # the first take stops for a second in the middle of the transition
            (start, _), = regions
            a = round((start + 1.0) * SR)
            out[:, a:a + SR] = 0
        takes.append(seed)
        return out

    client.fake.inpaint = pause_first
    t = client.post("/api/transitions", json={"from": first["id"], "artists": "Oasis"}).get_json()["transition"]
    assert len(takes) == 2 and takes[0] != takes[1]
    assert t["timings"]["transition_attempts"] == 2 and not any("pause" in w for w in t["warnings"])


def test_live_transition_replaces_the_last_transition_of_a_track_with_sections(client, out_dir):
    first = client.post("/api/loops", json={**BASE, "transitions": 8, "length": 1}).get_json()
    sections, joins = first["section_regions"], first["transition_regions"]
    assert len(sections) >= 2
    last = joins[-1]  # leads from the last section back to the first
    r = client.post("/api/transitions", json={"from": first["id"], "artists": "Oasis", "transition_bars": 2})
    assert r.status_code == 200, r.get_json()
    t, loop = r.get_json()["transition"], r.get_json()["loop"]

    # The new transition takes the old last transition's place: A -> [a->b] -> B -> [b->new] -> new.
    assert {k: last[k] for k in ("start", "end", "bars")} == t["replaced"]
    assert t["bridge"]["start"] == pytest.approx(last["start"]) and t["bridge"]["bars"][0] == last["bars"][0]
    assert t["switch_at"] == pytest.approx(last["start"] + 2 * 2.4)

    old, _ = sf.read(out_dir / "loops" / first["id"] / "mix.wav", always_2d=True)
    new, _ = sf.read(out_dir / "loops" / loop["id"] / "mix.wav", always_2d=True)
    clip, _ = sf.read(out_dir / "loops" / loop["id"] / "transition.wav", always_2d=True)
    cut, b = round(last["start"] * SR), round(t["switch_at"] * SR)
    assert len(clip) == cut + round(4.8 * SR) + len(new)
    assert np.allclose(clip[:cut], old[:cut], atol=1e-4) and np.allclose(clip[b:], new, atol=1e-4)


def test_live_transition_after_a_single_loop_is_appended(client):
    first = client.post("/api/loops", json=BASE).get_json()
    t = client.post("/api/transitions", json={"from": first["id"], "artists": "Oasis"}).get_json()["transition"]
    assert t["replaced"] is None and t["bridge"]["start"] == pytest.approx(first["seconds"])


def test_live_section_prompts_name_the_soloist_and_keep_one_groove(client):
    # An older session's prompt, from before the start page named the soloist: reused when the style doesn't change.
    old = ("TrackType: Music, a backing track for a soloist to improvise over, piano chords, electric bass and drums, "
           "moving through distinct sections, changing every 16 bars, no lead melody, 100 BPM, E major")
    first = client.post("/api/loops", json={**BASE, "prompt": old}).get_json()
    for body in ({"from": first["id"]}, {"from": first["id"], "artists": "Oasis", "genres": "Rock"}):
        r = client.post("/api/transitions", json=body).get_json()
        backing = r["loop"]["prompts"]["backing"]
        assert "for a guitar soloist to improvise over" in backing, backing
        assert "one steady groove throughout" in backing and "changing every" not in backing
        assert backing.count("no lead melody") == 1 and backing.count("no lead guitar") == 1
        tr = r["transition"]["prompt"]
        assert "backing track for a guitar soloist" in tr and "no lead melody, no lead guitar" in tr, tr


def test_transition_brings_in_what_is_new_in_the_next_section():
    from services.loops.live import TRANSITION_CFG, transition_prompt

    spec = lambda **kw: generate.spec_from_params({**BASE, **kw})
    a = spec(genres="Pop", artists="Ed Sheeran")
    # a new genre: named, and only in the transition (B's own loop is one steady groove)
    text, cfg = transition_prompt(a, b := spec(genres="Rock", artists="Oasis"))
    assert "smooth gradual transition, bringing in rock early" in text and cfg == TRANSITION_CFG
    assert "one steady groove throughout" in b.style.prompt and "bringing in" not in b.style.prompt
    # the same genre, a new artist: the artist's new tags
    text, _ = transition_prompt(a, spec(genres="Pop", artists="Oasis"))
    assert "bringing in pop rock, britpop and indie early" in text, text
    # nothing new: B's prompt as it is, with the section transitions' guidance
    text, cfg = transition_prompt(a, a)
    assert text == a.style.prompt and cfg == generate.TRANSITION_CFG


def test_every_live_section_keeps_the_players_instrument_in_call_mode(client):
    """A chain of Next sections (which send only the new style) in call mode with piano: every backing prompt names
    the pianist and leaves the lead out, and every section's calls are still piano."""
    start = {"instrument": "piano", "artists": "Frank Sinatra", "genres": "Jazz", "tempo": 100, "mode": "call",
             "bars": 2, "sections": 1, "section_bars": 8, "seed": 3}  # as the start page sends it: no prompt
    loop = client.post("/api/loops", json=start).get_json()
    styles = [{"artists": "Oasis", "genres": "Rock"}, {"genres": "Funk", "key": "Eb minor"}, {}]  # {}: same style
    for style in styles:
        r = client.post("/api/transitions", json={"from": loop["id"], **style})
        assert r.status_code == 200, r.get_json()
        loop = r.get_json()["loop"]
        backing, transition = loop["prompts"]["backing"], r.get_json()["transition"]["prompt"]
        for prompt in (backing, transition):
            assert "for a piano soloist to improvise over" in prompt, prompt
            assert prompt.count("no lead melody, no lead piano") == 1, prompt
        assert "one steady groove throughout" in backing and "bringing in" not in backing
        assert loop["instrument"] == "piano" and loop["trading_bars"] == 2 and loop["call_regions"]
        assert "piano" in loop["prompts"]["call"], loop["prompts"]["call"]
