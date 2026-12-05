"""Saved sessions (/my-sessions): a backing track kept for later, with its analysis.

Each is a folder `audio/saved/<id>/` holding a copy of the track's audio (so it outlives the generated files) and a
`session.json`: title, when it was saved, the START settings, the track's structure (sections, transitions, call and
"you" regions, whether it loops) and its analysis (key, per-section keys, chords, beats). Nothing from the
microphone: the session page never records it.
"""
import json
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

REGION_KEYS = ("section_regions", "transition_regions", "call_regions", "gap_regions")
_ID = re.compile(r"^[0-9a-f]{12}$")


def _folder(saved_dir: Path, session_id: str) -> Optional[Path]:
    return saved_dir / session_id if _ID.match(session_id or "") else None


def title_for(settings: dict) -> str:
    """'Funk · E minor · 120 BPM' from the START settings (genres, else artists), or a plain fallback."""
    style = settings.get("genres") or settings.get("artists") or ""
    parts = [", ".join(s.strip() for s in style.split(",") if s.strip())[:60],
             settings.get("key", ""), f"{settings['tempo']} BPM" if settings.get("tempo") else ""]
    if settings.get("mode") == "call":
        parts.append("call and response")
    return " · ".join(p for p in parts if p) or "Backing track"


def save(saved_dir: Path, audio: Path, analysis_audio: Path, track: dict, settings: dict, analysis: dict) -> dict:
    """Copy the audio in and write session.json. `audio` is what plays; `analysis_audio` what was analysed (a loop's
    backing stem, or the same file)."""
    session_id = uuid.uuid4().hex[:12]
    folder = saved_dir / session_id
    folder.mkdir(parents=True)
    audio_name = "audio" + audio.suffix
    shutil.copy2(audio, folder / audio_name)
    analysis_name = audio_name
    if analysis_audio.resolve() != audio.resolve():
        analysis_name = "analysis" + analysis_audio.suffix
        shutil.copy2(analysis_audio, folder / analysis_name)
    session = {
        "id": session_id,
        "title": title_for(settings),
        "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "settings": settings,
        "loop": bool(track.get("loop") or track.get("mix_url")),
        "seconds": track.get("seconds"),
        "audio": audio_name,
        "analysis_audio": analysis_name,
        "analysis": analysis,
        **{k: track.get(k) or [] for k in REGION_KEYS},
    }
    (folder / "session.json").write_text(json.dumps(session, indent=1))
    return session


def load(saved_dir: Path, session_id: str) -> Optional[dict]:
    folder = _folder(saved_dir, session_id)
    if folder is None or not (folder / "session.json").is_file():
        return None
    return json.loads((folder / "session.json").read_text())


def update_analysis(saved_dir: Path, session_id: str, analysis: dict) -> None:
    """Store analysis found later (e.g. chords that were turned off when it was saved)."""
    session = load(saved_dir, session_id)
    if session is not None:
        session["analysis"] = analysis
        (saved_dir / session_id / "session.json").write_text(json.dumps(session, indent=1))


def list_all(saved_dir: Path) -> List[dict]:
    """Newest first; folders without a readable session.json are skipped."""
    sessions = []
    for path in saved_dir.glob("*/session.json") if saved_dir.is_dir() else []:
        try:
            sessions.append(json.loads(path.read_text()))
        except (OSError, ValueError):
            continue
    return sorted(sessions, key=lambda s: s.get("saved_at", ""), reverse=True)


def delete(saved_dir: Path, session_id: str) -> bool:
    folder = _folder(saved_dir, session_id)
    if folder is None or not folder.is_dir():
        return False
    shutil.rmtree(folder)
    return True
