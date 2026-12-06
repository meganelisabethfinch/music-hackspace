import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from services.loops import generate, notes
from services.loops.generate import call_envelope, generate_loop, spec_from_params
from services.loops.prompts import backing_prompt, band, call_prompt
from services.loops.types import CallPattern, Grid, Key, LoopError, default_variations

from .conftest import SR, FakeBackend, off_key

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
    p = call_prompt(CallPattern(2, "guitar"), grid, ["Pop"])
    assert p.startswith("TrackType: Instrument, a warm expressive solo electric guitar track in a pop style")
    assert p.endswith("100 BPM, E major")
    assert "folk and pop style" in call_prompt(CallPattern(2, "piano"), grid, ["Folk", "Pop"])
    drums = call_prompt(CallPattern(2, "drums"), grid)
    assert "solo drum kit track" in drums and "rhythmic fills" in drums and "major" not in drums  # drums have no key
    for name in generate.INSTRUMENTS:  # every instrument gets its own words, positively phrased
        text = call_prompt(CallPattern(2, name), grid)
        assert text.startswith("TrackType: Instrument") and generate.INSTRUMENTS[name][0] in text and " no " not in text


# ---------- Generation with a fake backend ----------

def test_call_loop_is_one_solo_take_cut_into_the_call_bars(out_dir):
    spec = spec_from_params(call_params(2))
    fake = FakeBackend()
    loop = generate_loop(spec, choose=lambda pref, w: fake)

    kinds = [(c[0], c[1]) for c in fake.calls]
    assert [k for k, _ in kinds] == ["text_to_audio", "text_to_audio"]  # the backing, then ONE solo take: no inpaint
    assert kinds[1][1] == pytest.approx(spec.seconds + spec.grid.seconds(generate.TAIL_BARS))  # as long as the loop

    call, sr = sf.read(loop.call_path, always_2d=True)
    assert sr == SR
    n = round(spec.seconds * SR)
    reach = round((notes.REACH + notes.LOOKBACK) * SR)  # a call may start this early, to keep the attack of its note
    for g in loop.gaps:  # silent in the player's bars, apart from the start of the next call
        assert np.all(call[round(g.start * SR):round(g.end * SR) - reach] == 0)
    for c in loop.calls:
        assert np.abs(call[round(c.start * SR) + 400:round(c.end * SR) - 400]).max() > 0.1
    for path in (loop.backing_path, loop.call_path, loop.mix_path):
        assert sf.info(path).frames == n  # every file is exactly the loop length
    assert np.abs(sf.read(loop.mix_path)[0]).max() == pytest.approx(0.95, abs=1e-3)
    # The backing is exact in every bar: mix = backing + call, only peak-normalised.
    backing, _ = sf.read(loop.backing_path, always_2d=True)
    heard, _ = sf.read(loop.mix_path, always_2d=True)
    k = np.abs(heard).max() / np.abs(backing + call).max()
    assert np.allclose(heard, (backing + call) * k, atol=2e-4)
    assert loop.prompts["call"].startswith("TrackType: Instrument, a warm expressive solo electric guitar track")
    assert loop.prompts["call"].endswith("E major") and loop.prompts["backing"] not in loop.prompts["call"]
    assert loop.check.calls_clean is True and loop.check.calls_in_key is True and loop.check.call_attempts == 1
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


def test_api_makes_the_calls_the_same_way(out_dir):
    spec = spec_from_params(call_params(1))
    api = FakeBackend(name="api", max_regions=1)
    loop = generate_loop(spec, choose=lambda pref, w: api)

    assert [c[0] for c in api.calls] == ["text_to_audio"] * 2  # the backing and one solo take: no inpaint, no per-call requests
    assert loop.backend == "api" and loop.check.calls_in_key is True and len(loop.calls) == 4
    call, _ = sf.read(loop.call_path, always_2d=True)
    for c in loop.calls:
        assert np.abs(call[round(c.start * SR) + 400:round(c.end * SR) - 400]).max() > 0.1


