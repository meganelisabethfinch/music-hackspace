import os

from dotenv import load_dotenv

load_dotenv()  # before other imports, so e.g. HF_HUB_OFFLINE applies when huggingface_hub loads

from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from flask import Flask, abort, jsonify, redirect, render_template, request, send_from_directory, url_for  # noqa: E402
from werkzeug.security import safe_join  # noqa: E402

from services import loops  # noqa: E402
from services import session as sessions  # noqa: E402
from services import stable_audio  # noqa: E402

app = Flask(__name__)

# Backing tracks: generated ones are saved here by services/stable_audio.py; any other audio file dropped in
# here can be played with /session?file=<name>.
AUDIO_DIR = stable_audio.OUTPUT_DIR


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
    - START's settings with ?mode=play|call: the page asks /api/loops for a seamless loop once it has loaded;
    - ?prompt=...&duration=... without a mode: the page asks /api/generate for one full-length track.
    """
    args = request.args
    config = {
        "instrument": args.get("instrument", "other").lower(),
        "workletUrl": url_for("static", filename="session/capture-worklet.js"),
        "metrics": sessions.metric_descriptions(with_backing=True),
        "track": track_info(args["file"]) if args.get("file") else None,
        "generate": None,
        "loop": None,
    }
    if not config["track"] and args.get("mode"):
        config["loop"] = args.to_dict()  # posted as is to /api/loops
    elif not config["track"] and args.get("prompt"):
        requested = args.get("duration", 60, type=float)
        duration = min(requested, stable_audio.max_duration())
        config["generate"] = {"prompt": args["prompt"], "duration": duration, "requested": requested}
    return render_template("session.html", config=config)


@app.route("/loops-test")
def loops_test():
    """Dev page: generates a loop from the start page's query string via POST /api/loops and plays it."""
    return render_template("loops_test.html")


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


@app.post("/api/loops")
def create_loop():
    """One seamless backing loop (plus a call layer in call mode) from the start page's sessionParams.
    JSON: prompt, instrument, artists, genres, key, tempo, mode (play|call), bars (1|2|4), seed, backend."""
    data = request.get_json(silent=True) or {}
    try:
        spec = loops.spec_from_params(data)
        loop = loops.generate_loop(spec, preference=data.get("backend"), out_dir=AUDIO_DIR / "loops")
    except loops.LoopError as e:
        return jsonify(error=str(e)), 400
    except Exception as e:  # model or API failure
        app.logger.exception("loop generation failed")
        return jsonify(error=f"generation failed: {e}"), 502
    rel = lambda p: Path(os.path.relpath(p, AUDIO_DIR)).as_posix()  # noqa: E731
    body = loop.to_json(lambda p: url_for("media", filename=rel(p)))
    # What the session player needs: it plays the mix; the chord metrics analyse the backing stem (no call layer).
    body.update(track_info(rel(loop.backing_path)), audioUrl=body["mix_url"],
                waveformUrl=url_for("waveform", filename=rel(loop.mix_path)))
    app.logger.info("loop %s: %s", loop.id, body)
    return jsonify(body)


if __name__ == "__main__":
    # Not 5000: macOS's AirPlay Receiver listens there and answers 403.
    app.run(debug=os.getenv("FLASK_DEBUG") == "1", port=int(os.getenv("PORT", "5001")))
