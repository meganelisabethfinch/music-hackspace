# music-hackspace

Flask app with three pages (`/start`, `/session`, `/complete`) and a Python backend for generating audio with Stable Audio, either through the Stability AI API or with a local copy of [stable-audio-3](https://github.com/Stability-AI/stable-audio-3).

## Setup

Create the conda env, tell it where your stable-audio-3 repo is, and install everything:

```bash
conda create -n musichackspace python=3.10 -y    # stable-audio-3 needs Python >= 3.10
conda activate musichackspace
conda env config vars set STABLE_AUDIO_PATH=/path/to/stable-audio-3   # your stable-audio-3 checkout
conda activate musichackspace                    # re-activate so the variable takes effect
pip install -r requirements.txt                  # app deps + stable-audio-3 (editable) from STABLE_AUDIO_PATH
```

`STABLE_AUDIO_PATH` is now saved on the env: it's set every time you `conda activate musichackspace`.
To change it later, re-run the `conda env config vars set` line, re-activate, and `pip install -r requirements.txt` again.
(You can also override it for the app only by setting `STABLE_AUDIO_PATH` in `.env`.)

Then configure and run:

```bash
cp .env.example .env    # choose the backend; add STABILITY_API_KEY if using the api backend
python app.py
```

Open http://localhost:5000 (it redirects to `/start`).

### Model weights

The local backend doesn't download anything if the weights are already in your Hugging Face cache
(`~/.cache/huggingface/hub`, e.g. from running stable-audio-3 before). `.env.example` sets
`HF_HUB_OFFLINE=1` so it only ever uses the cached copy. If you don't have the weights yet, set
`HF_HUB_OFFLINE=0` for the first run to let it download them.

## Start page

The `/start` page is a React app in `start-page/`, compiled to a single file in `templates/start.html` (generated, do not edit by hand). To regenerate it after changing `start-page/src`:

```bash
cd start-page && npm install && npm run build
```

Restart Flask afterwards, as it caches templates when not in debug mode.

## Backends

Set `STABLE_AUDIO_BACKEND` in `.env`:

| Backend | Needs | Notes |
|---|---|---|
| `api` | `STABILITY_API_KEY` | Stability AI hosted API, returns mp3 |
| `local` | `STABLE_AUDIO_PATH` + `pip install -r requirements.txt` | Runs on this machine, returns wav. `STABLE_AUDIO_LOCAL_MODEL` picks the model (`small-music`/`small-sfx` work on a Mac; `medium` needs a CUDA GPU). The model loads on the first request (~20s) and stays in memory, so later requests take a few seconds. |

## Structure

```
app.py                    # routes: pages + POST /api/generate
services/stable_audio.py  # Stable Audio wrapper (api + local backends)
templates/                # base.html + start/session/complete
static/style.css
```

## API

`POST /api/generate` with JSON `{"prompt": "...", "duration": 10, "backend": "local"}` (`backend` is optional and overrides `.env`) → `{"url": "/static/audio/<file>.wav"}`
