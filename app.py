import importlib.util
import json
import os
import re
import tempfile
import threading
import time
import uuid

from dotenv import load_dotenv

load_dotenv()  # before other imports, so e.g. HF_HUB_OFFLINE applies when huggingface_hub loads

from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from flask import Flask, abort, g, jsonify, redirect, render_template, request, send_from_directory, url_for  # noqa: E402
from werkzeug.security import safe_join  # noqa: E402

from services import harmony  # noqa: E402
from services import saved_sessions  # noqa: E402
from services import loops  # noqa: E402
from services import session as sessions  # noqa: E402
from services import stable_audio  # noqa: E402
from services.accelerator import request_priority  # noqa: E402

app = Flask(__name__)


@app.before_request
def prioritize_model_request():
    foreground = request.headers.get("X-Session-Foreground") == "1"
    g.model_priority = request_priority.set((foreground, time.monotonic_ns()))


@app.teardown_request
def reset_model_priority(_error):
    token = g.pop("model_priority", None)
    if token is not None:
        request_priority.reset(token)

# Backing tracks: generated ones are saved here by services/stable_audio.py; any other audio file dropped in
# here can be played with /session?file=<name>.
AUDIO_DIR = stable_audio.OUTPUT_DIR
SAVED_DIR = AUDIO_DIR / "saved"  # saved sessions (/my-sessions), one folder each

# The metrics shown for a session (/complete's tiles; /session's dials, not shown on the page for now): the ones
# most linked to judged quality in METRICS.md ([1], NIME 2015), strongest first. Metric name (services/metrics live,
# services/improv/quality.py for the take) -> how it is presented to a novice. "ends" label the two ends of the dial
# in words; "range" overrides the display range.
SESSION_METRICS = {
    "swing": {"label": "Swing feel", "ends": ["straight", "heavy swing"], "range": [1.0, 3.0]},
    "guide_voice_leading": {"label": "Leading into chord changes", "ends": ["rarely", "often"], "display": "percent"},
    "chord_tones_spread": {"label": "Chord-tone consistency", "ends": ["steady", "all over"]},
    "chord_fit": {"label": "Notes fit the chords", "ends": ["clashing", "fitting"], "display": "percent"},
    "note_density": {"label": "Notes per second", "ends": ["sparse", "busy"]},
}


# Switches in the site menu (templates/topbar.html): analysis the server can skip when it isn't shown, what the
# timeline shows, and steps of generation that can be skipped to save time. Stored in cookies (absent = on);
# unavailable (and off) without the package that does it. name: (menu group, label, package needed or None).
ANALYSIS_OPTIONS = {
    "beats": ("Backing track info", "Beat tracking", "madmom"),
    "chords": ("Backing track info", "Chord estimation", "madmom"),
    "sections": ("Backing track info", "Sections", None),
    "stems": ("Player analysis", "Stem separation", "demucs"),
    "transcription": ("Player analysis", "Transcription", "muscriptor"),
}


def _stems_available() -> bool:
    """Demucs installed (its model is checked when the analysis loads it, and skipped with a note if missing)."""
    return importlib.util.find_spec("demucs") is not None


def _transcription_available() -> bool:
    """MuScriptor installed and its model downloaded (bash scripts/download_muscriptor_model.sh). Without it there are
    no notes, so no "How you played" on /complete."""
    if importlib.util.find_spec("muscriptor") is None:
        return False
    from services.improv import lead

    return lead.downloaded()


def analysis_settings() -> dict:
    """{name: {"group", "label", "needs", "available", "on"}} for each option, for this request."""
    available = {**harmony.available(), "sections": True, "stems": _stems_available(),
                 "transcription": _transcription_available()}
    return {name: {"group": group, "label": label, "needs": needs, "available": available[name],
                   "on": available[name] and request.cookies.get(f"analysis_{name}") != "off"}
            for name, (group, label, needs) in ANALYSIS_OPTIONS.items()}


@app.context_processor
def inject_analysis_settings():
    return {"analysis": analysis_settings()}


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
    try:  # in the background, and only if the local model is used: ready, or nearly, when the session needs it
        stable_audio.preload_local_model()
    except Exception:  # never in the way of the start page
        app.logger.exception("could not start preloading the local model")
    return render_template("start.html")


