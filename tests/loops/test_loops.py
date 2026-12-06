"""The essentials of loop generation, with a stand-in model (conftest.FakeBackend): no weights, no API calls."""
import numpy as np
import pytest
import soundfile as sf

from services.loops import generate, notes
from services.loops.generate import generate_loop, spec_from_params
from services.loops.prompts import backing_prompt, call_prompt
from services.loops.types import Grid, Key

from .conftest import SR, FakeBackend

BASE = {"instrument": "guitar", "artists": "Ed Sheeran", "genres": "Pop", "key": "E major", "tempo": 100}


def call_params(bars, **kw):
    return {**BASE, "mode": "call", "bars": bars, "seed": 7, **kw}


@pytest.fixture
def client(out_dir, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "AUDIO_DIR", out_dir)
    monkeypatch.setattr(app_module.sessions, "prepare_backing", lambda path: None)
    monkeypatch.setattr(generate, "choose_backend", lambda pref, w: FakeBackend())
    return app_module.app.test_client()


# ---------- Generating ----------

def test_play_mode_loop(out_dir):
    spec = spec_from_params({**BASE, "mode": "play", "seed": 3})
    loop = generate_loop(spec, choose=lambda pref, w: FakeBackend())
    assert loop.call_path is None and loop.calls == []
    assert sf.info(loop.mix_path).frames == round(spec.seconds * SR)


def test_call_mode_loop_is_silent_where_the_player_answers(out_dir):
    spec = spec_from_params(call_params(2))
    loop = generate_loop(spec, choose=lambda pref, w: FakeBackend())
    call, _ = sf.read(loop.call_path, always_2d=True)
    reach = round((notes.REACH + notes.LOOKBACK) * SR)  # a call may start this early, to keep the attack of its note
    for g in loop.gaps:
        assert np.all(call[round(g.start * SR):round(g.end * SR) - reach] == 0)
    for c in loop.calls:
        assert np.abs(call[round(c.start * SR) + 400:round(c.end * SR) - 400]).max() > 0.1
    for path in (loop.backing_path, loop.call_path, loop.mix_path):
        assert sf.info(path).frames == round(spec.seconds * SR)


def test_sections_are_generated_separately_then_joined_by_inpainting(out_dir):
    fake = FakeBackend()
    spec = spec_from_params({**BASE, "mode": "play", "seed": 7, "sections": 3, "section_bars": 16})
    loop = generate_loop(spec, "local", choose=lambda pref, w: fake, out_dir=out_dir)
    assert [c[0] for c in fake.calls] == ["text_to_audio"] * 3 + ["inpaint"] * 3  # one per section, one per join
    assert len({c[2] for c in fake.calls if c[0] == "text_to_audio"}) == 3  # a different take for each section
    assert loop.seconds == pytest.approx(3 * 16 * 2.4) and len(loop.transitions) == 3


def test_final_transition_fits_when_repeated_parts_round_short():
    spec = spec_from_params(call_params(2, tempo=76, sections=2, section_bars=16))
    fake = FakeBackend()
    end = generate.transition_regions(spec)[-1].end
    track = np.zeros((2, round(end * SR) - 1), dtype=np.float32)
    backing, mix, _, regions = generate.join_sections(spec, fake, track, track, None)
    assert backing.shape == mix.shape == track.shape
    assert len(regions) == 2


def test_auto_uses_api_when_local_model_wont_load(monkeypatch):
    from services.loops import backends

    monkeypatch.setenv("STABILITY_API_KEY", "test")
    monkeypatch.setattr(backends, "LocalBackend", lambda: (_ for _ in ()).throw(RuntimeError("no weights")))
    warnings = []
    assert backends.choose_backend("auto", warnings).name == "api"
    assert "no weights" in warnings[0]


@pytest.mark.parametrize("bars,section_bars,variations", [(4, 8, 1), (4, 16, 2), (2, 8, 2), (1, 8, 4)])
def test_a_section_holds_as_many_different_calls_as_fit(bars, section_bars, variations):
    """4-bar trading in an 8-bar section is one exchange (4 bars call, 4 bars you): one call, still 8 bars."""
    spec = spec_from_params(call_params(bars, sections=2, section_bars=section_bars))
    assert spec.call.variations == variations and spec.bars_per_section == section_bars


# ---------- Prompts ----------

def test_backing_prompt_names_the_soloist_and_leaves_the_instrument_out():
    text = backing_prompt(Grid(100, Key.parse("C major")), "piano", genres=["Jazz"]).prompt
    assert "a jazz backing track for a piano soloist to improvise over" in text
    assert "one steady groove throughout, no lead melody, no piano, 100 BPM, C major" in text


def test_no_key_picks_one_from_the_seed_for_the_backing_and_the_calls():
    params = {**BASE, "mode": "call", "bars": 2, "key": "", "seed": 11}
    spec = spec_from_params(params)
    assert spec.grid.key == spec_from_params(params).grid.key  # same seed, same key
    assert spec.style.prompt.endswith(f", {spec.grid.key}") and str(spec.grid.key) in call_prompt(spec.call, spec.grid)


def test_prompt_preview_is_what_the_loop_is_made_from(client):
    body = {"instrument": "piano", "artists": "Frank Sinatra", "genres": "Jazz", "tempo": 120, "seed": 5}
    got = client.post("/api/prompt", json=body).get_json()
    spec = spec_from_params({**body, "mode": "play"})
    assert got["prompt"] == spec.style.prompt and got["key"] == str(spec.grid.key)


# ---------- Route ----------

def test_route_returns_loop(client):
    r = client.post("/api/loops", json=call_params(2))
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert body["trading_bars"] == 2 and body["key"] == "E major" and body["bpm"] == 100
    assert body["audioUrl"] == body["mix_url"] and body["file"].endswith("/backing.wav")  # what the session page reads
    assert body["call_regions"] and body["gap_regions"]


@pytest.mark.parametrize("bad", [{"key": "Q minor"}, {"tempo": 20}, {"bars": 3}, {"backend": "cloud"}])
def test_route_400(client, bad):
    r = client.post("/api/loops", json={**call_params(2), "take": "invalid-loop-test", **bad})
    assert r.status_code == 400 and "error" in r.get_json()
