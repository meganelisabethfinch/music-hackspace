import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from services.loops import generate
from scripts import call_response
from services.loops.generate import call_envelope, generate_loop, spec_from_params
from services.loops.prompts import backing_prompt, band, call_prompt
from services.loops.types import CallPattern, Grid, Key, LoopError, default_variations

from .conftest import SR, FakeBackend

BASE = {"instrument": "guitar", "artists": "Ed Sheeran", "genres": "Pop", "key": "E major", "tempo": 100}


def call_params(bars, **kw):
    return {**BASE, "mode": "call", "bars": bars, "seed": 7, **kw}


# ---------- Regions, variations, loop length ----------

@pytest.mark.parametrize("bars,variations,loop_bars", [(1, 4, 8), (2, 2, 8), (4, 2, 16)])
def test_default_variations_and_loop_length(bars, variations, loop_bars):
    spec = spec_from_params(call_params(bars))
    assert default_variations(bars) == variations
    assert spec.call.variations == variations
    assert spec.loop_bars == loop_bars
    assert spec.seconds == pytest.approx(loop_bars * 2.4)  # 100 BPM: 2.4 s per bar


@pytest.mark.parametrize("bars", [1, 2, 4])
def test_regions_alternate_and_tile_the_loop(bars):
    grid = Grid(100, Key.parse("E major"))
    call = CallPattern(bars, "guitar", default_variations(bars))
    calls, gaps = call.calls(grid), call.gaps(grid)
    assert [r.variation for r in calls] == list(range(call.variations))
    spans = sorted([(r.start, r.end) for r in calls + gaps])
    assert spans[0][0] == 0 and spans[-1][1] == pytest.approx(grid.seconds(call.cycle_bars))
    for (_, end), (start, _) in zip(spans, spans[1:]):
        assert start == pytest.approx(end)  # no holes, no overlaps
    for c, g in zip(calls, gaps):
        assert c.end - c.start == pytest.approx(bars * 2.4)
        assert g.start == pytest.approx(c.end)  # each call is followed by its gap
        assert g.bars == (c.bars[1] + 1, c.bars[1] + bars)


def test_play_mode_is_eight_bars():
    spec = spec_from_params({**BASE, "mode": "play"})
    assert spec.call is None and spec.loop_bars == 8


# ---------- Validation ----------

@pytest.mark.parametrize("text,root,mode", [
    ("E major", 4, "major"), ("F# minor", 6, "minor"), ("Bb major", 10, "major"), ("eb minor", 3, "minor"),
    ("C# major", 1, "major"), ("Gb minor", 6, "minor"),
])
def test_key_parsing(text, root, mode):
    k = Key.parse(text)
    assert (k.root, k.mode) == (root, mode)


@pytest.mark.parametrize("bad", [
    {"key": "H major"}, {"key": "E"}, {"key": "E dorian"}, {"tempo": 30}, {"tempo": 300}, {"tempo": "fast"},
    {"mode": "call", "bars": 3}, {"mode": "call", "instrument": ""}, {"mode": "jam"},
    {"mode": "call", "bars": 4, "variations": 8, "tempo": 60},  # 64 bars at 60 BPM = 256 s
])
def test_bad_input_raises(bad):
    with pytest.raises(LoopError):
        spec_from_params({**BASE, **bad})


# ---------- Prompts ----------

def test_sections_clause_is_replaced():
    prompt = ("TrackType: Music, Genre: Pop, a pop backing track for a soloist to improvise over, piano chords, "
              "moving through distinct sections, changing every 16 bars, no lead melody, 100 BPM, E major")
    style = backing_prompt(Grid(100, Key.parse("E major")), "guitar", prompt=prompt)
    assert "distinct sections" not in style.prompt
    assert "one steady groove throughout, no lead melody" in style.prompt


def test_built_prompt_drops_player_instrument_tags():
    style = backing_prompt(Grid(100, Key.parse("E major")), "guitar", ["Ed Sheeran"], ["Pop"])
    text = style.prompt
    assert text.startswith("TrackType: Music, Genre: Pop")
    assert "one steady groove throughout" in text and "no lead melody" in text
    assert "100 BPM" in text and "E major" in text
    # the band and the artist tags: no guitar part and no guitar tags (the guitarist is the soloist)
    middle = text.split("improvise over, ")[1].split(", one steady groove")[0]
    assert "guitar" not in middle, middle


