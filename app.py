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

AUDIO_DIR = Path(__file__).resolve().parent / "audio"  # session loops are generated into audio/loops/<id>/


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
    """Generates a loop from the start page's settings (the query string START sends) and plays it."""
    if not request.args.get("key"):  # not from the start page: nothing to generate
        return redirect(url_for("start"))
    try:
        loop = loops.generate_loop(loops.spec_from_params(request.args.to_dict()), out_dir=AUDIO_DIR / "loops")
    except loops.LoopError as e:
        return f"Can't make a loop from these settings: {e}", 400
    except Exception as e:  # model or API failure
        app.logger.exception("loop generation failed")
        return f"Loop generation failed: {e}", 502
    rel = lambda p: Path(p).relative_to(AUDIO_DIR).as_posix()  # noqa: E731
    play, backing = rel(loop.mix_path), rel(loop.backing_path)
    sections = ([{"start": r.start, "end": r.end, "label": f"call {r.variation + 1}"} for r in loop.calls] +
                [{"start": r.start, "end": r.end, "label": "you"} for r in loop.gaps])
    app.logger.info("session loop %s: %s", loop.id, loop.to_json())
    config = {
        "audioUrl": url_for("media", filename=play),
        "waveformUrl": url_for("waveform", filename=play),
        "backing": backing,  # the backing stem (no call layer), for the chord metrics
        "instrument": request.args.get("instrument", "other").lower(),
        "workletUrl": url_for("static", filename="session/capture-worklet.js"),
        "metrics": sessions.metric_descriptions(with_backing=True),
        "loop": True,
        "sections": sections,
    }
    sessions.prepare_backing(audio_path(backing))
    spec = loop.spec
    who = ", ".join(spec.style.artists + spec.style.genres) or "no artist or genre"
    mode = f"call and response, trading {spec.call.bars}s ({spec.call.variations} calls)" if spec.call else "play along"
    loop_info = {"id": loop.id, "prompt": spec.style.prompt,
                 "summary": f"{who} · {spec.instrument or 'any instrument'} · {spec.grid.key} · {spec.grid.bpm:g} BPM · "
                            f"{spec.loop_bars} bars ({loop.seconds:.1f} s) · {mode} · {loop.backend} model · seed {spec.seed}"
                            + "".join(f" · ⚠ {w}" for w in loop.warnings)}
    return render_template("session.html", config=config, loop_info=loop_info)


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


@app.post("/api/loops")
def create_loop():
    """One seamless backing loop (plus a call layer in call mode) from the start page's sessionParams.
    JSON: prompt, instrument, artists, genres, key, tempo, mode (play|call), bars (1|2|4), seed, backend."""
    data = request.get_json(silent=True) or {}
    try:
        spec = loops.spec_from_params(data)
        loop = loops.generate_loop(spec, preference=data.get("backend"))
    except loops.LoopError as e:
        return jsonify(error=str(e)), 400
    except Exception as e:  # model or API failure
        app.logger.exception("loop generation failed")
        return jsonify(error=f"generation failed: {e}"), 502
    static_url = lambda p: url_for("static", filename=os.path.relpath(p, app.static_folder))  # noqa: E731
    return jsonify(loop.to_json(static_url))


if __name__ == "__main__":
    # Not 5000: macOS's AirPlay Receiver listens there and answers 403.
    app.run(debug=os.getenv("FLASK_DEBUG") == "1", port=int(os.getenv("PORT", "5001")))
