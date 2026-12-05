"""Benchmark POST /api/loops through the Flask test client with the real backend.

    python scripts/bench_loops.py [--copy-to DIR] [--backend auto|local|api] [--only play,1,2,4]

Runs Ed Sheeran + Pop, guitar, E major, 100 BPM: trading 1s, 2s, 4s and one play-mode loop.
Prints per-step timings and checks; with --copy-to, copies each mix.wav there for listening.
"""
import argparse
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as app_module  # noqa: E402

BASE = {"prompt": "", "instrument": "guitar", "artists": "Ed Sheeran", "genres": "Pop", "key": "E major",
        "tempo": 100, "seed": 7}
CASES = {"1": {"mode": "call", "bars": 1}, "2": {"mode": "call", "bars": 2}, "4": {"mode": "call", "bars": 4},
         "play": {"mode": "play"}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--copy-to", type=Path)
    ap.add_argument("--backend")
    ap.add_argument("--only", default="play,1,2,4")
    args = ap.parse_args()

    client = app_module.app.test_client()
    rows = []
    for name in args.only.split(","):
        body = {**BASE, **CASES[name]}
        if args.backend:
            body["backend"] = args.backend
        t = time.perf_counter()
        r = client.post("/api/loops", json=body)
        wall = time.perf_counter() - t
        data = r.get_json()
        if r.status_code != 200:
            print(f"{name}: HTTP {r.status_code} {data}")
            continue
        rows.append((name, data, wall))
        if args.copy_to:
            args.copy_to.mkdir(parents=True, exist_ok=True)
            label = "play" if name == "play" else f"trade{name}s"
            for stem in ("mix", "call", "backing"):
                url = data.get(f"{stem}_url")
                if url:
                    src = app_module.AUDIO_DIR / url.split("/media/", 1)[1]
                    shutil.copy(src, args.copy_to / f"{label}_{data['backend']}_{stem}.wav")

    print("\n| case | backend | bars | seconds | load | backing | call | checks | save | total | bpm found | key found | call key fits | warnings |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for name, d, wall in rows:
        t, c = d["timings"], d["check"]
        label = "play" if name == "play" else f"trading {name}s ({len(d['call_regions'])} calls)"
        print(f"| {label} | {d['backend']} | {d['bars']} | {d['seconds']:.1f} | {t.get('load', 0):.1f} | "
              f"{t.get('backing', 0):.1f} | {t.get('call', 0):.1f} | {t.get('checks', 0):.2f} | {t.get('save', 0):.2f} | "
              f"{wall:.1f} | {c.get('bpm_found')} ({'ok' if c.get('bpm_ok') else 'off'}) | "
              f"{c.get('key_found')} ({'ok' if c.get('key_ok') else 'off'}) | {c.get('call_key_fits', '-')} | "
              f"{len(d['warnings'])} |")
    for name, d, _ in rows:
        for w in d["warnings"]:
            print(f"  {name}: {w}")


if __name__ == "__main__":
    main()