def test_call_prompts():
    grid = Grid(100, Key.parse("E major"))
    assert call_prompt(CallPattern(2, "guitar"), grid).startswith("solo electric guitar, short melodic lick phrase")
    assert "short drum fill phrase" in call_prompt(CallPattern(2, "drums"), grid)


# ---------- Generation with a fake backend ----------

def test_local_call_loop_gates_gaps_to_zero(out_dir):
    spec = spec_from_params(call_params(2))
    fake = FakeBackend()
    loop = generate_loop(spec, choose=lambda pref, w: fake)

    kinds = [c[0] for c in fake.calls]
    assert kinds == ["text_to_audio", "inpaint"]  # one backing pass, one inpaint pass for every call
    assert len(fake.calls[1][1]) == spec.call.variations

    call, sr = sf.read(loop.call_path, always_2d=True)
    assert sr == SR
    n = round(spec.seconds * SR)
    for g in loop.gaps:
        assert np.all(call[round(g.start * SR):round(g.end * SR)] == 0)
    for c in loop.calls:
        mid = call[round(c.start * SR) + 400:round(c.end * SR) - 400]
        assert np.abs(mid).max() > 0.1
    for path in (loop.backing_path, loop.call_path, loop.mix_path):
        assert sf.info(path).frames == n  # every file is exactly the loop length
    assert np.abs(sf.read(loop.mix_path)[0]).max() == pytest.approx(0.95, abs=1e-3)
    # The player's bars are the backing exactly, even though the model re-played them (the fake adds noise there).
    backing, _ = sf.read(loop.backing_path, always_2d=True)
    heard, _ = sf.read(loop.mix_path, always_2d=True)
    for g in loop.gaps:  # the mix is only peak-normalised, so each gap is the backing times one constant
        h, b = heard[round(g.start * SR):round(g.end * SR)], backing[round(g.start * SR):round(g.end * SR)]
        assert np.allclose(h, b * (h * b).sum() / (b * b).sum(), atol=2e-4)
    assert fake.calls[1][0] == "inpaint" and loop.prompts["call"].endswith("E major")
    assert loop.prompts["call"].startswith("a unique solo electric guitar lead playing a short melodic lick over the top")
    assert loop.prompts["backing"] not in loop.prompts["call"]  # the backing is in the inpaint source, not the prompt
    assert loop.prompts["call"] == call_response.lead_prompt("electric guitar", 100, "E major")
    assert set(loop.timings) >= {"load", "backing", "call", "checks", "save"}


def test_play_mode_loop(out_dir):
    spec = spec_from_params({**BASE, "mode": "play", "seed": 3})
    loop = generate_loop(spec, choose=lambda pref, w: FakeBackend())
    assert loop.call_path is None and loop.calls == []
    assert sf.info(loop.mix_path).frames == round(spec.seconds * SR)


def test_envelope_is_exactly_zero_outside_calls():
    grid = Grid(120, Key.parse("C major"))
    call = CallPattern(1, "guitar", 4)
    env = call_envelope(round(grid.seconds(call.cycle_bars) * SR), SR, call.calls(grid))
    for g in call.gaps(grid):
        assert not env[round(g.start * SR):round(g.end * SR)].any()
    c = call.calls(grid)[0]
    assert env[round(c.start * SR)] == 0 and env[round((c.start + c.end) / 2 * SR)] == 1


def test_api_path_places_one_phrase_per_variation(out_dir):
    spec = spec_from_params(call_params(1))
    api = FakeBackend(name="api", max_regions=1)
    loop = generate_loop(spec, choose=lambda pref, w: api)

    phrases = [c for c in api.calls[1:]]
    assert [c[0] for c in phrases] == ["text_to_audio"] * 4  # no inpaint on the API
    assert [c[1] for c in phrases] == [pytest.approx(2.4)] * 4
    assert len({c[2] for c in phrases}) == 4  # different seeds -> different calls
    assert loop.backend == "api" and loop.check.calls_in_key is True
    call, _ = sf.read(loop.call_path, always_2d=True)
    for c in loop.calls:
        assert np.abs(call[round(c.start * SR) + 400:round(c.end * SR) - 400]).max() > 0.1


