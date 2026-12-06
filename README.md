# music-hackspace

Flask app with three pages (`/start`, `/session`, `/complete`) and a Python backend for generating audio with Stable Audio, either through the Stability AI API or with a local copy of [stable-audio-3](https://github.com/Stability-AI/stable-audio-3).

## Setup

The app generates backing tracks with Stable Audio, using either backend (or both):

| Backend | Runs | Needs | Notes |
|---|---|---|---|
| `api` | on Stability AI's servers | an API key (paid per generation) | up to 190 s per track; no GPU or model download |
| `local` | on this machine | a [stable-audio-3](https://github.com/Stability-AI/stable-audio-3) checkout and its model weights | `small-music` / `small-sfx` run on a Mac or CPU (up to 120 s); `medium` needs a CUDA GPU (up to 380 s) |

### 1. Create the environment

Use `python -m pip` rather than `pip` throughout: it always installs into the active environment, even if
another `pip` (e.g. Homebrew's) comes first on your `PATH`.

```bash
conda create -n musichackspace python=3.10 -y    # stable-audio-3 needs Python >= 3.10
conda activate musichackspace
cp .env.example .env                             # settings for both backends live here
```

### 2a. API backend

The last line of `requirements.txt` installs stable-audio-3 for the local backend. You don't need it, so
delete or comment it out (`# -e ${STABLE_AUDIO_PATH}`), then:

```bash
python -m pip install -r requirements.txt
```

In `.env`, set:

```bash
STABLE_AUDIO_BACKEND=api
STABILITY_API_KEY=sk-...    # from https://platform.stability.ai/account/keys
```

### 2b. Local backend

Point the env at your stable-audio-3 checkout, then install the app plus stable-audio-3 (the last line of
`requirements.txt` installs it from `STABLE_AUDIO_PATH`):

```bash
conda env config vars set STABLE_AUDIO_PATH=/path/to/stable-audio-3
conda activate musichackspace                    # re-activate so the variable takes effect
python -m pip install -r requirements.txt
```

In `.env`, set:

```bash
STABLE_AUDIO_BACKEND=local
STABLE_AUDIO_LOCAL_MODEL=small-music    # or small-sfx; medium needs a CUDA GPU
```

- **Where the path is stored:** `STABLE_AUDIO_PATH` is saved on the conda env, so it's set on every
  `conda activate musichackspace`. To change it, re-run the `conda env config vars set` line,
  re-activate, and `python -m pip install -r requirements.txt` again. You can also set `STABLE_AUDIO_PATH`
  in `.env` to override it for the app only.
- **Model weights:** nothing is downloaded if the weights are already in your Hugging Face cache
  (`~/.cache/huggingface/hub`, e.g. from running stable-audio-3 before). `.env.example` sets
  `HF_HUB_OFFLINE=1`, so the app only ever uses the cached copy. If you don't have the weights yet,
  set `HF_HUB_OFFLINE=0` for the first run to let it download them.
- **Speed:** the model starts loading in the background when `/start` is opened (only if the local model is used: `STABLE_AUDIO_BACKEND=local`, or `auto` with stable-audio-3 installed; never with `api`), so it is usually ready by the time the session asks for a loop; otherwise it loads on the first request (~20 s). It stays in memory, so later requests take
  a few seconds.

### Both backends

Do 2b (it installs everything 2a does), and add `STABILITY_API_KEY` to `.env`. `STABLE_AUDIO_BACKEND`
sets the default; a single request can use the other with `"backend": "api"` or `"backend": "local"`
(see [API](#api)).

### Key and chord estimation (optional)

`requirements.txt` installs [madmom](https://github.com/CPJKU/madmom) (chords with their boundaries, and
the key) and [Essentia](https://essentia.upf.edu) (the key, used if madmom is missing). `/session` uses them
to show the backing track's key and its chords on the timeline. Both are optional: if one doesn't install,
remove its line from `requirements.txt`, and the app skips what it provides rather than failing.

- madmom is installed from GitHub, as its PyPI release doesn't build on Python 3.10+. To use your own
  clone instead, fetch its models and install it in editable mode:
  `git -C /path/to/madmom submodule update --init`, then `python -m pip install -e /path/to/madmom`.
- `GET /api/harmony/<file>` returns `{key, chords: [{start, end, label}], section_keys, available}`. With
  `?sections=0-12,16-28,...` (seconds) it also estimates a key for each of those ranges on its own
  (`section_keys`, one per range); `/session` sends each section without its transition.
- `GET /api/beats/<file>` (madmom only; `null` without it) returns `{beats: [{time, beat}], sections: [{start, end,
  beats_per_bar, bpm}]}`, beat 1 being a bar line. With `?sections=...` the beats are decoded separately per range,
  so each section gets its own time signature (3/4 or 4/4) and tempo. `/session` draws them on the timeline. The first request
  for a track takes a few seconds (about 10 s more while madmom loads its models); the result is cached.

### 3. Run

```bash
python app.py
```

Open http://localhost:5001 (it redirects to `/start`). Set `PORT` in `.env` to use another port; avoid
5000 on macOS, where the AirPlay Receiver answers with 403.

## Start and complete pages

The `/start` and `/complete` pages are React apps in `start-page/` (`src/` and `src/complete/`), each compiled to a single file: `templates/start.html` and `templates/complete.html` (generated, do not edit by hand). `npm run dev` serves both, `/complete.html` with example settings. To regenerate both after changing `start-page/src`:

```bash
cd start-page && npm install && npm run build
```

Restart Flask afterwards, as it caches templates when not in debug mode.

The build also copies `start-page/public/static/start/` (pad photos, `artists.json`, credits page) to `static/start/`. `artists.json` is generated by `start-page/scripts/export_artists.py` from the wsim-tools tag parquet, the curated tags and (optional 4th argument) the artist_embeddings parquet, which sets the order: curated first, then by WASABI popularity, and search ranks by that order (WASABI data, CC BY-NC-SA, non-commercial). Photo credits live in `start-page/CREDITS.md`; regenerate them with `node scripts/gen-credits.mjs`.

## Structure

```
app.py                    # routes: pages + POST /api/generate + POST /api/analyse
services/stable_audio.py  # Stable Audio wrapper (api + local backends)
services/harmony.py       # key and chords of a backing track (madmom / essentia, both optional)
services/improv/          # player analysis: recording -> style -> who to jam with (docs/player-analysis.md)
tests/                    # pytest tests/test_analysis.py
services/loops/           # POST /api/loops: backing loop + call-and-response layer
tests/loops/              # python -m pytest tests (fake backend, no model needed)
scripts/bench_loops.py    # timings + checks for /api/loops with the real backend
templates/                # base.html + session; start and complete are generated from start-page/
start-page/               # React source of /start and /complete (npm run build)
static/style.css
```

## API

`POST /api/generate` with JSON `{"prompt": "...", "duration": 10, "backend": "local"}` (`backend` is optional and overrides `.env`) → `{"file": "gen-<hash>.wav", "url": "/media/gen-<hash>.wav", "audioUrl": ..., "waveformUrl": ...}`

Tracks are saved in `audio/` (git-ignored). `duration` is capped to what the backend can make (api 190 s, `small-music` 120 s, `medium` 380 s). The filename comes from the prompt and length, so the same request again reuses the saved file instead of generating (and paying) again.

### `POST /api/loops`

One seamless backing loop from the start page's settings (the same fields as `sessionParams()` in `start-page/src/lib/jam.ts`). With more than one **section**, the loop is made of several **sections**, each a different steady groove, joined by inpainted transitions (see below). In call mode the loop also has **calls**: the player's own instrument plays a phrase, then the band plays on alone for the same length while the player answers. Several different calls take turns, then the loop repeats.

```json
{"instrument": "guitar", "artists": "Ed Sheeran", "genres": "Pop",
 "key": "E major", "tempo": 100, "mode": "call", "bars": 2, "sections": 2, "section_bars": 16, "seed": 7,
 "backend": "auto"}
```

- `mode`: `play` (8-bar backing only) or `call`. `bars` (call mode): trading 1, 2 or 4 bars, default 2.
- Loop length in call mode = 2 × `bars` × variations (1s → 4 calls, 2s → 2, 4s → 2), fewer calls if a section is
  shorter: 4-bar trading in an 8-bar section is one exchange (4 bars call, 4 bars you), so one call.
- `sections` (1–4) of `section_bars` bars each (rounded up to whole loops: in call mode, whole exchanges of
  call and reply); the whole track then repeats. The start page lets the player set any two of tempo, length and sections and
  works out the third (length = sections × section bars × 4 beats × 60 / tempo), so it always sends a tempo.
  Older links' `transitions` (a new section every N bars) and `length` (minutes) still work.
- `key` is optional: without it a key is picked at random from the seed (the same seed, the same key) and added to
  the prompt; the calls and the checks use it too. The tempo is always in the prompt (added if missing).
- The prompt is written by the server from these settings, in one place: `backing_prompt` in
  `services/loops/prompts.py` (the band each genre brings, the soloist, artist tags, "one steady groove throughout",
  "no lead melody, no <instrument>" (none of the player's instrument in the backing at all), tempo, key). The start page shows it beforehand via `POST /api/prompt`
  (same fields; returns `prompt`, `band` and `key`) and sends a `seed`, so a randomly picked key is the same one.
  Live sections are written the same way. A `prompt` field still overrides it (made loop-safe), for testing.
- A live transition is inpainted with the new section's own prompt, like the transitions between a track's
  sections; if the new section brings something new (genres, else band parts, else artist tags), "one steady groove
  throughout" becomes "smooth gradual transition, bringing in <it> early", with stronger guidance, only there.
- 400 for bad input (key, tempo outside 40–240, bars not 1/2/4, loop over 110 s); 502 if generation fails.
- Files are written to `audio/loops/<id>/` (gitignored).

Response (trimmed):

```json
{"id": "3f2a9c1b7e44", "backend": "local", "seed": 7, "bpm": 100, "key": "E major", "bars": 8, "seconds": 19.2,
 "bar_seconds": 2.4, "instrument": "guitar", "trading_bars": 2,
 "backing_url": "/media/loops/3f2a9c1b7e44/backing.wav",
 "call_url": "/media/loops/3f2a9c1b7e44/call.wav",
 "mix_url": "/media/loops/3f2a9c1b7e44/mix.wav",
 "call_regions": [{"start": 0.0, "end": 4.8, "bars": [1, 2], "variation": 0},
                  {"start": 9.6, "end": 14.4, "bars": [5, 6], "variation": 1}],
 "gap_regions": [{"start": 4.8, "end": 9.6, "bars": [3, 4]}, {"start": 14.4, "end": 19.2, "bars": [7, 8]}],
 "loop_bars": 8, "section_bars": 8,
 "section_regions": [{"start": 0.0, "end": 19.2, "bars": [1, 8], "variation": 0}], "transition_regions": [],
 "prompts": {"backing": "...", "call": "TrackType: Instrument, a warm expressive solo electric guitar track in a pop style, playing a catchy melodic lead line with clear single notes and light chords, steady rhythm, live-recorded in a studio, 100 BPM, E major"},
 "check": {"bpm_found": 100.0, "bpm_ok": true, "key_found": "E major", "key_ok": true, "key_fit": 0.80, "tail_ok": true,
           "backing_attempts": 1, "call_key_fits": [0.89, 0.91], "calls_in_key": true, "calls_clean": true, "call_attempts": 1},
 "file": "loops/3f2a9c1b7e44/backing.wav", "audioUrl": "/media/loops/3f2a9c1b7e44/mix.wav", "waveformUrl": "...",
 "warnings": [], "timings": {"load": 0.0, "backing": 4.0, "call": 6.8, "checks": 0.03, "save": 0.03}}
```

How it is made (`services/loops/generate.py`):

1. **Backing**: text-to-audio from the start page's prompt, 2 bars longer than the loop and cut (the model writes an ending near the length it is given). Regenerated (new seed, up to 3 tries) if its key is wrong or its last bar still fades out.
2. **Calls** (same on the local model and the API, text-to-audio only): the player's instrument is generated **alone**, as one solo take as long as the loop, in the loop's key and tempo, with the Stable Audio 3 stem prompt format (`TrackType: Instrument, a warm expressive solo <instrument> track in a <genre> style, playing a catchy melodic lead line ..., <bpm> BPM, <key>`). The call bars are cut out of that take and laid over the **untouched** backing, so every call is a different stretch of the take and the backing is exact in every bar. The backing is made without the player's instrument (`no <instrument>` in its prompt), so the calls are the only place it plays. The take does not hear the backing: it matches its key and tempo, not its chords.
   A cut is moved onto a note boundary (`services/loops/notes.py`): a call comes in on a note start, or waits for the next one if a note is already sounding (at most half the call), and ends before a note that would be chopped off; each cut goes at the quietest point just before a note's start. A call is checked on its own (in key, not for drums; loud enough; clean cuts) and one that fails is taken from a new solo take (new seed), up to 4 takes. Calls start up to about 0.16 s before their bar line when a note starts just before it, so the attack is kept.
3. **Sections** (with `sections` over 1): steps 1–2 are done once per section, each with its own seed, and each
   section's loop is repeated to the section's length. Then the last 2 bars of every section are **inpainted** into a
   transition: the model gets a window of 4 bars before, the transition, and 4 bars of the next section after, and
   regenerates only the transition. The last section's transition leads into the first, so the whole track loops
   seamlessly. One inpaint request per transition (the window keeps it well within the model's length limit, and the
   API takes one region per request). In the transitions the player hears the band only, so a call there is dropped.
   `bars`, `seconds` and the regions cover the whole track; warnings say which section they are about.
4. **Checks** (`services/loops/checks.py`): tempo, `check_key` (detected key and key fit: the share of pitch energy on the scale's notes, usable on any audio), loop-end fade. Failing ones add `warnings`.

`STABLE_AUDIO_BACKEND=auto` (default) uses the local model if it loads, otherwise the API, with a warning.

`POST /api/analyse` (multipart: `audio` file + start-page settings `root`, `mode`, `tempo`, `artists`, `genres`, `instrument`, plus an optional `hero`) → the player's style, three matches to jam with (mirror, stretch, foil) and the path of jams to their hero. Needs the analysis packages in `requirements.txt`, the WASABI data (`bash scripts/setup_analysis_data.sh`) and the CLAP model, fetched beforehand (`bash scripts/download_clap_model.sh`; the app never downloads it); see [docs/player-analysis.md](docs/player-analysis.md). The first analysis after the server starts spends ~45 s loading models and data, so `/session` (and `/complete`) start loading them in the background; by the time the player presses Finish an analysis takes ~1.5 s.

## Session page

`/session` gets its backing track in one of three ways:

- From START (the query has `mode=play|call`): shows "Generating your loop…", posts the settings to `/api/loops`, then plays the mix on repeat with the call / "you" regions on the timeline. The chord metrics use the backing stem.
- `/session?prompt=...&duration=...` without `mode`: shows "Generating…", calls `/api/generate`, then plays one full-length track.
- For testing without generating: `/session?file=<name>` plays any file you put in `audio/` (wav, flac or ogg).

The **Finish** button goes to `/complete` with the same settings (`/complete?file=...&key=...&tempo=...`).

## My sessions

`/session` has a **Save** button: it keeps the session's backing track in `/my-sessions` (linked from the top bar),
to open again later. Saved: a copy of the audio, the track's structure (sections, transitions, call and "you"
regions, whether it loops), its analysis as it was (key, per-section keys, chords, beats; whatever was on in the
menu) and the START settings. Never the microphone: the page doesn't record it. Each is a folder
`audio/saved/<id>/` (gitignored) with `session.json`. A saved session opens at `/session?saved=<id>` and uses its saved
analysis (chords or beats that were off when it was saved are found then, and saved too).

API: `POST /api/sessions` `{track, settings}` → `{id, title, url}`; `DELETE /api/sessions/<id>`;
`GET /api/sessions/<id>/harmony` and `/beats` (as `/api/harmony` and `/api/beats`).

## Complete page

`/complete` sums up the session: the summary across the top (how you played, per metric), who you sounded like
(left) and players to jam with next (right). Its settings line and its Play again / New session buttons are real;
**every result on it is a placeholder for now**, marked "Sample data" on the page. The sample values live in one
file, `start-page/src/complete/placeholder.ts`, in the shapes the real data will have:

| On the page | Placeholder | Real source, once connected |
|---|---|---|
| How you played | `PLACEHOLDER_SUMMARY` | the session's metrics (`services/metrics`; `/session` does not send them for now) |
| You sounded most like | `PLACEHOLDER_SOUNDS_LIKE` | `you_sound_like` from `POST /api/analyse` |
| Players like you | `PLACEHOLDER_MATCHES`, `PLACEHOLDER_PERSONAS` | `matches` (mirror, stretch, foil) from `POST /api/analyse`; the players are invented until there is a player database |
