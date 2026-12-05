"""Key, chord and beat estimation for backing tracks, from audio.

Uses optional packages; whatever is not installed is skipped rather than raising:
- madmom: chords with their boundaries (deep chroma + CRF, Korzeniowski & Widmer 2016), key (CNN,
  Korzeniowski & Widmer 2018), and beats with bar lines (RNN + DBN downbeat tracking, Böck et al. 2016).
- essentia: key (KeyExtractor), used when madmom is not installed.

madmom labels major/minor triads only. Each chord's seventh is added from the segment's deep chroma by
template matching (Fujishima 1999), keeping madmom's root and boundaries.
"""
import logging
import os
import tempfile
import threading

import numpy as np

log = logging.getLogger(__name__)

try:
    from madmom.audio.chroma import DeepChromaProcessor
    from madmom.features.chords import DeepChromaChordRecognitionProcessor
    from madmom.features.downbeats import DBNDownBeatTrackingProcessor, RNNDownBeatProcessor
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
BEAT_FPS = 100   # frames per second of madmom's RNNDownBeatProcessor
BEATS_PER_BAR = (3, 4)  # time signatures the downbeat tracker chooses between (3/4, 4/4)

_lock = threading.Lock()           # loading madmom's models
_analysis_lock = threading.Lock()  # one analysis at a time, so a page request waits for the background one
_results = {}
_processors = {}


def available() -> dict:
    """Which estimates can be made with the installed packages."""
    return {"chords": DeepChromaProcessor is not None, "beats": DeepChromaProcessor is not None,
            "key": DeepChromaProcessor is not None or essentia_standard is not None}


def _processor(name: str):
    """madmom processors load their models once and are shared."""
    with _lock:
        if name not in _processors:
            _processors[name] = {
                "chroma": DeepChromaProcessor, "chords": DeepChromaChordRecognitionProcessor,
                "key": CNNKeyRecognitionProcessor, "downbeat_activations": RNNDownBeatProcessor,
                "downbeats": lambda: DBNDownBeatTrackingProcessor(beats_per_bar=list(BEATS_PER_BAR), fps=BEAT_FPS),
            }[name]()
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


def estimate_section_keys(path: str, ranges) -> list:
    """One key label per (start, end) range in seconds, each estimated on that part of the audio alone (None per
    range if no key estimator is installed or it fails there)."""
    if not available()["key"]:
        return [None] * len(ranges)
    import soundfile as sf

    audio, sr = sf.read(path, dtype="float32", always_2d=True)
    keys = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, (start, end) in enumerate(ranges):
            part = audio[max(0, int(start * sr)):max(0, int(end * sr))]
            if len(part) < sr:  # under a second: nothing to go on
                keys.append(None)
                continue
            clip = os.path.join(tmp, f"section{i}.wav")
            sf.write(clip, part, sr)
            try:
                keys.append(estimate_key(clip))
            except Exception:
                log.exception("key estimation failed for %s %.1f-%.1f s", path, start, end)
                keys.append(None)
    return keys


def section_keys(path: str, ranges) -> list:
    """estimate_section_keys, cached per file and ranges."""
    ranges = tuple((round(float(a), 3), round(float(b), 3)) for a, b in ranges)
    with _analysis_lock:
        if (path, ranges) not in _results:
            _results[(path, ranges)] = estimate_section_keys(path, ranges)
        return _results[(path, ranges)]


def estimate_beats(path: str, ranges=None) -> dict:
    """Beats and bar lines: {"beats": [{"time", "beat"}] (beat 1 = a bar line), "sections": [{"start", "end",
    "beats_per_bar", "bpm"}]}. The network runs once over the whole file; the beats are then decoded separately for
    each (start, end) range in seconds (default: the whole file), so each section gets its own time signature and
    tempo. None if madmom is not installed."""
    if not available()["beats"]:
        return None
    activations = _processor("downbeat_activations")(path)
    if not ranges:
        ranges = [(0.0, len(activations) / BEAT_FPS)]
    beats, sections = [], []
    for start, end in ranges:
        a, b = int(start * BEAT_FPS), min(len(activations), int(end * BEAT_FPS))
        found = _processor("downbeats")(activations[a:b]) if b - a > BEAT_FPS else np.zeros((0, 2))
        times, numbers = found[:, 0] + a / BEAT_FPS, found[:, 1].astype(int)
        beats += [{"time": round(float(t), 3), "beat": int(n)} for t, n in zip(times, numbers)]
        sections.append({"start": start, "end": end,
                         "beats_per_bar": int(numbers.max()) if len(numbers) else None,
                         "bpm": round(60 / float(np.median(np.diff(times))), 1) if len(times) > 1 else None})
    return {"beats": beats, "sections": sections}


def beats(path: str, ranges=()) -> dict:
    """estimate_beats, cached per file and ranges; None (not raising) if madmom is missing or it fails."""
    ranges = tuple((round(float(a), 3), round(float(b), 3)) for a, b in ranges)
    with _analysis_lock:
        if ("beats", path, ranges) not in _results:
            try:
                _results[("beats", path, ranges)] = estimate_beats(path, ranges)
            except Exception:
                log.exception("beat estimation failed for %s", path)
                _results[("beats", path, ranges)] = None
        return _results[("beats", path, ranges)]


def analyse(path: str, chords: bool = True) -> dict:
    """Key and (if `chords`) chords of an audio file, each None if its package is missing, it is not asked for, or
    the estimate fails. Each is cached on its own, so turning chords off skips their (slower) estimate."""
    result = {"key": None, "chords": None}
    if available()["key"]:
        result["key"] = _cached(("key", path), estimate_key, path)
    if chords and available()["chords"]:
        result["chords"] = _cached(("chords", path), estimate_chords, path)
    return result


def _cached(key, estimate, path):
    with _analysis_lock:
        if key not in _results:
            try:
                _results[key] = estimate(path)
            except Exception:
                log.exception("%s estimation failed for %s", key[0], path)
                _results[key] = None
        return _results[key]


def prepare(path: str, chords: bool = True) -> None:
    """Start the analysis in the background, so it is cached by the time the page asks for it."""
    threading.Thread(target=analyse, args=(path, chords), daemon=True).start()