def test_local_failure_redoes_whole_loop_on_api(out_dir, monkeypatch):
    monkeypatch.setenv("STABILITY_API_KEY", "test")
    spec = spec_from_params(call_params(2))
    local, api = FakeBackend(fail_on="inpaint"), FakeBackend(name="api", max_regions=1)
    loop = generate_loop(spec, "auto", choose=lambda pref, w: local, api_fallback=lambda: api)
    assert loop.backend == "api"
    assert api.calls[0][0] == "text_to_audio" and len(api.calls) == 1 + spec.call.variations  # backing redone too
    assert any("redid the whole loop" in w for w in loop.warnings)


def test_explicit_local_does_not_fall_back(out_dir, monkeypatch):
    monkeypatch.setenv("STABILITY_API_KEY", "test")
    spec = spec_from_params(call_params(2))
    with pytest.raises(RuntimeError):
        generate_loop(spec, "local", choose=lambda pref, w: FakeBackend(fail_on="inpaint"),
                      api_fallback=lambda: pytest.fail("must not use the API"))


def test_auto_uses_api_when_local_model_wont_load(monkeypatch):
    from services.loops import backends

    monkeypatch.setenv("STABILITY_API_KEY", "test")
    monkeypatch.setattr(backends, "LocalBackend", lambda: (_ for _ in ()).throw(RuntimeError("no weights")))
    warnings = []
    assert backends.choose_backend("auto", warnings).name == "api"
    assert "no weights" in warnings[0]


# ---------- Route ----------

@pytest.fixture
def client(out_dir, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "AUDIO_DIR", out_dir)
    monkeypatch.setattr(app_module.sessions, "prepare_backing", lambda path: None)
    monkeypatch.setattr(generate, "choose_backend", lambda pref, w: FakeBackend())
    return app_module.app.test_client()


def test_route_returns_loop(client):
    r = client.post("/api/loops", json=call_params(2))
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert body["bars"] == 8 and body["trading_bars"] == 2 and body["seed"] == 7
    assert body["key"] == "E major" and body["bpm"] == 100 and body["bar_seconds"] == pytest.approx(2.4)
    assert body["mix_url"].startswith("/media/loops/") and body["mix_url"].endswith("/mix.wav")
    assert body["call_url"].endswith("/call.wav")
    # Fields the session player reads: it plays the mix, the chord metrics get the backing stem.
    assert body["audioUrl"] == body["mix_url"] and body["file"].endswith("/backing.wav")
    assert body["waveformUrl"].startswith("/api/waveform/loops/")
    assert [r["variation"] for r in body["call_regions"]] == [0, 1]
    assert body["call_regions"][0] == {"start": 0.0, "end": 4.8, "bars": [1, 2], "variation": 0}
    assert body["gap_regions"][0] == {"start": 4.8, "end": 9.6, "bars": [3, 4]}
    assert {"backing", "call"} <= set(body["prompts"])
    assert {"bpm_found", "key_found", "key_ok", "tail_ok", "call_key_fits", "calls_in_key"} <= set(body["check"])


def test_route_accepts_start_page_strings(client):
    r = client.post("/api/loops", json={k: str(v) for k, v in call_params(4).items()})
    assert r.status_code == 200 and r.get_json()["bars"] == 16


@pytest.mark.parametrize("bad", [{"key": "Q minor"}, {"tempo": 20}, {"bars": 3}, {"tempo": 40, "bars": 4, "variations": 4},
                                 {"backend": "cloud"}])
def test_route_400(client, bad):
    r = client.post("/api/loops", json={**call_params(2), **bad})
    assert r.status_code == 400 and "error" in r.get_json()


def test_route_502_on_generation_failure(out_dir, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "AUDIO_DIR", out_dir)
    monkeypatch.delenv("STABILITY_API_KEY", raising=False)
    monkeypatch.setattr(generate, "choose_backend", lambda pref, w: FakeBackend(fail_on="text_to_audio"))
    r = app_module.app.test_client().post("/api/loops", json=call_params(2))
    assert r.status_code == 502


