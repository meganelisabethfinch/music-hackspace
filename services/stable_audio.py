"""Stable Audio generation, via either the Stability AI API or a local stable-audio-3 install.

Choose the backend with STABLE_AUDIO_BACKEND=api|local (or per call).

- api:   Stability AI hosted API. Needs STABILITY_API_KEY.
         Docs: https://platform.stability.ai/docs/api-reference
- local: A local checkout of https://github.com/Stability-AI/stable-audio-3, found via
         STABLE_AUDIO_PATH and installed by requirements.txt. The model is loaded on the
         first request and kept in memory. Pick it with STABLE_AUDIO_LOCAL_MODEL.
"""
import os
import sys
import threading
import uuid
from pathlib import Path
from typing import Optional

import requests

API_URL = "https://api.stability.ai/v2beta/audio/stable-audio-2/text-to-audio"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "static" / "audio"
BACKENDS = ("api", "local")


class StableAudioError(Exception):
    pass


def generate(prompt: str, duration: float = 10, backend: Optional[str] = None) -> str:
    """Generate audio for `prompt`, save it under static/audio/, and return the filename."""
    backend = (backend or os.getenv("STABLE_AUDIO_BACKEND", "api")).lower()
    if backend == "auto":  # STABLE_AUDIO_BACKEND=auto is for /api/loops; plain generation uses the local model
        backend = "local"
    if backend not in BACKENDS:
        raise StableAudioError(f"Unknown backend {backend!r}; expected one of {BACKENDS}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if backend == "api":
        return _generate_api(prompt, duration)
    return _generate_local(prompt, duration)


def _generate_api(prompt: str, duration: float, output_format: str = "mp3") -> str:
    api_key = os.getenv("STABILITY_API_KEY")
    if not api_key:
        raise StableAudioError("STABILITY_API_KEY is not set")

    resp = requests.post(
        API_URL,
        headers={"Authorization": f"Bearer {api_key}", "Accept": "audio/*"},
        files={"none": ""},  # forces multipart/form-data
        data={"prompt": prompt, "duration": duration, "output_format": output_format},
        timeout=120,
    )
    if resp.status_code != 200:
        raise StableAudioError(f"Stable Audio API error {resp.status_code}: {resp.text[:300]}")

    filename = f"{uuid.uuid4().hex}.{output_format}"
    (OUTPUT_DIR / filename).write_bytes(resp.content)
    return filename


_local_model = None
_local_lock = threading.Lock()


def _get_local_model():
    """Load the local model once and reuse it (loading takes a while)."""
    global _local_model
    if _local_model is None:
        repo = os.getenv("STABLE_AUDIO_PATH")
        if repo:
            repo = str(Path(repo).expanduser())
            if not Path(repo, "stable_audio_3").is_dir():
                raise StableAudioError(f"STABLE_AUDIO_PATH={repo} is not a stable-audio-3 checkout")
            if repo not in sys.path:
                sys.path.insert(0, repo)  # use the code from this checkout
        try:
            from stable_audio_3 import StableAudioModel
        except ImportError:
            raise StableAudioError(
                "stable_audio_3 not importable: set STABLE_AUDIO_PATH and "
                "`pip install -r requirements.txt` (see README)"
            )
        _local_model = StableAudioModel.from_pretrained(
            os.getenv("STABLE_AUDIO_LOCAL_MODEL", "small-music"),
            device=os.getenv("STABLE_AUDIO_DEVICE") or None,  # e.g. cpu; default: cuda, then mps, then cpu
        )
    return _local_model


def local_model():
    """The loaded local model (loads on first call). Hold `local_lock` while generating with it."""
    with _local_lock:
        return _get_local_model()


local_lock = _local_lock


def _generate_local(prompt: str, duration: float) -> str:
    import torchaudio

    filename = f"{uuid.uuid4().hex}.wav"
    with _local_lock:  # one generation at a time; the model isn't shared safely across threads
        model = _get_local_model()
        audio = model.generate(prompt=prompt, duration=float(duration))
        torchaudio.save(str(OUTPUT_DIR / filename), audio[0].cpu(), model.model.sample_rate)
    return filename
