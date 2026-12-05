import json
import os
import tempfile
import uuid

from dotenv import load_dotenv

load_dotenv()  # before other imports, so e.g. HF_HUB_OFFLINE applies when huggingface_hub loads

from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from flask import Flask, abort, jsonify, redirect, render_template, request, send_from_directory, url_for  # noqa: E402
from werkzeug.security import safe_join  # noqa: E402

from services import harmony  # noqa: E402
from services import loops  # noqa: E402
from services import session as sessions  # noqa: E402
from services import stable_audio  # noqa: E402

app = Flask(__name__)

# Backing tracks: generated ones are saved here by services/stable_audio.py; any other audio file dropped in
# here can be played with /session?file=<name>.
AUDIO_DIR = stable_audio.OUTPUT_DIR

# Metric dials for /session (not shown on the page for now): metric name (services/metrics) -> how it is
# presented to a novice. "ends" label the two ends of the dial in words; "range" overrides the display range.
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
    """What the session page needs to play a backing track in audio/, and start its analysis."""
    path = audio_path(filename)
    sessions.prepare_backing(path)
    harmony.prepare(path)
    return {
        "file": filename,
        "audioUrl": url_for("media", filename=filename),
        "waveformUrl": url_for("waveform", filename=filename),
        "harmonyUrl": url_for("harmony_of", filename=filename),
    }


@app.route("/session")
def session_page():
    """The backing track comes from one of:
    - ?file=<name>: a file already in audio/ (for testing without generating);
    - START's settings with ?mode=play|call: the page asks /api/loops for a seamless loop once it has loaded;
    - ?prompt=...&duration=... without a mode: the page asks /api/generate for one full-length track.
    """
    args = request.args
    instrument = args.get("instrument", "other").lower()
    config = {
        "instrument": instrument,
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
    """After /session: Finish brings the session's settings here, as they were in its URL (file, key, tempo,
    artists, ...). The page is a React app in start-page/ (templates/complete.html is generated); it gets this
    data as JSON. The session's results are placeholders on the page for now (start-page/src/complete/placeholder.ts)."""
    args = request.args
    instrument = args.get("instrument", "other").lower()

    def split(name):
        return [v for v in args.get(name, "").split(",") if v]

    page = {
        "session": {
            "instrument": instrument,
            "key": args.get("key"),
            "tempo": args.get("tempo", type=float),
            "artists": split("artists"),
            "genres": split("genres"),
            "mode": args.get("mode"),
        },
        "metrics": [{**m, **SESSION_METRICS[m["name"]]}
                    for m in sessions.metric_descriptions(list(SESSION_METRICS), instrument=instrument)],
        # The same settings again; with ?file= the session reuses its track instead of generating a new one.
        "replayUrl": url_for("session_page", **args) if args.get("file") or args.get("prompt") else None,
        "startUrl": url_for("start"),
    }
    return render_template("complete.html", page=page)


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


@app.get("/api/harmony/<path:filename>")
def harmony_of(filename):
    """Key and chords of a backing track: {key, chords: [{start, end, label}], available}. key or chords is
    null when the package that estimates it (madmom, or essentia for the key) is not installed."""
    return jsonify(**harmony.analyse(audio_path(filename)), available=harmony.available())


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

    JSON: prompt, duration (seconds, capped to what the backend can make), backend (optional), take
    (optional: one id per press of START; repeating a take reuses its track instead of generating again).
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
            take=str(data.get("take", "")),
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


TAKES_DIR = AUDIO_DIR / "takes"
MAX_TAKE_BYTES = 64 * 1024 * 1024  # 5 min of mono 16-bit audio at 48 kHz is about 29 MB


@app.post("/api/takes")
def save_take():
    """The player's recording from /session, as a WAV file in the form field `audio`. Saved in audio/takes/;
    returns its URL, which Finish hands to /complete as ?recording= (the complete page sends it to /api/analyse)."""
    if request.content_length and request.content_length > MAX_TAKE_BYTES:
        return jsonify(error="the recording is too long"), 413
    upload = request.files.get("audio")
    if upload is None:
        return jsonify(error="'audio' file is required"), 400
    head = upload.stream.read(12)
    if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
        return jsonify(error="the recording must be a WAV file"), 415
    upload.stream.seek(0)
    TAKES_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.wav"
    upload.save(TAKES_DIR / name)
    return jsonify(url=url_for("media", filename=f"takes/{name}")), 201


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

    # The start page sends key=D minor (and mode=play|call for the session); root + mode also work
    root, mode = request.form.get("root", "C"), request.form.get("mode", "major")
    if request.form.get("key"):
        try:
            root, mode = improv.parse_key(request.form["key"])
        except ValueError as e:
            return jsonify(error=str(e)), 422

    suffix = Path(upload.filename).suffix.lower() or ".wav"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        upload.save(tmp)
    try:
        result = improv.analyse_take(
            tmp.name,
            root=root,
            mode=mode,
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