# ---------- /session ----------

def _session_config(response):
    import json
    import re

    return json.loads(re.search(r'id="session-config" type="application/json">(.*?)</script>',
                                response.get_data(as_text=True), re.S).group(1))


def test_session_from_start_asks_for_a_loop(client):
    params = {k: str(v) for k, v in call_params(2).items()}
    r = client.get("/session", query_string=params)
    assert r.status_code == 200
    config = _session_config(r)
    assert config["loop"] == params  # posted as is to /api/loops by the page
    assert config["generate"] is None and config["track"] is None


def test_session_without_mode_keeps_full_length_generate(client):
    config = _session_config(client.get("/session", query_string={"prompt": "jazz", "duration": "30"}))
    assert config["loop"] is None and config["generate"]["prompt"] == "jazz"


def test_session_without_settings_has_nothing_to_play(client):
    config = _session_config(client.get("/session"))
    assert config["loop"] is None and config["generate"] is None and config["track"] is None


# ---------- Key check and key retries ----------

from services.loops import checks  # noqa: E402

from .conftest import in_key, off_key  # noqa: E402


@pytest.mark.parametrize("text", ["E major", "A minor", "Bb major", "F# minor"])
def test_check_key_in_and_off_key(text):
    key = Key.parse(text)
    good = checks.check_key(in_key(key, 3.0), SR, key)
    bad = checks.check_key(off_key(key, 3.0), SR, key)
    assert good.fit > 0.95 and good.in_key()
    assert bad.fit < 0.2 and not bad.in_key()
    noise = checks.key_fit(np.random.default_rng(0).standard_normal(SR * 3), SR, key)
    assert 0.45 < noise < 0.7 and noise < checks.MIN_KEY_FIT  # no key at all scores about 7/12


def test_off_key_call_is_regenerated_alone(out_dir):
    spec = spec_from_params(call_params(2))
    fake = FakeBackend(off_key_takes=1)  # the first phrase of the first pass comes out off key
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    passes = [c for c in fake.calls if c[0] == "inpaint"]
    assert len(passes) == 2
    assert len(passes[0][1]) == 2 and passes[1][1] == [passes[0][1][0]]  # only the off-key phrase again
    assert passes[0][2] != passes[1][2]  # with a new seed
    assert loop.check.call_attempts == 2 and loop.check.calls_in_key is True
    assert all(f >= checks.MIN_KEY_FIT for f in loop.check.call_key_fits)
    assert not any("off key" in w for w in loop.warnings)


def test_call_still_off_key_after_retries_warns(out_dir):
    spec = spec_from_params(call_params(2))
    fake = FakeBackend(off_key_takes=100)
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    assert len([c for c in fake.calls if c[0] == "inpaint"]) == generate.CALL_ATTEMPTS
    assert loop.check.calls_in_key is False
    assert any("still off key" in w for w in loop.warnings)


def test_off_key_backing_is_regenerated(out_dir):
    spec = spec_from_params({**BASE, "mode": "play", "seed": 3})
    fake = FakeBackend(off_key_backings=1)
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    seeds = [c[2] for c in fake.calls if c[0] == "text_to_audio"]
    assert len(seeds) == 2 and seeds[0] != seeds[1]
    assert loop.check.key_ok is True and loop.check.backing_attempts == 2


def test_api_off_key_phrase_is_regenerated(out_dir):
    spec = spec_from_params(call_params(2))
    api = FakeBackend(name="api", max_regions=1, off_key_takes=1)
    loop = generate_loop(spec, choose=lambda pref, w: api)
    phrases = [c for c in api.calls[1:]]
    assert len(phrases) == 3  # 2 phrases, then the off-key one again
    assert loop.check.calls_in_key is True and loop.check.call_attempts == 2


def test_route_reports_key_checks(client):
    body = client.post("/api/loops", json=call_params(2)).get_json()
    c = body["check"]
    assert c["key_ok"] is True and c["key_fit"] > 0.9 and c["backing_attempts"] == 1
    assert len(c["call_key_fits"]) == 2 and c["calls_in_key"] is True and c["call_attempts"] == 1


