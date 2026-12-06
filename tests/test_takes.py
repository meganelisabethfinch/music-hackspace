"""POST /api/takes: the session saves the player's recording, and /complete analyses it from the returned URL."""

import io
import sys
import wave
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app as app_module  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "AUDIO_DIR", tmp_path)
    monkeypatch.setattr(app_module, "TAKES_DIR", tmp_path / "takes")
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def wav_bytes(seconds=0.1, rate=8000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(seconds * rate))
    return buf.getvalue()


def post(client, data: bytes, name="take.wav"):
    return client.post("/api/takes", data={"audio": (io.BytesIO(data), name)}, content_type="multipart/form-data")


def test_saves_a_wav_and_serves_it_back(client, tmp_path):
    data = wav_bytes()
    r = post(client, data)
    assert r.status_code == 201
    url = r.get_json()["url"]
    assert url.startswith("/media/takes/") and url.endswith(".wav")
    assert (tmp_path / "takes" / url.rsplit("/", 1)[1]).read_bytes() == data
    assert client.get(url).data == data


def test_each_take_gets_its_own_file(client):
    assert post(client, wav_bytes()).get_json()["url"] != post(client, wav_bytes()).get_json()["url"]


def test_requires_audio(client):
    r = client.post("/api/takes", data={}, content_type="multipart/form-data")
    assert r.status_code == 400


def test_rejects_anything_but_wav(client, tmp_path):
    r = post(client, b"\x1aE\xdf\xa3 not a wav", name="take.webm")
    assert r.status_code == 415
    assert not (tmp_path / "takes").exists() or not any((tmp_path / "takes").iterdir())
