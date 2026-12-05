import json
import os
import tempfile

from dotenv import load_dotenv

load_dotenv()  # before other imports, so e.g. HF_HUB_OFFLINE applies when huggingface_hub loads

from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from flask import Flask, abort, jsonify, redirect, render_template, request, send_from_directory, url_for  # noqa: E402
from werkzeug.security import safe_join  # noqa: E402

from services import session as sessions  # noqa: E402
from services import stable_audio  # noqa: E402

app = Flask(__name__)

AUDIO_DIR = Path(__file__).resolve().parent / "audio"
# Hardcoded for now: the audio played in the /session playback widget, also used as the backing track for
# the chord metrics. The audio the metrics are computed on is whatever the page streams to /api/metrics.
SESSION_AUDIO = "The HARDEST Solo I've Transcribed In YEARS! George Benson Take Five [sSPtWmavHxo].wav"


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


@app.route("/session")
def session_page():
    config = {
        "audioUrl": url_for("media", filename=SESSION_AUDIO),
        "waveformUrl": url_for("waveform", filename=SESSION_AUDIO),
        "backing": SESSION_AUDIO,
        "instrument": request.args.get("instrument", "other").lower(),
        "workletUrl": url_for("static", filename="session/capture-worklet.js"),
        "metrics": sessions.metric_descriptions(with_backing=True),
    }
    sessions.prepare_backing(audio_path(SESSION_AUDIO))
    return render_template("session.html", config=config)


@app.route("/complete")
def complete():
    return render_template("complete.html")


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
    """Start a metrics session. JSON: sample_rate, instrument, backing (a file in audio/, optional)."""
    data = request.get_json(silent=True) or {}
    backing = audio_path(data["backing"]) if data.get("backing") else None
    session_id = sessions.create_session(int(data.get("sample_rate", 48000)), data.get("instrument", "other"), backing)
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
    """Generate audio from a text prompt via Stable Audio."""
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

    return jsonify(url=url_for("static", filename=f"audio/{filename}"))


def _list_field(name):
    """A list from a form field: repeated fields, a JSON list, or a comma-separated string."""
    values = request.form.getlist(name)
    if len(values) == 1:
        v = values[0].strip()
        if v.startswith("["):
            return [str(x) for x in json.loads(v)]
        values = v.split(",")
    return [v.strip() for v in values if v.strip()]


def _float_field(name, default=None):
    v = request.form.get(name)
    return float(v) if v not in (None, "") else default


def _deps_missing(e):
    return jsonify(error=f"analysis dependencies missing ({e}); pip install -r requirements-analysis.txt"), 503


@app.post("/api/analyse")
def analyse():
    """Analyse a player's recording and recommend who to jam with (see docs/player-analysis.md)."""
    upload = request.files.get("audio")
    if upload is None or not upload.filename:
        return jsonify(error="an 'audio' file is required (wav or mp3)"), 400

    try:
        from services import improv
        from services.improv.matching import DataMissing
    except ImportError as e:
        return _deps_missing(e)

    suffix = Path(upload.filename).suffix.lower() or ".wav"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        upload.save(tmp)
    try:
        result = improv.analyse_take(
            tmp.name,
            root=request.form.get("root", "C"),
            mode=request.form.get("mode", "major"),
            tempo=_float_field("tempo", 100),
            artists=_list_field("artists"),
            genres=_list_field("genres"),
            instrument=request.form.get("instrument"),
            grid_start=_float_field("grid_start"),
            latency=_float_field("latency", 0.0),
            debug=request.form.get("debug") in ("1", "true"),
            hero=request.form.get("hero") or None,
        )
    except ValueError as e:  # includes improv.AnalysisError: bad settings, too few notes
        return jsonify(error=str(e)), 422
    except DataMissing as e:
        return jsonify(error=str(e)), 503
    except ImportError as e:
        return _deps_missing(e)
    finally:
        os.unlink(tmp.name)
    return jsonify(result)


if __name__ == "__main__":
    # Not 5000: macOS's AirPlay Receiver listens there and answers 403.
    app.run(debug=os.getenv("FLASK_DEBUG") == "1", port=int(os.getenv("PORT", "5001")))