def test_backing_is_generated_long_and_trimmed_to_the_loop(out_dir):
    spec = spec_from_params({**BASE, "mode": "play", "seed": 3})
    fake = FakeBackend()
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    assert fake.calls[0][1] == pytest.approx(spec.seconds + spec.grid.seconds(generate.TAIL_BARS))  # asked for extra
    backing, _ = sf.read(loop.backing_path, always_2d=True)
    assert len(backing) == round(spec.seconds * SR) and np.abs(backing[-40:]).max() > 0.01  # exact length, no silent tail


def test_fading_backing_is_regenerated(out_dir):
    spec = spec_from_params({**BASE, "mode": "play", "seed": 3})
    fake = FakeBackend(fading_backings=1)
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    assert len([c for c in fake.calls if c[0] == "text_to_audio"]) == 2
    assert loop.check.tail_ok is True and loop.check.backing_attempts == 2
    assert checks.bar_loudness(sf.read(loop.backing_path, always_2d=True)[0].T, SR, spec.grid.bar_seconds)[-1] > 0.05


def test_calls_are_inpainted_onto_the_backing(out_dir):
    spec = spec_from_params(call_params(2))
    fake = FakeBackend()
    generate_loop(spec, choose=lambda pref, w: fake)
    kind, regions, _ = fake.calls[1]
    assert kind == "inpaint" and regions == [(r.start, r.end) for r in spec.call.calls(spec.grid)]


# ---------- Sections and inpainted transitions ----------

