"""Step 2 (preferred): the take -> the lead instrument's notes, with MuScriptor (muscriptor-small).

MuScriptor transcribes every instrument it hears and labels each note with one of its instrument groups, so the
backing that leaks into the mic comes out as other instruments and can be dropped: the analysis then measures the
lead part alone (its notes, and its note starts as the onsets) rather than the raw audio.

The weights are gated (CC BY-NC 4.0) and loaded from the Hugging Face cache only; the app never downloads them
(bash scripts/download_muscriptor_model.sh, once). Without the package or the weights, lead_notes() raises
LeadUnavailable and the analysis proceeds without transcribed notes.
"""

from __future__ import annotations

import logging
from collections import Counter
from functools import lru_cache

from services.stable_audio import local_lock

from .notes import Note

REPO = "MuScriptor/muscriptor-small"
MODEL_NAME = "muscriptor-small"

# Start-page instrument ids -> MuScriptor's instrument groups (MT3_FULL_PLUS) that count as that instrument
GROUPS = {
    "guitar": ["acoustic_guitar", "clean_electric_guitar", "distorted_electric_guitar"],
    "piano": ["acoustic_piano", "electric_piano"],
    "keys": ["acoustic_piano", "electric_piano", "organ", "synth_lead"],
    "bass": ["acoustic_bass", "electric_bass", "contrabass"],
    "drums": ["drums"],
    "sax": ["soprano_and_alto_sax", "tenor_sax", "baritone_sax"],
    "trumpet": ["trumpet"],
    "voice": ["voice"],
    "violin": ["violin"],
    "flute": ["flutes"],
}
# Instrument conditioning: MuScriptor is told which groups can be in the audio (anything else is masked out while it
# decodes, which also keeps its labels coherent from one 5-s chunk to the next). A separated stem holds only the
# player's instrument; a take as recorded also holds the backing that leaks in, mostly drums and bass, which must keep
# their own groups or they would be heard as the player.
BLEED = ["drums", "acoustic_bass", "electric_bass"]
MIN_NOTES = 4  # fewer lead-labelled notes than this: the lead was probably labelled as another instrument


class LeadUnavailable(RuntimeError):
    """MuScriptor isn't installed or its weights aren't cached."""


@lru_cache
def _model():
    """muscriptor-small, loaded once from the Hugging Face cache (never downloaded here)."""
    try:
        import torch
        from huggingface_hub import hf_hub_download
        from muscriptor import TranscriptionModel
    except ImportError as e:
        raise LeadUnavailable("muscriptor is not installed (python -m pip install -r requirements.txt)") from e
    try:
        weights = hf_hub_download(REPO, "model.safetensors", local_files_only=True)
    except Exception as e:  # not in the cache
        raise LeadUnavailable(f"{REPO} is not downloaded; run bash scripts/download_muscriptor_model.sh") from e
    # Metal can abort the Flask process during concurrent playback analysis.
    device = "cpu" if torch.backends.mps.is_available() else None
    with local_lock:
        return TranscriptionModel.load_model(weights, device=device)  # config.json sits next to the weights


@lru_cache(maxsize=1)
def downloaded() -> bool:
    """The weights are in the Hugging Face cache (a file check: nothing is loaded)."""
    try:
        from huggingface_hub import hf_hub_download

        hf_hub_download(REPO, "model.safetensors", local_files_only=True)
        return True
    except Exception:
        return False


def available() -> bool:
    try:
        _model()
        return True
    except LeadUnavailable:
        return False


def conditioning(instrument: str | None, separated: bool) -> list[str] | None:
    """The instrument groups MuScriptor may use: the player's, plus BLEED unless the take is a separated stem. None
    (no conditioning) when the instrument isn't known."""
    groups = GROUPS.get((instrument or "").strip().lower())
    if groups is None:
        return None
    return list(groups) if separated else list(dict.fromkeys(groups + BLEED))


def transcribe_all(audio_path: str, instruments: list[str] | None = None) -> list[tuple[str, Note]]:
    """Every note MuScriptor hears, as (instrument group, note), sorted by start time. instruments: the only groups
    it may use (conditioning), or None for any."""
    from muscriptor.events import NoteEndEvent

    out = []
    with local_lock:
        model = _model()
        for e in model.transcribe(audio_path, instruments=instruments):
            if isinstance(e, NoteEndEvent):
                s = e.start_event
                # MuScriptor doesn't estimate loudness: every note gets the same velocity
                out.append((s.instrument, Note(float(s.start_time), float(e.end_time), int(s.pitch), 1.0)))
    return sorted(out, key=lambda p: p[1].start)


def pick_lead(heard: list[tuple[str, Note]], instrument: str | None) -> tuple[list[Note], list[str], list[str]]:
    """The lead's notes from everything heard: (notes, the groups kept, notes about the choice).

    With a known instrument, its groups. If those hold too few notes (the lead heard as another instrument), the
    pitched group with the most notes. With no instrument, every pitched note.
    """
    pitched = Counter(g for g, _ in heard if g != "drums")
    groups = GROUPS.get((instrument or "").strip().lower())
    said: list[str] = []
    if groups is None:
        groups = list(pitched)
    elif sum(1 for g, _ in heard if g in groups) < MIN_NOTES and pitched:
        best = pitched.most_common(1)[0][0]
        said.append(f"few notes heard as {instrument}; analysed the {best.replace('_', ' ')} part instead")
        groups = [best]
    notes = [n for g, n in heard if g in groups]
    return notes, [g for g in groups if any(h == g for h, _ in heard)], said


def lead_notes(audio_path: str, instrument: str | None, separated: bool = False,
               heard: list[tuple[str, Note]] | None = None) -> tuple[list[Note], dict, list[str]]:
    """The lead instrument's notes in the take, a summary of what was heard, and notes about it. separated: the
    audio is the player's stem alone (stems.py), so MuScriptor is told to expect only their instrument. heard: what
    MuScriptor heard, if it already ran (live_take.py, with the same conditioning).

    Raises LeadUnavailable when MuScriptor can't run.
    """
    groups = conditioning(instrument, separated)
    if heard is None:
        heard = transcribe_all(audio_path, groups)
    notes, kept, said = pick_lead(heard, instrument)
    counts = Counter(g for g, _ in heard)
    logging.getLogger(__name__).info("MuScriptor heard %s; lead: %s", dict(counts), kept)
    summary = {"model": MODEL_NAME, "conditioned_on": groups, "lead": kept, "lead_notes": len(notes),
               "other_notes": {g: c for g, c in counts.most_common() if g not in kept}}
    return notes, summary, said
