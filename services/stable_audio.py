"""Stable Audio generation, via either the Stability AI API or a local stable-audio-3 install.

Choose the backend with STABLE_AUDIO_BACKEND=api|local (or per call).

- api:   Stability AI hosted API. Needs STABILITY_API_KEY.
         Docs: https://platform.stability.ai/docs/api-reference
- local: A local checkout of https://github.com/Stability-AI/stable-audio-3, found via
         STABLE_AUDIO_PATH and installed by requirements.txt. The model is loaded on the
         first request and kept in memory. Pick it with STABLE_AUDIO_LOCAL_MODEL.
"""
import hashlib
import logging
import os
import re
import sys
import threading
from pathlib import Path
from typing import Optional

import requests

from services.accelerator import AcceleratorLock

API_URL = "https://api.stability.ai/v2beta/audio/stable-audio-2/text-to-audio"
# Same folder the /session page plays from (served by the /media route, git-ignored).
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "audio"
BACKENDS = ("api", "local")
# Longest track each backend/model can make, in seconds. Longer requests are shortened to this.
MAX_SECONDS = {"api": 190, "small-music": 120, "small-sfx": 120, "medium": 380}


class StableAudioError(Exception):
    pass


def resolve_backend(backend: Optional[str] = None) -> str:
    backend = (backend or os.getenv("STABLE_AUDIO_BACKEND", "api")).lower()
    if backend == "auto":  # STABLE_AUDIO_BACKEND=auto is for /api/loops; plain generation uses the local model
        backend = "local"
    if backend not in BACKENDS:
        raise StableAudioError(f"Unknown backend {backend!r}; expected one of {BACKENDS}")
    return backend


def max_duration(backend: Optional[str] = None) -> float:
    """Longest track the chosen backend (and, for local, model) can generate."""
    backend = resolve_backend(backend)
    key = "api" if backend == "api" else os.getenv("STABLE_AUDIO_LOCAL_MODEL", "small-music")
    return MAX_SECONDS.get(key, 120)


_inflight_guard = threading.Lock()
_inflight = {}  # filename -> lock held while that file is being generated


def generate(prompt: str, duration: float = 10, backend: Optional[str] = None, take: str = "") -> str:
    """Generate audio for `prompt`, save it under audio/, and return the filename.

    The filename is derived from the request, including `take` (an id for one press of START). Asking again
    with the same take (e.g. reloading /session) reuses the saved file, or waits for it if it is still being
    generated, instead of generating, and paying, again. A new take generates a new track.
    """
    backend = resolve_backend(backend)
    duration = min(float(duration), max_duration(backend))
    model = "api" if backend == "api" else os.getenv("STABLE_AUDIO_LOCAL_MODEL", "small-music")
    take = re.sub(r"[^A-Za-z0-9_-]", "", take)[:64]
    key = hashlib.sha1(f"{model}|{duration:g}|{prompt}|{take}".encode()).hexdigest()[:16]
    filename = f"gen-{key}.wav"  # wav from both backends: the session page reads it with soundfile

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with _inflight_guard:
        lock = _inflight.setdefault(filename, threading.Lock())
    with lock:
        if not (OUTPUT_DIR / filename).is_file():
            partial = f"{filename[:-4]}.part.wav"  # renamed once complete, so a half-written file is never served
            if backend == "api":
                _generate_api(prompt, duration, partial)
            else:
                _generate_local(prompt, duration, partial)
            os.replace(OUTPUT_DIR / partial, OUTPUT_DIR / filename)
    with _inflight_guard:
        _inflight.pop(filename, None)
    return filename


def _generate_api(prompt: str, duration: float, filename: str) -> None:
    api_key = os.getenv("STABILITY_API_KEY")
    if not api_key:
        raise StableAudioError("STABILITY_API_KEY is not set")

    resp = requests.post(
        API_URL,
        headers={"Authorization": f"Bearer {api_key}", "Accept": "audio/*"},
        files={"none": ""},  # forces multipart/form-data
        data={"prompt": prompt, "duration": duration, "output_format": "wav"},
        timeout=120,
    )
    if resp.status_code != 200:
        raise StableAudioError(f"Stable Audio API error {resp.status_code}: {resp.text[:300]}")

    (OUTPUT_DIR / filename).write_bytes(resp.content)


_local_model = None
# MuScriptor also takes this lock because its timing hooks synchronize the
# process-wide accelerator even when its own weights are on CPU.
_local_lock = AcceleratorLock()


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
                "`python -m pip install -r requirements.txt` (see README)"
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


_preloading = False


def local_model_installed() -> bool:
    """Whether stable-audio-3 is here to load: STABLE_AUDIO_PATH names a checkout, or the package is installed.
    Checked without importing it."""
    import importlib.util

    repo = os.getenv("STABLE_AUDIO_PATH")
    if repo and Path(repo).expanduser().joinpath("stable_audio_3").is_dir():
        return True
    try:
        return importlib.util.find_spec("stable_audio_3") is not None
    except (ImportError, ValueError):
        return False


def uses_local_model() -> bool:
    """Whether generation will use the local model: STABLE_AUDIO_BACKEND=local, or auto (the default for loops) with
    the local model installed. With api, or auto without it, generation uses the Stability API."""
    backend = os.getenv("STABLE_AUDIO_BACKEND", "auto").lower()
    return backend == "local" or (backend == "auto" and local_model_installed())


def preload_local_model() -> None:
    """Start loading the local model in the background, once: the start page calls this, so the model is loaded (or
    on its way) by the time the session asks for a loop. Nothing when the API is used (uses_local_model). A failure
    is logged and left for the generation to report (the next visit to the start page tries again)."""
    global _preloading
    if _preloading or _local_model is not None or not uses_local_model():
        return
    _preloading = True

    def load():
        global _preloading
        try:
            local_model()
        except Exception:
            logging.getLogger(__name__).exception("preloading the local Stable Audio model failed")
            _preloading = False

    threading.Thread(target=load, name="preload-stable-audio", daemon=True).start()


local_lock = _local_lock


def _generate_local(prompt: str, duration: float, filename: str) -> None:
    import torchaudio

    with _local_lock:  # one generation at a time; the model isn't shared safely across threads
        model = _get_local_model()
        audio = model.generate(prompt=prompt, duration=float(duration))
        torchaudio.save(str(OUTPUT_DIR / filename), audio[0].cpu(), model.model.sample_rate)