class WindowSpy(FakeBackend):
    """FakeBackend that also keeps each inpaint window it is given."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.windows = []

    def inpaint(self, audio, regions, prompt, seed, cfg=3.0):
        self.windows.append(audio.copy())
        return super().inpaint(audio, regions, prompt, seed, cfg)


def sections_loop(out_dir, backend, **params):
    spec = spec_from_params({**BASE, "mode": "play", "seed": 7, **params})
    return spec, generate_loop(spec, "local", choose=lambda pref, w: backend, out_dir=out_dir)


@pytest.mark.parametrize("transitions,length,expected", [
    (0, 5, (1, 8)),     # none: one loop, as before
    (16, 5, (4, 16)),   # 300 s / 38.4 s = 8 sections, capped at MAX_SECTIONS
    (8, 1, (3, 8)),     # 60 s / 19.2 s = 3
    (32, 1, (2, 32)),   # under 1 section fits: still 2 (transitions were asked for)
    (4, 5, (4, 8)),     # a section is at least one whole loop
])
def test_plan_sections(transitions, length, expected):
    spec = spec_from_params({**BASE, "mode": "play", "transitions": transitions, "length": length})
    assert (spec.sections, spec.bars_per_section) == expected


def test_call_mode_sections_are_whole_call_cycles():
    spec = spec_from_params(call_params(4, transitions=8))  # 4-bar trading: a 16-bar cycle
    assert spec.bars_per_section == 16


def test_no_transitions_is_a_single_loop(out_dir):
    fake = FakeBackend()
    spec, loop = sections_loop(out_dir, fake, transitions=0)
    assert [c[0] for c in fake.calls] == ["text_to_audio"]
    assert loop.transitions == [] and len(loop.sections) == 1
    assert loop.seconds == pytest.approx(8 * 2.4)


def test_each_section_is_generated_separately_then_joined_by_inpainting(out_dir):
    fake = WindowSpy()
    spec, loop = sections_loop(out_dir, fake, transitions=16, length=2)  # 120 s / 38.4 s -> 3 sections
    assert spec.sections == 3
    kinds = [c[0] for c in fake.calls]
    assert kinds == ["text_to_audio"] * 3 + ["inpaint"] * 3  # one per section, then one per join
    seeds = [c[2] for c in fake.calls if c[0] == "text_to_audio"]
    assert len(set(seeds)) == 3  # a different take for each section
    assert loop.seconds == pytest.approx(3 * 16 * 2.4)
    # Each transition is the last 2 bars of its section; the last one ends the track (and leads to the start).
    assert [t.start for t in loop.transitions] == pytest.approx([(16 * (i + 1) - 2) * 2.4 for i in range(3)])
    assert [t.end for t in loop.transitions] == pytest.approx([16 * (i + 1) * 2.4 for i in range(3)])
    # The model sees 4 bars either side and inpaints only the 2 transition bars.
    for _, regions, _ in [c for c in fake.calls if c[0] == "inpaint"]:
        (start, end), = regions
        assert (start, end) == (pytest.approx(4 * 2.4), pytest.approx(6 * 2.4))
    assert all(w.shape[1] == round(10 * 2.4 * SR) for w in fake.windows)
    j = loop.to_json()
    assert j["bars"] == 48 and j["section_bars"] == 16 and j["loop_bars"] == 8
    assert len(j["section_regions"]) == 3 and len(j["transition_regions"]) == 3


def test_last_transition_hears_the_start_of_the_track(out_dir):
    fake = WindowSpy()
    _, loop = sections_loop(out_dir, fake, transitions=8, length=1)
    backing, sr = sf.read(loop.backing_path, always_2d=True)
    after = fake.windows[-1][:, -round(4 * 2.4 * SR):]  # the 4 bars after the wrap-around transition
    np.testing.assert_allclose(after.T, backing[:round(4 * 2.4 * sr)], atol=1e-3)


def test_audio_outside_transitions_is_untouched(out_dir):
    fake = FakeBackend()
    _, loop = sections_loop(out_dir, fake, transitions=8, length=1)
    backing, sr = sf.read(loop.backing_path, always_2d=True)
    section = round(8 * 2.4 * sr)
    first_loop = backing[:round(6 * 2.4 * sr)]  # section 1 before its transition
    np.testing.assert_allclose(backing[section:section + len(first_loop)], first_loop, atol=1e-3)  # same fake take
    assert np.abs(backing[round(6.5 * 2.4 * sr):round(7.5 * 2.4 * sr)] - first_loop[:round(2.4 * sr)]).max() > 0.01


def test_api_transitions_are_one_region_per_request(out_dir):
    fake = FakeBackend(name="api", max_regions=1)
    spec = spec_from_params({**BASE, "mode": "play", "seed": 7, "transitions": 8, "length": 1})
    generate_loop(spec, "api", choose=lambda pref, w: fake, out_dir=out_dir)
    assert all(len(c[1]) == 1 for c in fake.calls if c[0] == "inpaint")


def test_calls_repeat_through_sections_except_in_transitions(out_dir):
    fake = FakeBackend()
    spec = spec_from_params(call_params(1, transitions=8, length=1))  # 1-bar trading: calls on odd bars of 8
    loop = generate_loop(spec, "local", choose=lambda pref, w: fake, out_dir=out_dir)
    assert spec.sections == 3 and spec.bars_per_section == 8
    # 4 calls per 8-bar section, minus the one in bars 7-8 (the transition): 3 per section.
    assert [c.bars[0] for c in loop.calls] == [1, 3, 5, 9, 11, 13, 17, 19, 21]
    assert len(loop.gaps) == 12
    for c in loop.calls:
        assert not any(c.start < t.end and t.start < c.end for t in loop.transitions)


def test_calls_without_demucs_still_work_and_warn(out_dir):
    fake = FakeBackend()
    loop = generate_loop(spec_from_params(call_params(2)), "local", choose=lambda pref, w: fake, out_dir=out_dir)
    assert loop.calls and any("demucs is not installed" in w for w in loop.warnings)


def test_separation_can_be_turned_off(out_dir, monkeypatch):
    """The site menu's "Source separation" switch: off, demucs is never asked for (even when installed) and there
    is no warning about it."""
    from scripts import call_response

    monkeypatch.setattr(call_response, "demucs_available", lambda: True)
    asked = []
    monkeypatch.setattr(call_response, "demucs_lead", lambda instrument: asked.append(instrument))
    assert spec_from_params(call_params(2)).call.separate
    spec = spec_from_params(call_params(2, separation=False))
    assert not spec.call.separate
    fake = FakeBackend()
    loop = generate_loop(spec, "local", choose=lambda pref, w: fake, out_dir=out_dir)
    assert loop.calls and asked == [] and not any("demucs" in w for w in loop.warnings)
    generate_loop(spec_from_params(call_params(2)), "local", choose=lambda pref, w: fake, out_dir=out_dir)
    assert asked == ["electric guitar"]


# ---------- Start page: sections x section bars, optional key ----------

def test_sections_and_section_bars_from_the_start_page():
    spec = spec_from_params({**BASE, "mode": "play", "sections": 3, "section_bars": 16})
    assert (spec.sections, spec.bars_per_section) == (3, 16)
    # call mode: 4-bar trading fits an 8-bar section (one exchange: 4 bars call, 4 bars you)
    spec = spec_from_params(call_params(4, sections=2, section_bars=8))
    assert (spec.sections, spec.bars_per_section) == (2, 8)


def test_no_key_picks_one_from_the_seed_and_puts_it_in_the_prompt():
    params = {**BASE, "mode": "call", "bars": 2, "key": "", "seed": 11,
              "prompt": "TrackType: Music, a backing track, one steady groove throughout, no lead melody, 100 BPM"}
    spec = spec_from_params(params)
    assert spec.grid.key == spec_from_params(params).grid.key  # same seed, same key
    assert spec.style.prompt.endswith(f", 100 BPM, {spec.grid.key}")
    assert str(spec.grid.key) in call_prompt(spec.call, spec.grid)  # the calls are in the same key
    keys = {str(spec_from_params({**params, "seed": s}).grid.key) for s in range(40)}
    assert len(keys) > 5 and any("minor" in k for k in keys) and any("major" in k for k in keys)


def test_a_chosen_key_is_not_added_twice_and_a_missing_tempo_is_added():
    spec = spec_from_params({**BASE, "mode": "play", "key": "C# major", "tempo": 128,
                             "prompt": "TrackType: Music, a backing track, C# major"})
    assert spec.style.prompt == ("TrackType: Music, a backing track, C# major, one steady groove throughout, "
                                 "no lead melody, no lead guitar, 128 BPM")


def test_built_prompt_names_the_soloist_and_leaves_its_lead_out():
    """Without the start page's prompt (e.g. a live "Next section" in a new style), the same wording as buildPrompt."""
    text = backing_prompt(Grid(100, Key.parse("C major")), "piano", genres=["Jazz"]).prompt
    assert "a jazz backing track for a piano soloist to improvise over" in text
    assert "no lead melody, no lead piano" in text
    assert "for a singer to improvise over" in backing_prompt(Grid(100, Key.parse("C major")), "voice").prompt