def test_local_failure_redoes_whole_loop_on_api(out_dir, monkeypatch):
    monkeypatch.setenv("STABILITY_API_KEY", "test")
    spec = spec_from_params(call_params(2))
    local, api = FakeBackend(fail_on="solo"), FakeBackend(name="api", max_regions=1)
    loop = generate_loop(spec, "auto", choose=lambda pref, w: local, api_fallback=lambda: api)
    assert loop.backend == "api"
    assert len(api.calls) == 2 and api.calls[0][0] == "text_to_audio"  # the backing is redone too, then the solo take
    assert any("redid the whole loop" in w for w in loop.warnings)


def test_explicit_local_does_not_fall_back(out_dir, monkeypatch):
    monkeypatch.setenv("STABILITY_API_KEY", "test")
    spec = spec_from_params(call_params(2))
    with pytest.raises(RuntimeError):
        generate_loop(spec, "local", choose=lambda pref, w: FakeBackend(fail_on="solo"),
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


def solos(fake):
    return [c for c in fake.calls if c[0] == "text_to_audio"][1:]  # after the backing


def test_off_key_calls_come_from_a_new_solo_take(out_dir):
    spec = spec_from_params(call_params(2))
    fake = FakeBackend(off_key_takes=1)  # the first solo take is off key everywhere
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    takes = solos(fake)
    assert len(takes) == 2 and takes[0][2] != takes[1][2]  # a second take, with a new seed
    assert loop.check.call_attempts == 2 and loop.check.calls_in_key is True
    assert all(f >= checks.MIN_KEY_FIT for f in loop.check.call_key_fits)
    assert not any("off key" in w for w in loop.warnings)


def test_only_the_calls_that_failed_are_taken_from_the_new_take(out_dir):
    class OneBadCall(FakeBackend):
        """The first solo take is in key except its second call, which is off key."""

        def text_to_audio(self, prompt, seconds, seed, cfg=1.0):
            audio = super().text_to_audio(prompt, seconds, seed, cfg)
            if prompt.startswith("TrackType: Instrument") and len(solos(self)) == 1:
                a, b = round(9.6 * SR), round(14.4 * SR)  # bars 5-6 at 100 BPM
                audio[:, a:b] = off_key(self._key(prompt), (b - a) / SR) * 3
            return audio

    spec = spec_from_params(call_params(2))
    fake = OneBadCall()
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    assert len(solos(fake)) == 2 and loop.check.call_attempts == 2 and loop.check.calls_in_key is True
    first, second = (sf.read(loop.call_path, always_2d=True)[0][round(r.start * SR) + 400:round(r.end * SR) - 400]
                     for r in loop.calls)
    assert np.abs(first).max() > 0.1 and np.abs(second).max() > 0.1  # both calls are there


def test_call_still_off_key_after_retries_warns(out_dir):
    spec = spec_from_params(call_params(2))
    fake = FakeBackend(off_key_takes=100)
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    assert len(solos(fake)) == generate.CALL_ATTEMPTS
    assert loop.check.calls_in_key is False
    assert any("still off key" in w for w in loop.warnings)


def test_drums_are_not_checked_for_key(out_dir):
    spec = spec_from_params(call_params(2, instrument="drums"))
    fake = FakeBackend(off_key_takes=100)  # pitched content that is off key: irrelevant for drums
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    assert len(solos(fake)) == 1 and loop.check.calls_in_key is None and loop.check.calls_clean is True
    assert "TrackType: Instrument" in loop.prompts["call"] and "rhythmic fills" in loop.prompts["call"]


@pytest.mark.parametrize("instrument", list(generate.INSTRUMENTS))
def test_every_instrument_gets_calls(out_dir, instrument):
    loop = generate_loop(spec_from_params(call_params(2, instrument=instrument)), choose=lambda pref, w: FakeBackend())
    assert len(loop.calls) == 2 and loop.check.calls_clean is True
    assert generate.INSTRUMENTS[instrument][0] in loop.prompts["call"]


def test_call_waits_for_the_next_note_when_the_bar_line_is_inside_one(out_dir):
    spec = spec_from_params(call_params(2))
    fake = FakeBackend(note_offset=0.25)  # notes start 0.25 s after each beat: the bar lines fall inside a note
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    call, _ = sf.read(loop.call_path, always_2d=True)
    second = loop.calls[1]  # the call at bar 5 (the first one starts at 0, the track's own first note)
    first_sound = np.argmax(np.abs(call[round(second.start * SR):]).max(axis=1) > 0.01) / SR
    assert 0.1 < first_sound < 0.6  # it came in on the next note (0.25 s after the bar line), not on the ringing one
    assert loop.check.calls_clean is True


def test_off_key_backing_is_regenerated(out_dir):
    spec = spec_from_params({**BASE, "mode": "play", "seed": 3})
    fake = FakeBackend(off_key_backings=1)
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    seeds = [c[2] for c in fake.calls if c[0] == "text_to_audio"]
    assert len(seeds) == 2 and seeds[0] != seeds[1]
    assert loop.check.key_ok is True and loop.check.backing_attempts == 2


def test_api_off_key_calls_are_regenerated(out_dir):
    spec = spec_from_params(call_params(2))
    api = FakeBackend(name="api", max_regions=1, off_key_takes=1)
    loop = generate_loop(spec, choose=lambda pref, w: api)
    assert len(solos(api)) == 2  # the off-key solo take, then a new one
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


# ---------- Tempo ----------

def test_backing_off_tempo_is_regenerated(out_dir):
    spec = spec_from_params({**BASE, "mode": "play", "seed": 3})
    fake = FakeBackend(off_tempo_backings=1)  # the first backing plays 7% too fast
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    assert len([c for c in fake.calls if c[0] == "text_to_audio"]) == 2
    assert loop.check.backing_attempts == 2 and loop.check.bpm_ok is True
    assert not any("Tempo check" in w for w in loop.warnings)


def test_backing_still_off_tempo_after_retries_warns(out_dir):
    spec = spec_from_params({**BASE, "mode": "play", "seed": 3})
    fake = FakeBackend(off_tempo_backings=100)
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    assert loop.check.backing_attempts == generate.BACKING_ATTEMPTS and loop.check.bpm_ok is False
    assert any("Tempo check" in w and f"after {generate.BACKING_ATTEMPTS} tries" in w for w in loop.warnings)


def test_solo_take_off_tempo_is_made_again(out_dir):
    spec = spec_from_params(call_params(2))
    fake = FakeBackend(off_tempo_takes=1)  # the first solo take plays 7% too fast, so it would drift against the backing
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    assert len(solos(fake)) == 2 and loop.check.call_attempts == 2 and loop.check.calls_on_tempo is True
    assert not any("not on" in w for w in loop.warnings)


def test_solo_takes_that_stay_off_tempo_warn(out_dir):
    spec = spec_from_params(call_params(2))
    fake = FakeBackend(off_tempo_takes=100)
    loop = generate_loop(spec, choose=lambda pref, w: fake)
    assert len(solos(fake)) == generate.CALL_ATTEMPTS and loop.check.calls_on_tempo is False
    assert loop.calls and any("not on 100 BPM" in w for w in loop.warnings)


def test_no_beat_means_no_tempo():
    assert checks.detect_bpm(np.zeros(SR * 5, dtype=np.float32), SR, 100) is None
    assert checks.detect_bpm(in_key(Key.parse("E major"), 6.0).mean(0), SR, 100) is None  # a steady tone


def test_call_mode_prompts_ask_for_tempo_and_room_play_mode_does_not():
    call = spec_from_params(call_params(2)).style.prompt
    play = spec_from_params({**BASE, "mode": "play"}).style.prompt
    assert "exactly 100 BPM, 4/4, metronome-steady tempo" in call and call.endswith("E major")
    assert "leaves space for a lead electric guitar" in call and "keeping the mid and upper range free" in call
    assert not any(w in play for w in ("metronome", "leaves space")) and "100 BPM" in play
    assert "chord progression" not in call
    start_page = "TrackType: Music, Genre: Pop, folk, moving through distinct sections, changing every 16 bars, 100 BPM, C major"
    text = spec_from_params(call_params(2, prompt=start_page, key="C major")).style.prompt
    assert text.endswith("exactly 100 BPM, 4/4, metronome-steady tempo") and "one steady groove throughout" in text
    assert "leaves space for a lead" in text and "chord progression" not in text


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
    assert f", 100 BPM, {spec.grid.key}" in spec.style.prompt  # call mode then asks for room and a firm tempo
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
