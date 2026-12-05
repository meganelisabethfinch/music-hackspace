"""Where the audio comes from: the local stable-audio-3 model, or the Stability AI API.

Every backend returns float32 numpy audio shaped [channels, samples] at `sample_rate`.
`max_regions` is how many inpaint regions one request can take (None = any number).
"""
import io
import os
import time
from typing import List, Optional, Protocol, Sequence, Tuple

import numpy as np
import requests

from services import stable_audio

Span = Tuple[float, float]


class Backend(Protocol):
    name: str
    sample_rate: int
    max_regions: Optional[int]

    def text_to_audio(self, prompt: str, seconds: float, seed: int, cfg: float = 1.0) -> np.ndarray: ...

    def inpaint(self, audio: np.ndarray, regions: Sequence[Span], prompt: str, seed: int,
                cfg: float = 3.0) -> np.ndarray: ...


class LocalBackend:
    """stable-audio-3 on this machine (small-music runs on a laptop CPU). Loads the model on first use."""
    name = "local"
    max_regions = None

    def __init__(self, steps: int = 8):
        self.model = stable_audio.local_model()
        self.sample_rate = int(self.model.model.sample_rate)
        self.steps = steps

    def _run(self, prompt: str, seconds: float, seed: int, cfg: float, **kw) -> np.ndarray:
        with stable_audio.local_lock:  # one generation at a time
            out = self.model.generate(prompt=prompt, duration=float(seconds), steps=self.steps, cfg_scale=cfg,
                                      seed=seed, batch_size=1, sample_size=self.model.model_config["sample_size"], **kw)
        return _fit(out[0].float().cpu().numpy(), round(seconds * self.sample_rate))

    def text_to_audio(self, prompt, seconds, seed, cfg=1.0):
        return self._run(prompt, seconds, seed, cfg)

    def inpaint(self, audio, regions, prompt, seed, cfg=3.0):
        import torch

        return self._run(prompt, audio.shape[1] / self.sample_rate, seed, cfg,
                         inpaint_audio=(self.sample_rate, torch.from_numpy(np.ascontiguousarray(audio))),
                         inpaint_mask_start_seconds=[float(s) for s, _ in regions],
                         inpaint_mask_end_seconds=[float(e) for _, e in regions])


class ApiBackend:
    """Stability AI hosted Stable Audio 3 (async: submit, then poll for the result). Needs STABILITY_API_KEY.
    Inpaint takes one region per request, so callers place several phrases themselves."""
    name = "api"
    max_regions = 1
    sample_rate = 44100
    URL = "https://api.stability.ai/v2beta/audio"

    def __init__(self, model: str = "stable-audio-3", steps: int = 8, poll_seconds: float = 2.0, timeout: float = 300):
        self.key = os.getenv("STABILITY_API_KEY")
        if not self.key:
            raise stable_audio.StableAudioError("STABILITY_API_KEY is not set")
        self.model, self.steps, self.poll_seconds, self.timeout = model, steps, poll_seconds, timeout

    def _post(self, endpoint: str, form: dict, files: Optional[dict] = None) -> np.ndarray:
        headers = {"Authorization": f"Bearer {self.key}", "Accept": "audio/*"}
        form = {"model": self.model, "steps": self.steps, "output_format": "wav", **form}
        r = requests.post(f"{self.URL}/stable-audio/{endpoint}", headers=headers, data=form,
                          files=files or {"none": ("", "")}, timeout=self.timeout)
        if r.status_code == 202:  # accepted: poll for the result
            result_url, deadline = f"{self.URL}/results/{r.json()['id']}", time.time() + self.timeout
            while r.status_code == 202 and time.time() < deadline:
                time.sleep(self.poll_seconds)
                r = requests.get(result_url, headers=headers, timeout=self.timeout)
        if r.status_code != 200:
            raise stable_audio.StableAudioError(f"Stability API {endpoint} error {r.status_code}: {r.text[:300]}")
        return self._decode(r.content)

    def _decode(self, wav: bytes) -> np.ndarray:
        import soundfile as sf

        audio, sr = sf.read(io.BytesIO(wav), dtype="float32", always_2d=True)
        audio = audio.T
        if sr != self.sample_rate:  # not expected; linear resample keeps the grid right
            n = round(audio.shape[1] * self.sample_rate / sr)
            x = np.linspace(0, audio.shape[1] - 1, n)
            audio = np.stack([np.interp(x, np.arange(audio.shape[1]), c) for c in audio]).astype(np.float32)
        return audio

    def text_to_audio(self, prompt, seconds, seed, cfg=1.0):
        out = self._post("text-to-audio", {"prompt": prompt, "duration": round(seconds, 3), "seed": seed,
                                           "cfg_scale": max(1.0, cfg)})
        return _fit(out, round(seconds * self.sample_rate))

    def inpaint(self, audio, regions, prompt, seed, cfg=3.0):
        if len(regions) != 1:
            raise ValueError("the API inpaints one region per request")
        (start, end), = regions
        seconds = audio.shape[1] / self.sample_rate
        out = self._post("inpaint", {"prompt": prompt, "duration": round(seconds, 3), "seed": seed, "cfg_scale": cfg,
                                     "mask_start": round(start, 3), "mask_end": round(end, 3)},
                         {"audio": ("source.wav", to_wav_bytes(audio, self.sample_rate), "audio/wav")})
        return _fit(out, audio.shape[1])


def choose_backend(preference: Optional[str] = None, warnings: Optional[List[str]] = None) -> Backend:
    """STABLE_AUDIO_BACKEND=local|api|auto (default auto). auto = the local model if it loads, else the API.
    The choice is made once per loop, so the backing and its call layer always come from the same model."""
    pref = (preference or os.getenv("STABLE_AUDIO_BACKEND") or "auto").lower()
    if pref == "api":
        return ApiBackend()
    try:
        return LocalBackend()
    except Exception as e:  # not installed, no weights, out of memory...
        if pref == "local" or not os.getenv("STABILITY_API_KEY"):
            raise stable_audio.StableAudioError(f"local model unavailable: {e}") from e
        if warnings is not None:
            warnings.append(f"Local model unavailable ({e}); using the Stability API.")
        return ApiBackend()


def to_wav_bytes(audio: np.ndarray, sample_rate: int) -> bytes:
    import soundfile as sf

    buf = io.BytesIO()
    sf.write(buf, audio.T, sample_rate, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def _fit(audio: np.ndarray, n: int) -> np.ndarray:
    """Exactly n samples: trim or pad with silence."""
    return audio[:, :n] if audio.shape[1] >= n else np.pad(audio, ((0, 0), (0, n - audio.shape[1])))