# Choices for the session page's "Next section" control: a few of the start page's artists (all in
# static/start/artists.json, so their tags reach the prompt), its genres (start-page/src/lib/jam.ts GENRES) and keys.
NEXT_SECTION = {
    "artists": ["Ed Sheeran", "Oasis", "Frank Sinatra", "B.B. King", "Santana", "James Brown", "Pink Floyd",
                "Coldplay", "Daft Punk", "Miles Davis", "Chet Baker"],
    "genres": ["Bossa Nova", "Rock", "Progressive Rock", "Latin", "Jazz", "Blues", "Funk", "Neo-soul", "Pop", "Reggae",
               "Hip hop", "Electronic", "Soul", "Metal"],
    "keys": [f"{root} {mode}" for mode in ("major", "minor")
             for root in ("C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")],
}


def preload_analysis() -> None:
    """Start loading the player-analysis models in the background (once), so /complete's analysis is quick. Skipped
    when the analysis dependencies are not installed."""
    if importlib.util.find_spec("transformers") is None:  # the analysis packages in requirements.txt not installed
        return
    from services import improv

    improv.start_warm_up()


def track_info(filename: str) -> dict:
    """What the session page needs to play a backing track in audio/, and start its analysis."""
    path = audio_path(filename)
    sessions.prepare_backing(path)
    harmony.prepare(path, chords=analysis_settings()["chords"]["on"])
    return {
        "file": filename,
        "audioUrl": url_for("media", filename=filename),
        "waveformUrl": url_for("waveform", filename=filename),
        "harmonyUrl": url_for("harmony_of", filename=filename),
        "beatsUrl": url_for("beats_of", filename=filename),
    }


@app.route("/session")
def session_page():
    """The backing track comes from one of:
    - ?file=<name>: a file already in audio/ (for testing without generating);
    - START's settings with ?mode=play|call: the page asks /api/loops for a seamless loop once it has loaded;
    - ?prompt=...&duration=... without a mode: the page asks /api/generate for one full-length track.
    """
    args = request.args
    preload_analysis()  # ready by the time the player presses Finish
    instrument = args.get("instrument", "other").lower()
    track = saved_track_info(args["saved"]) if args.get("saved") else None
    config = {
        "instrument": instrument,
        "track": track or (track_info(args["file"]) if args.get("file") else None),
        "generate": None,
        "loop": None,
        "analysis": {name: option["on"] for name, option in analysis_settings().items()},
    }
    if not config["track"] and args.get("mode"):
        config["loop"] = args.to_dict()  # posted as is to /api/loops
    elif not config["track"] and args.get("prompt"):
        requested = args.get("duration", 60, type=float)
        duration = min(requested, stable_audio.max_duration())
        config["generate"] = {"prompt": args["prompt"], "duration": duration, "requested": requested}
    return render_template("session.html", config=config, next_section=NEXT_SECTION)


@app.route("/my-sessions")
def my_sessions():
    """Saved sessions: open one again (its backing track and analysis) or delete it."""
    sessions = saved_sessions.list_all(SAVED_DIR)
    for s in sessions:
        keep = {k: v for k, v in s.get("settings", {}).items() if k not in ("take", "file", "saved")}
        s["open_url"] = url_for("session_page", saved=s["id"], **keep)
    return render_template("my_sessions.html", sessions=sessions)


@app.route("/loops-test")
def loops_test():
    """Dev page: generates a loop from the start page's query string via POST /api/loops and plays it."""
    return render_template("loops_test.html")


@app.route("/complete")
def complete():
    """After /session: Finish brings the session's settings here, as they were in its URL (file, key, tempo,
    artists, ...). The page is a React app in start-page/ (templates/complete.html is generated); it gets this
    data as JSON. The session's results are placeholders on the page for now (start-page/src/complete/placeholder.ts)."""
    preload_analysis()  # normally already done by /session; not if the server restarted since
    args = request.args
    instrument = args.get("instrument", "other").lower()
    saved_track = saved_track_info(args["saved"]) if args.get("saved") else None
    file = args.get("file")
    take = args.get("take", "")
    cached_track = None
    if not saved_track and not file and re.fullmatch(r"[A-Za-z0-9_-]{1,32}", take):
        cache = LOOP_TAKES_DIR / f"{take}.json"
        if cache.is_file():
            cached_track = json.loads(cache.read_text())
            file = cached_track.get("file")
    file = file or args.get("backing")
    harmony_url = saved_track["harmonyUrl"] if saved_track else url_for("harmony_of", filename=file) if file else None
    beats_url = saved_track["beatsUrl"] if saved_track else url_for("beats_of", filename=file) if file else None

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
            "file": file,  # the backing track, for the chord-based metrics
            "saved": saved_track["saved"] if saved_track else None,
        },
        "backingUrl": (saved_track or cached_track or {}).get("audioUrl"),
        "harmonyUrl": harmony_url,
        "beatsUrl": beats_url,
        "metrics": [{**m, **SESSION_METRICS[m["name"]]}
                    for m in sessions.metric_descriptions(list(SESSION_METRICS), instrument=instrument)],
        # The same settings again; with ?file= the session reuses its track instead of generating a new one.
        "replayUrl": url_for("session_page", **args) if args.get("file") or args.get("prompt") else None,
        # Transcription on (site menu) and available: without notes there is nothing to measure, so no "How you played"
        "transcription": analysis_settings()["transcription"]["on"],
        "startUrl": url_for("start"),
    }
    return render_template("complete.html", page=page)