@pytest.mark.parametrize("case", json.loads((Path(__file__).parent / "fixtures" / "start_page_prompts.json")
                                            .read_text(encoding="utf-8")))
def test_prompt_matches_what_the_start_page_used_to_build(case):
    """The prompt moved from the start page (jam.ts buildPrompt) to here: the same text for the same settings."""
    grid = Grid(case["tempo"], Key.parse(case["key"]))
    assert backing_prompt(grid, case["instrument"], case["artists"], case["genres"]).prompt == case["prompt"]
    assert band(case["instrument"], case["genres"]) == case["band"]


def test_prompt_preview_is_what_the_loop_is_made_from(monkeypatch):
    import app as app_module
    body = {"instrument": "piano", "artists": "Frank Sinatra", "genres": "Jazz", "tempo": 120, "seed": 5}
    got = app_module.app.test_client().post("/api/prompt", json=body).get_json()
    spec = spec_from_params({**body, "mode": "play"})
    assert got["prompt"] == spec.style.prompt and got["key"] == str(spec.grid.key)  # no key: the same one picked
    assert got["band"] == ["rhythm guitar comping", "walking upright bass", "brushed drums"]
    assert "for a piano soloist" in got["prompt"] and got["prompt"].endswith(f"120 BPM, {spec.grid.key}")


@pytest.mark.parametrize("bars,section_bars,variations", [(4, 8, 1), (4, 16, 2), (4, 32, 2), (2, 8, 2), (1, 8, 4),
                                                         (2, 4, 1)])
def test_a_section_holds_as_many_different_calls_as_fit(bars, section_bars, variations):
    """4-bar trading in an 8-bar section is one exchange (4 bars call, 4 bars you): one call, and the section stays
    8 bars rather than being rounded up to two calls' 16."""
    spec = spec_from_params(call_params(bars, sections=2, section_bars=section_bars))
    assert spec.call.variations == variations
    assert spec.bars_per_section == max(section_bars, 2 * bars)
