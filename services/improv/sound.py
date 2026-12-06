"""Step 4: timbre / mood / genre tags from the sound itself, with CLAP (zero-shot audio-text matching).

Uses laion/clap-htsat-unfused (general audio). Note: laion/larger_clap_music returns identical text
embeddings for every label with transformers 4.46, so it is not used.
"""

from __future__ import annotations

import os

import numpy as np

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

MODEL = "laion/clap-htsat-unfused"

# Terms that exist in the wsim-tools vocabulary (as tag:<term>), grouped by facet.
LABELS = {
    "instrument": ["guitar", "acoustic guitar", "electric guitar", "piano", "saxophone", "trumpet",
                   "bass", "organ", "synth", "violin", "female vocalists", "male vocalists"],
    "mood": ["mellow", "energetic", "aggressive", "soulful", "melancholic", "happy", "dark",
             "dreamy", "relaxing", "intense", "laid back", "chill"],
    "genre": ["jazz", "blues", "rock", "heavy metal", "funk", "soul", "folk", "country", "classical",
              "electronic", "ambient", "pop", "hip-hop", "reggae", "latin", "punk"],
}

_model = _proc = _text = None


def _audio_kwarg() -> str:
    """The processor's audio argument: "audios" in transformers 4, "audio" in 5."""
    import transformers

    return "audio" if int(transformers.__version__.split(".")[0]) >= 5 else "audios"


def _features(out):
    """transformers 4 returns the embeddings; 5 returns an output object with them in pooler_output."""
    return out if hasattr(out, "norm") else out.pooler_output


def _load():
    global _model, _proc, _text
    if _model is None:
        import torch
        from transformers import ClapModel, ClapProcessor

        # From the cache only: the app never downloads it (bash scripts/download_clap_model.sh, beforehand).
        try:
            _model = ClapModel.from_pretrained(MODEL, local_files_only=True).eval()
            _proc = ClapProcessor.from_pretrained(MODEL, local_files_only=True)
        except OSError as e:
            from .matching import DataMissing  # /api/analyse answers 503 with this message

            raise DataMissing(f"the CLAP model {MODEL} isn't cached: run bash scripts/download_clap_model.sh "
                              "before starting the app") from e
        labels = [l for v in LABELS.values() for l in v]
        with torch.no_grad():
            t = _features(_model.get_text_features(**_proc(text=[f"{l} music" for l in labels], return_tensors="pt",
                                                           padding=True)))
        _text = (labels, (t / t.norm(dim=-1, keepdim=True)).numpy())
    return _model, _proc, _text


WINDOW = 10 * 48000  # CLAP hears 10 s at a time


def scores(audio_path: str) -> dict[str, float]:
    """Cosine similarity of the clip to every label. A take longer than 10 s is heard as evenly spaced 10 s
    windows that cover all of it, averaged: the processor's default would pick one window at random."""
    import librosa
    import torch

    model, proc, (labels, T) = _load()
    y, _ = librosa.load(audio_path, sr=48000)
    starts = np.linspace(0, max(len(y) - WINDOW, 0), max(1, int(np.ceil(len(y) / WINDOW)))).astype(int)
    with torch.no_grad():
        windows = {_audio_kwarg(): [y[s : s + WINDOW] for s in starts]}
        a = _features(model.get_audio_features(**proc(**windows, sampling_rate=48000, return_tensors="pt")))
    a = (a / a.norm(dim=-1, keepdim=True)).mean(0).numpy()
    a /= np.linalg.norm(a)
    return dict(zip(labels, (T @ a).tolist()))


def to_tags(sc: dict[str, float], per_facet: int = 2, weight: float = 0.4) -> dict[str, float]:
    """Top labels per facet, at a lower weight than note-based tags (CLAP is trained on full mixes)."""
    out = {}
    for facet, labels in LABELS.items():
        vals = np.array([sc[l] for l in labels])
        z = (vals - vals.mean()) / (vals.std() + 1e-9)
        for i in np.argsort(-z)[:per_facet]:
            if z[i] > 0.8:
                out[labels[i]] = round(weight * min(1.0, z[i] / 2.5), 2)
    return out