@app.route("/media/<path:filename>")
def media(filename):
    """Audio files from audio/ (supports HTTP range requests, for seeking)."""
    audio_path(filename)
    return send_from_directory(AUDIO_DIR, filename)


# ---------- API ----------

# ---------- Saved sessions ----------

def _analysis_ranges(track: dict):
    """A track with sections: (ranges for keys: each section without its transition, ranges for beats: each whole
    section), in seconds, as the session page asks for them. ([], []) for a single section."""
    sections, transitions = track.get("section_regions") or [], track.get("transition_regions") or []
    if len(sections) < 2:
        return [], []
    keys = [(s["start"], transitions[i]["start"] if i < len(transitions) else s["end"]) for i, s in enumerate(sections)]
    return keys, [(s["start"], s["end"]) for s in sections]


def _analyse_for_saving(path: str, track: dict) -> dict:
    """The analysis that is on in the menu (mostly cached by now: the session page already asked for it)."""
    settings = analysis_settings()
    key_ranges, beat_ranges = _analysis_ranges(track)
    found = harmony.analyse(path, chords=settings["chords"]["on"])
    return {"key": found["key"], "chords": found["chords"],
            "section_keys": harmony.section_keys(path, key_ranges) if key_ranges else None,
            "beats": harmony.beats(path, beat_ranges) if settings["beats"]["on"] else None}


def _media_file(url: str) -> str:
    """'/media/loops/x/mix.wav' -> 'loops/x/mix.wav' (404 unless it is a file in audio/)."""
    prefix = url_for("media", filename="")
    if not url or not url.startswith(prefix):
        abort(400)
    filename = url[len(prefix):]
    audio_path(filename)
    return filename


def _saved_or_404(session_id: str) -> dict:
    session = saved_sessions.load(SAVED_DIR, session_id)
    if session is None:
        abort(404)
    return session


def saved_track_info(session_id: str) -> dict:
    """What the session page needs to play a saved session: like track_info, plus its structure, and with its
    saved analysis instead of a fresh one."""
    s = _saved_or_404(session_id)
    folder = f"saved/{session_id}"
    return {
        "file": f"{folder}/{s['analysis_audio']}",
        "audioUrl": url_for("media", filename=f"{folder}/{s['audio']}"),
        "waveformUrl": url_for("waveform", filename=f"{folder}/{s['audio']}"),
        "harmonyUrl": url_for("saved_harmony", session_id=session_id),
        "beatsUrl": url_for("saved_beats", session_id=session_id),
        "loop": s["loop"], "saved": session_id, "title": s["title"],
        **{k: s.get(k) or [] for k in saved_sessions.REGION_KEYS},
    }


@app.post("/api/sessions")
def save_session():
    """Save the session's backing track and its analysis (never the microphone). JSON: track (what the session page
    got from /api/loops or /api/generate), settings (the START settings from its URL). -> {id, title, url}."""
    data = request.get_json(silent=True) or {}
    track, settings = data.get("track") or {}, data.get("settings") or {}
    audio = _media_file(track.get("audioUrl", ""))
    analysis_audio = track.get("file") or audio
    path = audio_path(analysis_audio)
    session = saved_sessions.save(SAVED_DIR, Path(audio_path(audio)), Path(path), track,
                                  {k: str(v) for k, v in settings.items()}, _analyse_for_saving(path, track))
    return jsonify(id=session["id"], title=session["title"], url=url_for("my_sessions"))


