# Player analysis: who should you jam with next?

`POST /api/analyse` listens to a player's recording, describes their style, and recommends three matches:

| Match | What it is |
|---|---|
| **mirror** | the closest match to how you play |
| **stretch** | close in style but with a different chord vocabulary: someone who complements you |
| **foil** | the opposite corner of the genre you chose: a challenge |

It also draws **the path to your hero**: an ordered list of jams that leads from how you play today to the
artist you look up to, with what to pick up at each stop (see [The path to your hero](#the-path-to-your-hero)).

Today the matches are real artists from QMUL's WASABI similarity data (36,839 artists). They stand in for the
real product, a database of players near you, who would be placed in the same space from their own recordings.
This feature only recommends. It does not generate audio.

## Setup

Its packages are in `requirements.txt` (the rest of the app still runs if they fail to install). The data and the
model are fetched once, before starting the app:

```bash
python -m pip install -r requirements.txt  # includes torch, Basic Pitch, transformers (CLAP), sentence-transformers
bash scripts/setup_analysis_data.sh        # WASABI data (~350 MB) into wasabi/ (skipped if already there)
bash scripts/download_clap_model.sh        # CLAP model (~600 MB) into the Hugging Face cache
bash scripts/download_demucs_model.sh      # optional: Demucs htdemucs_6s (~105 MB), for stem separation
bash scripts/download_muscriptor_model.sh  # optional: MuScriptor (~400 MB; accept its license on Hugging Face and log in first)
pytest tests/test_analysis.py
```

- `tests/test_analysis.py` includes contract tests that read the start page's source (`start-page/src/lib/jam.ts`):
  if it changes what it sends (instrument ids, the `key` format, the genre list), they fail with what to update here.
- `wasabi/` is git-ignored. Set `WASABI_DIR` to keep the data somewhere else, and `WSIM_DIR` if wsim-tools is in its
  own folder. The similarity graphs can be `WasabiDataset/similarity` or the `wasabi-similarity-graphs-v1.0` release.
- The app never downloads the CLAP model: it loads it from the cache only (and `/api/analyse` answers `503` saying
  to run `scripts/download_clap_model.sh` if it isn't there).
- Tested with Python 3.10 (the team's conda env) on an Apple Silicon Mac.

Without the extra dependencies or data, `/api/analyse` answers `503` with the setup command to run.

## Request

`multipart/form-data`, with the settings the start page already collects:

| Field | Required | Example | Notes |
|---|---|---|---|
| `audio` | yes | `take.wav` | WAV or MP3. Browser `MediaRecorder` WebM needs `ffmpeg` installed, so encode WAV in the browser if possible |
| `key` | no | `D minor` | Root and scale, as the start page sends it. When given, it wins over `root` and `mode`, so the start page's `mode=play` or `mode=call` (the session mode) is ignored |
| `root` | no | `D` | `C`, `Db`, `D`, ... `B` (sharps or flats). Default `C` |
| `mode` | no | `minor` | `major`, `minor`, `dorian`, `mixolydian`, `minor_pentatonic`, `major_pentatonic`, `blues`. Default `major` |
| `tempo` | no | `100` | BPM of the backing. Default 100 |
| `artists` | no | `["Miles Davis"]` | Artists the player chose to practise. JSON list, comma-separated, or repeated fields. Their genres become context |
| `genres` | no | `["Jazz"]` | Genres the player chose. Same formats |
| `instrument` | no | `sax` | The start page's instrument id (`guitar`, `piano`, `bass`, `drums`, `sax`, `trumpet`, `voice`, `violin`, `flute`). A small hint added to the sound tags |
| `grid_start` | no | `0.42` | Time (s) of the backing's first beat in the recording, if recorded over our backing. Enables the "behind / ahead of the beat" feature; otherwise the beat is estimated |
| `latency` | no | `0.03` | Input latency (s) to subtract, measured once with a clap test |
| `hero` | no | `Miles Davis` | The artist the player wants to sound like. Default: the first of `artists`. No hero, no `journey` |
| `backing` | no | `loops/ab12/backing.wav` | The backing track in `audio/` the take was played over (`/session`'s `?file=`): its chords and beats give the beat grid and the chord metrics in `metrics` |
| `live` | no | `9f2c…` (32 hex) | The take as processed while it was played (below); used if it is this take with these settings |
| `debug` | no | `1` | Adds `debug` to the response: the transcribed notes, onsets and beats, e.g. to draw a piano roll |

```bash
curl -F audio=@take.wav -F root=D -F mode=dorian -F tempo=100 \
     -F 'artists=["Miles Davis"]' -F instrument=Guitar http://localhost:5001/api/analyse
```

From the browser:

```js
// On /session, the start page's settings are in the URL (key, tempo, artists, genres, instrument, ...):
// forward them as they are; fields the analysis does not use are ignored.
const form = new FormData();
form.append("audio", wavBlob, "take.wav");
for (const [k, v] of new URLSearchParams(location.search)) form.append(k, v);
const result = await (await fetch("/api/analyse", { method: "POST", body: form })).json();
```

## Response

`200` with JSON. A real response for a jazz guitar take in D Dorian, practising Miles Davis (lists shortened):

```json
{
  "matches": {
    "mirror":  {"name": "Agathe & Fine", "score": 0.917, "why": "closest artist to your playing",
                "tags": ["singer-songwriter", "alternative", "experimental", "folk", "folk-rock", "americana"]},
    "stretch": {"name": "José James", "score": 0.877, "why": "close in style, different chord vocabulary",
                "tags": ["soul", "nu jazz", "chill", "vocal jazz", "jazzy soul", "nu soul"]},
    "foil":    {"name": "Teddy Pendergrass", "score": 0.343, "why": "same genre (jazz), opposite corner",
                "tags": ["r&b", "soul music", "soul", "funk", "70s", "quiet storm"]}
  },
  "you_sound_like": [
    {"name": "Agathe & Fine", "score": 0.917, "tags": ["singer-songwriter", "..."]},
    {"name": "Bobby McFerrin", "score": 0.885, "tags": ["vocal", "a cappella", "vocal jazz", "..."]},
    {"name": "Al Di Meola", "score": 0.883, "tags": ["jazz fusion", "world music", "guitar hero", "..."]}
  ],
  "your_style": {
    "tags": [
      {"tag": "blues", "weight": 0.56, "source": "notes"},
      {"tag": "guitar", "weight": 0.3, "source": "instrument"},
      {"tag": "electric guitar", "weight": 0.25, "source": "sound"},
      {"tag": "mellow", "weight": 0.19, "source": "sound"}
    ],
    "features": {"n_notes": 49, "density": 4.421, "space": 0.064, "blue_share": 0.281, "outside_share": 0.136,
                 "median_interval": 3.0, "range": 20, "swing_ratio": 1.174, "syncopation": 0.111}
  },
  "settings": {"key": "D", "scale": "dorian", "tempo": 100.0, "beat_grid": "estimated",
               "genre_context": {"cool jazz": 1.0, "jazz": 1.0, "bebop": 0.8, "instrumental": 0.6}},
  "notes": []
}
```

- `metrics`: how the take was played, on the lead's notes over the whole take: the metrics most linked to judged
  quality in METRICS.md (`services/improv/quality.py`): `swing`, `guide_voice_leading`, `chord_tones_spread`,
  `chord_fit`, `note_density`. Each is `null` when the take has too little to measure it; the chord metrics need
  `backing` (chords from madmom when installed). `/complete` shows them as its tiles (`app.py SESSION_METRICS`).
- `playback`: what `/complete`'s player draws under the tiles (it plays the take with the backing looped under it):
  `notes` = the lead's notes as `[start, end, pitch, fits]` in take time (`fits`: on the scale of the chord under
  its start; `null` with no chord there), `chords` = the backing's chords as `[start, end, name]` over one pass of
  it, `length` = the backing's length (s), or `null` with no `backing`; `skipped` = the calls of call and response
  as `[start, end]` in take time (transcribed, but their notes are left out of the analysis; shaded on the roll).
  The player plays the take as recorded, with the backing (a mixer between the two), or the transcription on a
  synth.
- `score`: cosine similarity to the player (1 = identical style). A foil scores low by design.
- `tags` on a match: that artist's WASABI style tags, for showing why they fit.
- `your_style.tags[].source`: `notes` (what was played), `sound` (CLAP: timbre and mood) or `instrument`.
- `notes`: warnings for the UI or logs, such as an artist not found in WASABI.
- `journey` and `map`: only when there is a hero. See below.
- `debug`: only with `debug=1`.

Errors: `400` no audio, `422` bad settings or too few notes ("play a little longer"), `503` dependencies or data missing.

## How it works

**While it is played** (`live_take.py`): `/session` captures the mic as raw audio (`capture-worklet.js`) and streams
it to `POST /api/live-takes` (JSON `sample_rate`, `instrument`), then `/api/live-takes/<id>/audio?seq=n` (16-bit mono
PCM, every 5 s). The server separates and transcribes it 10 s at a time (whole MuScriptor chunks; Demucs gets 2 s of
context either side), so by Finish only the last seconds are left. Finish calls `/api/live-takes/<id>/finish`, which
writes the take (exactly the audio processed) to `audio/takes/` and returns its URL; `/complete` passes `live=<id>` to
`/api/analyse`. If streaming fails, Finish builds the WAV in the browser and saves it with `POST /api/takes`, and the
analysis does everything after Finish. `transcription.while_playing` says which happened.

0. **Preparing the take** (`prepare.py`): with **Stem separation** on in the site menu (the default), Demucs
   (`htdemucs_6s`, `stems.py`) keeps only the player's stem (guitar, piano, bass, drums, vocals; "other" for wind
   and strings), dropping the backing that leaks into the mic. In call and response, the whole take is transcribed (calls
   included, for context), then the notes that start in one of the machine's calls (from the loop's `loop.json`,
   repeated each pass) are left out, so only the player's answers are analysed. Demucs's model
   is loaded from the Hugging Face cache only (`bash scripts/download_demucs_model.sh`); without it the take is
   analysed as recorded and `notes` says so. `transcription.stem` says which stem was kept.
1. **Notes** (`services/improv/lead.py`): MuScriptor (`muscriptor-small`) transcribes every instrument it hears, each
   note labelled with an instrument group, and only the **lead instrument's** notes (the start page's instrument,
   e.g. guitar = acoustic, clean electric and distorted electric guitar) are kept. The backing leaking into the mic
   is dropped as other instruments, and the onsets are the lead's own note starts. If few notes are heard as the
   lead, the pitched part with the most notes is used (and `notes` says so). Without MuScriptor's model, Spotify's
   Basic Pitch (`notes.py`) transcribes the whole recording and the onsets come from the audio.
   `transcription` in the response says which: `{"model": "muscriptor-small", "lead": ["acoustic_guitar"],
   "lead_notes": 84, "other_notes": {"acoustic_piano": 40, "drums": 61}}` or `{"model": "basic-pitch"}`.
2. **Features to tags** (`features.py`): note density, space, blue notes, notes outside the scale, interval size,
   range, swing, syncopation and timing against the beat. Thresholds turn them into WASABI vocabulary tags
   (e.g. `virtuoso`, `blues`, `swing`, `laid back`). Swing and syncopation only count at moderate speeds,
   since fast runs fill every subdivision.
3. **Sound tags** (`sound.py`): CLAP (`laion/clap-htsat-unfused`) scores the recording against instrument, mood
   and genre words, at a lower weight than the note tags. CLAP hears 10 s at a time, so a longer take is heard as
   evenly spaced 10 s windows covering all of it, averaged: the same take always gives the same answer.
4. **Context**: the chosen genres, plus the top genres of the chosen artists, from their WASABI tags.
5. **Matching** (`matching.py`): the weighted tags place the player in the artist space with the wsim-tools
   encoder, as a new artist. Mirror is the nearest well-known artist. Stretch is close but outside the nearest
   artist's chord-profile neighbours. Foil comes from the within-genre dissimilarity graph, inside the chosen genre.

About 5,500 WASABI artists with sparse profiles share near-identical vectors and would match anything. They are
excluded, along with artists below average popularity.

## The path to your hero

`journey` is the route, `map` places it in 2D. Real output for the jazz sample (D Dorian, hero Miles Davis):

```json
"journey": {
  "hero": "Miles Davis", "via": "cultural similarity graph", "you_closeness_to_hero": 0.809,
  "steps": [
    {"name": "Agathe & Fine",   "progress": 0.116, "closeness_to_hero": 0.827, "is_hero": false,
     "learn": [{"tag": "singer-songwriter", "kind": "style"}, {"tag": "alternative", "kind": "style"}]},
    {"name": "Marvin Pontiac",  "progress": 0.473, "closeness_to_hero": 0.818, "is_hero": false,
     "learn": [{"tag": "free jazz", "kind": "style"}, {"tag": "amusing", "kind": "mood"}]},
    {"name": "Pharoah Sanders", "progress": 0.758, "closeness_to_hero": 0.861, "is_hero": false,
     "learn": [{"tag": "hard bop", "kind": "style"}, {"tag": "avant-garde", "kind": "style"}]},
    {"name": "Miles Davis",     "progress": 1.0,   "closeness_to_hero": 1.0,   "is_hero": true,
     "learn": [{"tag": "cool jazz", "kind": "style"}, {"tag": "chillout", "kind": "mood"}, {"tag": "bebop", "kind": "style"}]}
  ]
},
"map": {
  "axis": "x: from you (0) to your hero (1); y: the main other difference nearby",
  "points": [
    {"name": "you", "kind": "you", "x": 0.0, "y": 0.0},
    {"name": "Agathe & Fine", "kind": "stop", "x": 0.222, "y": 0.238},
    {"name": "Miles Davis", "kind": "hero", "x": 1.0, "y": 0.0},
    {"name": "José James", "kind": "stretch", "x": 0.214, "y": -0.07},
    {"name": "Della Reese", "kind": "foil", "x": 0.733, "y": 0.508},
    {"name": "Herb Jeffries", "kind": "background", "x": 0.81, "y": -0.31, "popularity": 1.9}
  ]
}
```

(`steps[].tags`, the stop's top WASABI tags, are left out above.)

- `steps`: the first stop is your mirror match (the artist closest to your playing), the last is the hero. Each consecutive pair is a
  real neighbour pair in WASABI's cultural similarity graph (36,839 artists, 20 neighbours each). The route is a
  shortest path where each step costs how different the two artists are, plus a small penalty per step, so you get
  a few clear steps instead of many tiny ones. Long routes are thinned to at most 6 steps. If the graph has no
  route, the stops are taken along the straight line in artist space and `via` says so.
- `learn`: what that stop adds compared with the previous one (or with your own tags, for the first stop): up to 3
  of its style, sound, mood or rhythm tags. `kind` is one of `style`, `sound`, `mood`, `rhythm`.
- `progress`: share of the whole distance covered once you reach that stop (0 to 1, always increasing).
- `closeness_to_hero`: cosine similarity of that stop to the hero. It does not have to rise at every step: the
  route follows real connections, not a straight line.
- `map.points`: `you` is always at (0, 0) and the hero at (1, 0). `kind` is `you`, `stop`, `hero`, `mirror`,
  `stretch`, `foil` (a match that is also a stop is shown as a stop) or `background` (popular neighbours of the
  route, for context, with `popularity` as a z-score).

In the product, each stop would be a real player near you with that style, with a button to ask them to jam.
That part is front end only: until there is a real player database, the UI can give each stop a clearly
simulated persona (a name and a distance) and a drafted jam request built from the response (instrument, key,
tempo, and the stop's `learn` tags). Contact details would be shared only once both players accept.

## Performance

The first request loads the models and WASABI data (about 15 to 30 s). Later requests take under a second
(0.3 to 0.7 s for a 12 s take on an M-series Mac).
Call `services.improv.warm_up()` at startup to pay that cost before the first player.

## Known limits

- Thresholds are first guesses. Tune them on real recordings.
- Short takes (2 bars) give few notes. Analysing several answers together is more reliable.
- Without `grid_start` the beat is estimated from the take, so swing and timing are rough.
- WASABI tags are messy around collaborations: Lee Konitz and Kai Winding share Miles Davis's tag prompt.
- Coverage follows WASABI and Last.fm: popular Western music is well covered, some scenes barely appear.
- The path uses cultural similarity (who fans connect), so a stop can be a style detour (Agathe & Fine on the way
  to Miles Davis) that a teacher would not choose.
- WASABI data and models are CC BY-NC-SA 4.0: fine for the hackathon, not for commercial use.
