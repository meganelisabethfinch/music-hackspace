"""Stem separation before transcription: the take -> the player's instrument alone, with Demucs (htdemucs_6s).

The mic also picks up the backing track (and in call and response, the machine's calls). Demucs splits the take into
six stems (drums, bass, other, vocals, guitar, piano); the one for the player's instrument goes on to MuScriptor.
Wind and strings have no stem of their own and get "other", which removes the drums and bass but not the keys or
guitar of the backing.

Turned on and off in the site menu ("Stem separation", ANALYSIS_OPTIONS in app.py). The model is loaded from the
Hugging Face cache only (adefossez/HTDemucs-6s, ~105 MB; bash scripts/download_demucs_model.sh); without it or the
package, separate() raises StemsUnavailable and the take is transcribed as recorded.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

MODEL = "htdemucs_6s"
REPO = "adefossez/HTDemucs-6s"

# Start-page instrument ids -> the Demucs stem the player is in
STEM = {"guitar": "guitar", "piano": "piano", "keys": "piano", "bass": "bass", "drums": "drums", "voice": "vocals"}
DEFAULT_STEM = "other"  # sax, trumpet, violin, flute, ...


class StemsUnavailable(RuntimeError):
    """Demucs isn't installed or its model isn't cached."""


@lru_cache
def _model():
    """htdemucs_6s from the Hugging Face cache (never downloaded here), on the GPU when there is one."""
    try:
        import torch
        import yaml
        from demucs.apply import BagOfModels
        from demucs.hf import load_safetensors_model
        from huggingface_hub import hf_hub_download
    except ImportError as e:
        raise StemsUnavailable("demucs is not installed (python -m pip install -r requirements.txt)") from e
    try:
        with open(hf_hub_download(REPO, f"{MODEL}.yaml", local_files_only=True)) as f:
            bag = yaml.safe_load(f)
        models = [load_safetensors_model(hf_hub_download(REPO, f"{sig}.safetensors", local_files_only=True))
                  for sig in bag["models"]]
    except Exception as e:  # not in the cache
        raise StemsUnavailable(f"{REPO} is not downloaded; run bash scripts/download_demucs_model.sh") from e
    model = BagOfModels(models, bag.get("weights"), bag.get("segment"))
    model.eval()
    device = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
    return model, device


@lru_cache(maxsize=1)
def available() -> bool:
    try:
        _model()
        return True
    except StemsUnavailable:
        return False


def stem_for(instrument: str | None) -> str:
    return STEM.get((instrument or "").strip().lower(), DEFAULT_STEM)


def separate(audio: np.ndarray, sr: int, instrument: str | None) -> tuple[np.ndarray, str]:
    """The player's stem of a mono recording, as mono at the same sample rate, and the stem's name."""
    import librosa
    import torch
    from demucs.apply import apply_model

    from .lead import GPU

    model, device = _model()
    stem = stem_for(instrument)
    x = librosa.resample(audio.astype(np.float32), orig_sr=sr, target_sr=model.samplerate) if sr != model.samplerate else audio
    mix = torch.from_numpy(np.stack([x] * model.audio_channels)).float()
    mean, std = mix.mean(), mix.std() + 1e-8  # as demucs.separate does
    with torch.no_grad(), GPU:
        try:
            out = apply_model(model, ((mix - mean) / std)[None], device=device, progress=False)[0]
        except RuntimeError:  # an op the GPU backend lacks: the CPU always works
            out = apply_model(model, ((mix - mean) / std)[None], device="cpu", progress=False)[0]
    y = (out[model.sources.index(stem)] * std + mean).mean(dim=0).cpu().numpy()
    if sr != model.samplerate:
        y = librosa.resample(y, orig_sr=model.samplerate, target_sr=sr)
    return y[: len(audio)].astype(np.float32), stem
