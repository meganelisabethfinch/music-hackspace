import os

from dotenv import load_dotenv

load_dotenv()  # before other imports, so e.g. HF_HUB_OFFLINE applies when huggingface_hub loads

from flask import Flask, jsonify, redirect, render_template, request, url_for  # noqa: E402

from services import stable_audio  # noqa: E402

app = Flask(__name__)


# ---------- Pages ----------

@app.route("/")
def index():
    return redirect(url_for("start"))


@app.route("/start")
def start():
    return render_template("start.html")


@app.route("/session")
def session_page():
    return render_template("session.html")


@app.route("/complete")
def complete():
    return render_template("complete.html")


# ---------- API ----------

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


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1", port=5000)
