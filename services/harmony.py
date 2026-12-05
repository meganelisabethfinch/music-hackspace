"""Key and chord estimation for backing tracks, from audio.

Uses optional packages; whatever is not installed is skipped rather than raising:
- madmom: chords with their boundaries (deep chroma + CRF, Korzeniowski & Widmer 2016) and key (CNN,
  Korzeniowski & Widmer 2018).
- essentia: key (KeyExtractor), used when madmom is not installed.

madmom labels major/minor triads only. Each chord's seventh is added from the segment's deep chroma by
template matching (Fujishima 1999), keeping madmom's root and boundaries.
"""
import logging
import threading

import numpy as np

log = logging.getLogger(__name__)

try:
    from madmom.audio.chroma import DeepChromaProcessor
    from madmom.features.chords import DeepChromaChordRecognitionProcessor
    from madmom.features.key import CNNKeyRecognitionProcessor, key_prediction_to_label
except ImportError:
    DeepChromaProcessor = None

try:
    import essentia.standard as essentia_standard
except ImportError:
    essentia_standard = None

NOTE_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
MADMOM_ROOTS = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7,
                "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11}

# Chord qualities per madmom triad: suffix -> intervals above the root.
QUALITIES = {
    "maj": {"": (0, 4, 7), "maj7": (0, 4, 7, 11), "7": (0, 4, 7, 10)},
    "min": {"m": (0, 3, 7), "m7": (0, 3, 7, 10), "m7b5": (0, 3, 6, 10)},
}

CHROMA_FPS = 10  # frames per second of madmom's DeepChromaProcessor

_lock = threading.Lock()           # loading madmom's models
_analysis_lock = threading.Lock()  # one analysis at a time, so a page request waits for the background one
_results = {}
_processors = {}


def available() -> dict:
    """Which estimates can be made with the installed packages."""
    return {"chords": DeepChromaProcessor is not None,
            "key": DeepChromaProcessor is not None or essentia_standard is not None}


def _processor(name: str):
    """madmom processors load their models once and are shared."""
    with _lock:
        if name not in _processors:
            _processors[name] = {"chroma": DeepChromaProcessor, "chords": DeepChromaChordRecognitionProcessor,
                                 "key": CNNKeyRecognitionProcessor}[name]()
        return _processors[name]


def _quality(chroma: np.ndarray, root: int, triad: str) -> str:
    """The quality whose binary template best matches the mean chroma (cosine similarity)."""
    profile = np.roll(chroma, -root)
    profile = profile / (np.linalg.norm(profile) or 1.0)

    def score(intervals):
        template = np.zeros(12)
        template[list(intervals)] = 1.0
        return profile @ template / np.linalg.norm(template)

    return max(QUALITIES[triad], key=lambda q: score(QUALITIES[triad][q]))


def estimate_chords(path: str) -> list:
    """[{start, end, label}] in seconds; no-chord segments are labelled "N"."""
    chroma = _processor("chroma")(path)
    chords = []
    for start, end, label in _processor("chords")(chroma):
        if label == "N":
            chords.append({"start": float(start), "end": float(end), "label": "N"})
            continue
        root_name, triad = label.split(":")
        root = MADMOM_ROOTS[root_name]
        frames = chroma[int(start * CHROMA_FPS):max(int(start * CHROMA_FPS) + 1, int(end * CHROMA_FPS))]
        quality = _quality(frames.mean(axis=0), root, triad)
        chords.append({"start": float(start), "end": float(end), "label": NOTE_NAMES[root] + quality})
    return chords


def estimate_key(path: str):
    """'G minor'-style label, or None if no key estimator is installed."""
    if DeepChromaProcessor is not None:
        return key_prediction_to_label(_processor("key")(path))
    if essentia_standard is not None:
        audio = essentia_standard.MonoLoader(filename=path)()
        key, scale, _strength = essentia_standard.KeyExtractor()(audio)
        return f"{key} {scale}"
    return None


def analyse(path: str) -> dict:
    """Key and chords of an audio file, each None if its package is missing or the estimate fails. Cached."""
    with _analysis_lock:
        if path not in _results:
            _results[path] = _analyse(path)
        return _results[path]


def _analyse(path: str) -> dict:
    result = {"key": None, "chords": None}
    if available()["chords"]:
        try:
            result["chords"] = estimate_chords(path)
        except Exception:
            log.exception("chord estimation failed for %s", path)
    if available()["key"]:
        try:
            result["key"] = estimate_key(path)
        except Exception:
            log.exception("key estimation failed for %s", path)
    return result


def prepare(path: str) -> None:
    """Start the analysis in the background, so it is cached by the time the page asks for it."""
    threading.Thread(target=analyse, args=(path,), daemon=True).start()