@app.delete("/api/sessions/<session_id>")
def delete_session(session_id):
    if not saved_sessions.delete(SAVED_DIR, session_id):
        abort(404)
    return jsonify(deleted=session_id)


@app.get("/api/sessions/<session_id>/harmony")
def saved_harmony(session_id):
    """The saved key and chords, as /api/harmony gives them. Chords that were off when it was saved are found
    now (if chord estimation is on) and saved too."""
    s = _saved_or_404(session_id)
    saved = s["analysis"]
    chords_on = analysis_settings()["chords"]["on"]
    if chords_on and saved.get("chords") is None:
        saved["chords"] = harmony.analyse(audio_path(f"saved/{session_id}/{s['analysis_audio']}"))["chords"]
        saved_sessions.update_analysis(SAVED_DIR, session_id, saved)
    return jsonify(key=saved.get("key"), chords=saved.get("chords") if chords_on else None,
                   section_keys=saved.get("section_keys"), available=harmony.available())


@app.get("/api/sessions/<session_id>/beats")
def saved_beats(session_id):
    """The saved beats, as /api/beats gives them (found now and saved if they were off when it was saved)."""
    s = _saved_or_404(session_id)
    if not analysis_settings()["beats"]["on"]:
        return jsonify(None)
    saved = s["analysis"]
    if saved.get("beats") is None:
        saved["beats"] = harmony.beats(audio_path(f"saved/{session_id}/{s['analysis_audio']}"), _analysis_ranges(s)[1])
        saved_sessions.update_analysis(SAVED_DIR, session_id, saved)
    return jsonify(saved["beats"])


@app.get("/api/waveform/<path:filename>")
def waveform(filename):
    """Waveform peaks for the playback widget; optional ?start=&end= in seconds."""
    start = request.args.get("start", 0.0, type=float)
    end = request.args.get("end", None, type=float)
    return jsonify(sessions.waveform_peaks(audio_path(filename), start, end))


def _section_ranges():
    """?sections=0-12,16-28 (seconds) -> [(0, 12), (16, 28)]; raises ValueError on a bad range."""
    ranges = []
    for part in filter(None, request.args.get("sections", "").split(",")):
        start, end = (float(x) for x in part.split("-"))
        ranges.append((start, end))
    return ranges


@app.get("/api/beats/<path:filename>")
def beats_of(filename):
    """Beats and bar lines of a backing track (madmom): {beats: [{time, beat}], sections: [{start, end,
    beats_per_bar, bpm}]}, beat 1 being a bar line; null if madmom is not installed. Optional ?sections=0-12,16-28:
    each range (s) gets its own time signature and tempo."""
    path = audio_path(filename)
    try:
        ranges = _section_ranges()
    except ValueError:
        return jsonify(error="bad sections; use start-end in seconds, comma-separated"), 400
    if not analysis_settings()["beats"]["on"]:  # turned off in the menu: don't spend time on it
        return jsonify(None)
    return jsonify(harmony.beats(path, ranges))


@app.get("/api/harmony/<path:filename>")
def harmony_of(filename):
    """Key and chords of a backing track: {key, chords: [{start, end, label}], section_keys, available}. key or
    chords is null when the package that estimates it (madmom, or essentia for the key) is not installed.
    Optional ?sections=0-12,16-28: time ranges (s) to estimate a key for separately; section_keys has one key (or
    null) per range, in order."""
    path = audio_path(filename)
    try:
        ranges = _section_ranges()
    except ValueError:
        return jsonify(error="bad sections; use start-end in seconds, comma-separated"), 400
    return jsonify(**harmony.analyse(path, chords=analysis_settings()["chords"]["on"]), section_keys=harmony.section_keys(path, ranges) if ranges else None,
                   available=harmony.available())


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


# Loops by take (one per press of START): a repeated request for a take, such as a page refresh, gets the same
# loop back instead of a new one. Saved as the response JSON, so it survives a server restart.
LOOP_TAKES_DIR = AUDIO_DIR / "loops" / "takes"
_take_locks: dict = {}
_take_locks_guard = threading.Lock()


def _take_lock(take: str) -> threading.Lock:
    with _take_locks_guard:
        return _take_locks.setdefault(take, threading.Lock())


