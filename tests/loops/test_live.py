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


def test_live_transition_joins_like_sections(client, out_dir):
    first = client.post("/api/loops", json=BASE).get_json()
    client.fake.calls.clear()
    r = client.post("/api/transitions", json={"from": first["id"], "artists": "Oasis", "genres": "Rock"})
    assert r.status_code == 200, r.get_json()
    t, loop = r.get_json()["transition"], r.get_json()["loop"]

    # The new loop on its own, then one inpaint: the old track's last 2 bars, with 4 bars of context either side.
    kinds = [c[0] for c in client.fake.calls]
    assert kinds[0] == "text_to_audio" and kinds[-1] == "inpaint"
    assert client.fake.calls[-1][1] == [pytest.approx((4 * 2.4, 6 * 2.4))]
    assert t["bridge"] == {"start": pytest.approx(14.4), "end": pytest.approx(19.2), "bars": [7, 8]}
    assert t["from"] == first["id"] and t["id"] == loop["id"] and t["switch_at"] == pytest.approx(19.2)
    assert loop["artists"] == ["Oasis"] and loop["genres"] == ["Rock"]

    old, _ = sf.read(out_dir / "loops" / first["id"] / "mix.wav", always_2d=True)
    new, _ = sf.read(out_dir / "loops" / loop["id"] / "mix.wav", always_2d=True)
    clip, _ = sf.read(out_dir / "loops" / loop["id"] / "transition.wav", always_2d=True)
    a = round(14.4 * SR)
    assert np.allclose(clip[:a], old[:a], atol=1e-4) and np.allclose(clip[len(old):], new, atol=1e-4)

    # and it chains
    again = client.post("/api/transitions", json={"from": loop["id"], "artists": "Frank Sinatra"})
    assert again.status_code == 200


@pytest.mark.parametrize("body,code", [({"from": "0123456789ab"}, 404), ({"from": "../x"}, 400), ({}, 400)])
def test_live_transition_errors(client, body, code):
    assert client.post("/api/transitions", json=body).status_code == code
