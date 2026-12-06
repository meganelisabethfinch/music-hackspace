"""The essentials of live "Next section" transitions, with a stand-in model (conftest.FakeBackend)."""
import numpy as np
import pytest
import soundfile as sf

from services.loops import generate

from .conftest import SR, FakeBackend

BASE = {"instrument": "guitar", "artists": "Ed Sheeran", "genres": "Pop", "key": "E major", "tempo": 100, "mode": "play"}


@pytest.fixture
def client(out_dir, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "AUDIO_DIR", out_dir)
    monkeypatch.setattr(app_module.sessions, "prepare_backing", lambda path: None)
    monkeypatch.setattr(generate, "choose_backend", lambda pref, w: FakeBackend())
    return app_module.app.test_client()


def test_transition_clip_is_old_track_then_gap_then_new_loop(client, out_dir):
    first = client.post("/api/loops", json=BASE).get_json()
    r = client.post("/api/transitions", json={"from": first["id"], "artists": "Oasis", "genres": "Rock"})
    assert r.status_code == 200, r.get_json()
    t, loop = r.get_json()["transition"], r.get_json()["loop"]
    assert t["bridge"] == {"start": pytest.approx(19.2), "end": pytest.approx(24.0), "bars": [9, 10]}

    old, _ = sf.read(out_dir / "loops" / first["id"] / "mix.wav", always_2d=True)
    new, _ = sf.read(out_dir / "loops" / loop["id"] / "mix.wav", always_2d=True)
    clip, _ = sf.read(out_dir / "loops" / loop["id"] / "transition.wav", always_2d=True)
    b = round(24.0 * SR)
    assert len(clip) == len(old) + round(4.8 * SR) + len(new)
    assert np.allclose(clip[:len(old)], old, atol=1e-4) and np.allclose(clip[b:], new, atol=1e-4)


def test_transition_replaces_the_last_transition_of_a_track_with_sections(client):
    first = client.post("/api/loops", json={**BASE, "sections": 2, "section_bars": 16}).get_json()
    last = first["transition_regions"][-1]  # leads from the last section back to the first
    t = client.post("/api/transitions", json={"from": first["id"], "artists": "Oasis"}).get_json()["transition"]
    # A -> [a->b] -> B -> [b->new] -> new
    assert {k: last[k] for k in ("start", "end", "bars")} == t["replaced"]
    assert t["bridge"]["start"] == pytest.approx(last["start"])


def test_transition_brings_in_what_is_new_in_the_next_section():
    from services.loops.live import TRANSITION_CFG, transition_prompt

    spec = lambda **kw: generate.spec_from_params({**BASE, **kw})
    a = spec(genres="Pop", artists="Ed Sheeran")
    text, cfg = transition_prompt(a, b := spec(genres="Rock", artists="Oasis"))
    assert "smooth gradual transition, bringing in rock early" in text and cfg == TRANSITION_CFG
    assert "bringing in" not in b.style.prompt  # only in the transition: the new loop is one steady groove
    assert transition_prompt(a, a) == (a.style.prompt, generate.TRANSITION_CFG)  # nothing new to bring in


def test_every_live_section_keeps_the_players_instrument_in_call_mode(client):
    """Next section sends only the new style: the instrument, mode and trading carry over from section to section."""
    start = {"instrument": "piano", "artists": "Frank Sinatra", "genres": "Jazz", "tempo": 100, "mode": "call",
             "bars": 2, "sections": 1, "section_bars": 8, "seed": 3}
    loop = client.post("/api/loops", json=start).get_json()
    for style in ({"artists": "Oasis", "genres": "Rock"}, {"genres": "Funk", "key": "Eb minor"}, {}):
        r = client.post("/api/transitions", json={"from": loop["id"], **style})
        assert r.status_code == 200, r.get_json()
        loop = r.get_json()["loop"]
        for prompt in (loop["prompts"]["backing"], r.get_json()["transition"]["prompt"]):
            assert "for a piano soloist to improvise over" in prompt and "no lead melody, no piano" in prompt, prompt
        assert loop["instrument"] == "piano" and loop["trading_bars"] == 2 and "piano" in loop["prompts"]["call"]