@app.post("/api/prompt")
def loop_prompt():
    """The backing prompt (and band) for the start page's settings, as /api/loops will generate it. The prompt is
    only written in services/loops/prompts.py. JSON: instrument, artists, genres, key (optional), tempo, seed."""
    try:
        return jsonify(loops.prompt_preview(request.get_json(silent=True) or {}))
    except loops.LoopError as e:
        return jsonify({"error": str(e)}), 400


@app.post("/api/loops")
def create_loop():
    """One seamless backing loop (plus a call layer in call mode) from the start page's sessionParams.
    JSON: prompt, instrument, artists, genres, key, tempo, mode (play|call), bars (1|2|4), seed, backend,
    take (optional: one id per press of START; repeating a take returns its loop instead of generating again)."""
    data = request.get_json(silent=True) or {}
    take = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("take", "")))[:32]
    if not take:
        return _create_loop(data)
    saved = LOOP_TAKES_DIR / f"{take}.json"
    with _take_lock(take):  # a refresh while the take is generating waits for it, then reuses it
        if saved.is_file():
            body = json.loads(saved.read_text())
            path = safe_join(str(AUDIO_DIR), body.get("file", ""))
            if path and Path(path).is_file():  # otherwise its files were deleted: generate a new loop
                harmony.prepare(path, chords=analysis_settings()["chords"]["on"])
                return jsonify(body)
        response = app.make_response(_create_loop(data))
        if response.status_code == 200:
            LOOP_TAKES_DIR.mkdir(parents=True, exist_ok=True)
            saved.write_text(json.dumps(response.get_json()))
        return response


def _create_loop(data: dict):
    try:
        spec = loops.spec_from_params(data)
        loop = loops.generate_loop(spec, preference=data.get("backend"), out_dir=AUDIO_DIR / "loops")
    except loops.LoopError as e:
        return jsonify(error=str(e)), 400
    except Exception as e:  # model or API failure
        app.logger.exception("loop generation failed")
        return jsonify(error=f"generation failed: {e}"), 502
    loops.save_meta(loop, Path(loop.mix_path).parent)  # so a live transition can start from it
    body = _loop_body(loop)
    app.logger.info("loop %s: %s", loop.id, body)
    return jsonify(body)


def _rel(path):
    return Path(os.path.relpath(path, AUDIO_DIR)).as_posix()


def _loop_body(loop):
    body = loop.to_json(lambda p: url_for("media", filename=_rel(p)))
    body.update(artists=list(loop.spec.style.artists), genres=list(loop.spec.style.genres))
    # What the session player needs: it plays the mix; the chord metrics analyse the backing stem (no call layer).
    body.update(track_info(_rel(loop.backing_path)), audioUrl=body["mix_url"],
                waveformUrl=url_for("waveform", filename=_rel(loop.mix_path)))
    return body


@app.post("/api/transitions")
def create_transition():
    """Live transition from a loop made by /api/loops (or an earlier transition) to a new loop in a new style, joined
    the way a track's sections are (services/loops/live.py). JSON: from (loop id); any /api/loops style field to change
    (artists, genres, key, tempo, prompt, mode, bars, seed: the rest is kept from the old loop); transition_bars
    (1-4, default 2); backend (default: the old loop's). Returns {transition: the clip to switch to, loop: the new
    loop, same shape as /api/loops}."""
    data = request.get_json(silent=True) or {}
    try:
        t = loops.live_transition(data, out_dir=AUDIO_DIR / "loops")
    except loops.UnknownLoop as e:
        return jsonify(error=str(e)), 404
    except loops.LoopError as e:
        return jsonify(error=str(e)), 400
    except Exception as e:  # model or API failure
        app.logger.exception("transition failed")
        return jsonify(error=f"generation failed: {e}"), 502
    body = {"transition": t.to_json(lambda p: url_for("media", filename=_rel(p))), "loop": _loop_body(t.new_loop)}
    app.logger.info("transition %s -> %s: %s", t.from_id, t.new_loop.id, body["transition"])
    return jsonify(body)


TAKES_DIR = AUDIO_DIR / "takes"
MAX_TAKE_BYTES = 64 * 1024 * 1024  # 5 min of mono 16-bit audio at 48 kHz is about 29 MB
MAX_TAKE_SECONDS = 10 * 60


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


