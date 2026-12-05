import os

from dotenv import load_dotenv

load_dotenv()  # before other imports, so e.g. HF_HUB_OFFLINE applies when huggingface_hub loads

from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from flask import Flask, abort, jsonify, redirect, render_template, request, send_from_directory, url_for  # noqa: E402
from werkzeug.security import safe_join  # noqa: E402

from services import session as sessions  # noqa: E402
from services import stable_audio  # noqa: E402

app = Flask(__name__)

# Backing tracks: generated ones are saved here by services/stable_audio.py; any other audio file dropped in
# here can be played with /session?file=<name>.
AUDIO_DIR = stable_audio.OUTPUT_DIR

# Dials on /session: metric name (services/metrics) -> how it is presented to a novice. "ends" label the
# two ends of the dial in words; "range" overrides the metric's display range.
SESSION_METRICS = {
    "chord_fit": {"label": "Notes fit the chords", "ends": ["clashing", "fitting"]},
    "timing_spread": {"label": "Timing wobble", "ends": ["tight", "loose"]},
    "note_density": {"label": "Notes per second", "ends": ["sparse", "busy"]},
    "swing": {"label": "Swing feel", "ends": ["straight", "heavy swing"], "range": [1.0, 3.0]},
}


def audio_path(filename: str) -> str:
    path = safe_join(str(AUDIO_DIR), filename)
    if path is None or not Path(path).is_file():
        abort(404)
    return path


# ---------- Pages ----------

@app.route("/")
def index():
    return redirect(url_for("start"))


@app.route("/start")
def start():
    return render_template("start.html")


def track_info(filename: str) -> dict:
    """What the session page needs to play a backing track in audio/, and start its chord analysis."""
    sessions.prepare_backing(audio_path(filename))
    return {
        "file": filename,
        "audioUrl": url_for("media", filename=filename),
        "waveformUrl": url_for("waveform", filename=filename),
    }


@app.route("/session")
def session_page():
    """The backing track comes from one of:
    - ?file=<name>: a file already in audio/ (for testing without generating);
    - ?prompt=...&duration=...: what START sends; the page asks /api/generate for it once it has loaded.
    """
    args = request.args
    instrument = args.get("instrument", "other").lower()
    config = {
        "instrument": instrument,
        "workletUrl": url_for("static", filename="session/capture-worklet.js"),
        "metrics": [{**m, **SESSION_METRICS[m["name"]]}
                    for m in sessions.metric_descriptions(list(SESSION_METRICS), instrument=instrument)],
        "track": track_info(args["file"]) if args.get("file") else None,
        "generate": None,
    }
    if not config["track"] and args.get("prompt"):
        requested = args.get("duration", 60, type=float)
        duration = min(requested, stable_audio.max_duration())
        config["generate"] = {"prompt": args["prompt"], "duration": duration, "requested": requested}
    return render_template("session.html", config=config)


def sparkline(curve: list, lo: float, hi: float, width: int = 240, height: int = 48) -> str:
    """SVG path through a metric's curve, scaled to its display range; gaps (None) break the line."""
    step = width / max(1, len(curve) - 1)
    path, pen_down = [], False
    for i, v in enumerate(curve):
        if v is None:
            pen_down = False
            continue
        y = height - min(1.0, max(0.0, (v - lo) / ((hi - lo) or 1.0))) * height
        path.append(f"{'L' if pen_down else 'M'}{i * step:.1f} {y:.1f}")
        pen_down = True
    return " ".join(path)


def expert_verdict(mean: float, expert_range) -> str:
    if not expert_range:
        return ""
    lo, hi = expert_range
    mean = round(mean, 2)  # as shown on the page, so 0.78 never reads "below 0.78"
    return "in the range pros play at" if lo <= mean <= hi else ("below" if mean < lo else "above") + " the pro range"


@app.route("/complete")
def complete():
    """Summary of a finished /session: ?session=<metrics session id>, plus ?file= and ?instrument= so the
    player can go again with the same backing track."""
    args = request.args
    session = sessions.get_session(args.get("session", ""))
    instrument = args.get("instrument", "other").lower()
    replay = url_for("session_page", file=args["file"], instrument=instrument) if args.get("file") else None
    if session is None:
        return render_template("complete.html", summary=None, replay=replay)

    summary = session.summary()
    metrics = []
    for m in sessions.metric_descriptions(list(SESSION_METRICS), instrument=instrument):
        m = {**m, **SESSION_METRICS[m["name"]]}
        stats = summary["metrics"].get(m["name"])
        if stats:
            lo, hi = m["range"]
            stats = {**stats,
                     "fraction": min(1.0, max(0.0, (stats["mean"] - lo) / ((hi - lo) or 1.0))),
                     "path": sparkline(stats["curve"], lo, hi),
                     "verdict": expert_verdict(stats["mean"], m.get("expertRange"))}
            if m.get("expertRange"):
                elo, ehi = m["expertRange"]
                stats["expert"] = [min(1.0, max(0.0, (x - lo) / ((hi - lo) or 1.0))) for x in (elo, ehi)]
        metrics.append({**m, "stats": stats})
    return render_template("complete.html", summary=summary, metrics=metrics, replay=replay)


@app.route("/media/<path:filename>")
def media(filename):
    """Audio files from audio/ (supports HTTP range requests, for seeking)."""
    audio_path(filename)
    return send_from_directory(AUDIO_DIR, filename)


# ---------- API ----------

@app.get("/api/waveform/<path:filename>")
def waveform(filename):
    """Waveform peaks for the playback widget; optional ?start=&end= in seconds."""
    start = request.args.get("start", 0.0, type=float)
    end = request.args.get("end", None, type=float)
    return jsonify(sessions.waveform_peaks(audio_path(filename), start, end))


@app.post("/api/metrics/sessions")
def create_metrics_session():
    """Start a metrics session. JSON: sample_rate, instrument, backing (a file in audio/, optional),
    metrics (names, optional: default all)."""
    data = request.get_json(silent=True) or {}
    backing = audio_path(data["backing"]) if data.get("backing") else None
    session_id = sessions.create_session(int(data.get("sample_rate", 48000)), data.get("instrument", "other"),
                                         backing, data.get("metrics"))
    return jsonify(id=session_id)


@app.post("/api/metrics/sessions/<session_id>/audio")
def push_metrics_audio(session_id):
    """Body: mono float32 little-endian samples. ?t= backing playback position (s) at the end of the chunk."""
    session = sessions.get_session(session_id)
    if session is None:
        abort(404)
    samples = np.frombuffer(request.get_data(), dtype="<f4")
    return jsonify(session.push(samples, request.args.get("t", 0.0, type=float)))

@app.post("/api/generate")
def generate():
    """Generate audio from a text prompt via Stable Audio, saved in audio/.

    JSON: prompt, duration (seconds, capped to what the backend can make), backend (optional).
    Returns the file name and the URLs the session page plays and draws it from.
    """
    data = request.get_json(silent=True) or {}
    prompt = data.get("prompt")
    if not prompt:
        return jsonify(error="'prompt' is required"), 400

    try:
        filename = stable_audio.generate(
            prompt,
            duration=data.get("duration", 10),
            backend=data.get("backend"),  # optional override: "api" or "local"
        )
    except stable_audio.StableAudioError as e:
        return jsonify(error=str(e)), 502

    return jsonify(url=url_for("media", filename=filename), **track_info(filename))


if __name__ == "__main__":
    # Not 5000: macOS's AirPlay Receiver listens there and answers 403.
    app.run(debug=os.getenv("FLASK_DEBUG") == "1", port=int(os.getenv("PORT", "5001")))