# The take while it is played (services/improv/live_take.py): /session streams the mic here, and the server separates
# and transcribes it as it comes in, so the analysis after Finish only has the last seconds left to do.
@app.post("/api/live-takes")
def create_live_take():
    """Start a take. JSON: sample_rate, instrument. Stem separation follows the site menu (as the analysis does)."""
    from services.improv import live_take

    data = request.get_json(silent=True) or {}
    rate = int(data.get("sample_rate") or 0)
    if not 8000 <= rate <= 192000:
        return jsonify(error="sample_rate must be 8000-192000"), 400
    settings = analysis_settings()
    take = live_take.create(rate, data.get("instrument") or None, separate=settings["stems"]["on"],
                            transcribe=settings["transcription"]["on"])
    return jsonify(id=take.id), 201


@app.post("/api/live-takes/<take_id>/audio")
def push_live_take(take_id):
    """The next chunk of the take: mono 16-bit little-endian samples; ?seq= its number (0, 1, 2, ...)."""
    from services.improv import live_take

    take = live_take.get(take_id)
    if take is None:
        abort(404)
    if (take.length + len(request.get_data()) // 2) / take.sr > MAX_TAKE_SECONDS:
        return jsonify(error="the recording is too long"), 413
    if not take.push(np.frombuffer(request.get_data(), dtype="<i2"), request.args.get("seq", -1, type=int)):
        return jsonify(error=f"expected chunk {take.next_seq}"), 409
    return jsonify(seconds=round(take.length / take.sr, 3), processed=round(take.done / take.sr, 3))


@app.post("/api/live-takes/<take_id>/finish")
def finish_live_take(take_id):
    """Finish: the take as a WAV in audio/takes/; returns its URL (as POST /api/takes does)."""
    from services.improv import live_take

    take = live_take.get(take_id)
    if take is None:
        abort(404)
    if not take.length:
        return jsonify(error="nothing was recorded"), 400
    path = take.finish(TAKES_DIR)
    return jsonify(url=url_for("media", filename=f"takes/{Path(path).name}"), live=take.id), 201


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
    return jsonify(error=f"analysis dependencies missing ({e}); python -m pip install -r requirements.txt"), 503


def _live_field():
    """The take as processed while it was played (form field `live`: the id from POST /api/live-takes), if any."""
    from services.improv import live_take

    return live_take.get(request.form.get("live"))


def _calls_of(name):
    """Call and response: the machine's calls in the backing loop ([start, end] s, from its loop.json) and the loop's
    length, so the analysis can leave them out. ([], None) for anything else."""
    path = safe_join(str(AUDIO_DIR), name) if name else None
    meta = Path(path).with_name("loop.json") if path else None
    if not meta or not meta.is_file() or not Path(path).is_file():
        return [], None
    try:
        import soundfile as sf

        calls = [(c["start"], c["end"]) for c in json.loads(meta.read_text()).get("calls", [])]
        return calls, (sf.info(path).duration if calls else None)
    except (ValueError, KeyError, OSError):
        return [], None


def _backing_field(saved=None):
    """Load chords and beats for the saved backing or the audio file supplied in the backing field."""
    name = request.form.get("backing")
    if saved is not None:
        path = SAVED_DIR / saved["id"] / saved["analysis_audio"]
    else:
        path = safe_join(str(AUDIO_DIR), name) if name else None
    if not path or not Path(path).is_file():
        return None
    try:
        settings = analysis_settings()
        chords_on, beats_on = settings["chords"]["on"], settings["beats"]["on"]
        stored = saved["analysis"] if saved is not None else {}
        path = str(path)
        beat_info = None
        if beats_on:
            ranges = _analysis_ranges(saved)[1] if saved is not None else ()
            beat_info = stored.get("beats") or harmony.beats(path, ranges)
        return sessions.backing_with_chords(path, stored.get("chords") if chords_on else None,
                                            madmom_chords=chords_on, beat_info=beat_info)
    except Exception:
        app.logger.exception("couldn't analyse the backing track %s", name)
        return None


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

    saved_id = request.form.get("saved")
    saved = _saved_or_404(saved_id) if saved_id else None
    if saved is not None:
        calls = [(c["start"], c["end"]) for c in saved.get("call_regions", [])]
        loop_length = saved["seconds"] if calls else None
    else:
        calls, loop_length = _calls_of(request.form.get("backing"))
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
            backing=_backing_field(saved),
            separate=analysis_settings()["stems"]["on"],
            transcribe=analysis_settings()["transcription"]["on"],
            calls=calls,
            loop_length=loop_length,
            live=_live_field(),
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
