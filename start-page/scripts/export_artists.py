"""Export every WASABI artist with cleaned style tags for the /start page search.

Usage: python export_artists.py <artist_tag_prompts.parquet> <curated artist_tags.json> <out.json> [artist_embeddings.parquet]

Output keys are ordered curated first, then by WASABI popularity_z (from the embeddings parquet,
if given) descending, so the search can rank matches by position.

Curated artists keep their hand-cleaned tags. Everyone else gets an automatic clean:
non-musical tags (vocalist/gender, opinion/mood, nationality, "seen live") are dropped,
"X music" and r&b / hip hop spellings are normalised, duplicates removed.
Data: WASABI / wsim-tools, CC BY-NC-SA (non-commercial).
"""
import html
import json
import re
import sys
from urllib.parse import unquote

import pandas as pd

DROP_EXACT = {
    "beautiful", "catchy", "fun", "party", "sad", "sexy", "romantic", "love", "awesome", "amazing",
    "cool", "epic", "great", "best", "good", "classic", "seen live", "favorite", "favorites",
    "favourite", "favourites", "chillout", "chill", "cute", "happy", "funny", "hot", "sweet",
    "american", "british", "uk", "usa", "english", "canadian", "australian", "irish", "scottish",
    "french", "german", "swedish", "norwegian", "finnish", "danish", "dutch", "italian", "spanish",
    "japanese", "korean", "brazilian artist", "singer", "songwriter", "band", "music", "all",
    "under 2000 listeners", "international", "sleep", "heavy", "basically bass", "exploring her voice", "spotify", "albums i own", "check out", "my music",
}
DROP_CONTAINS = (" tag", "vocal", "male", "female", "favorite", "favourite", "seen live", " - ", "listeners")
RENAME = {"r&b": "r&b", "rnb": "r&b", "r and b": "r&b", "rhythm & blues": "rhythm and blues",
          "hip-hop": "hip hop", "hiphop": "hip hop", "trash metal": "thrash metal",
          "rock roll": "rock and roll", "folk-rock": "folk rock"}


def clean_tag(t: str) -> str:
    t = html.unescape(t).strip().lower()
    t = re.sub(r"\s+", " ", t)
    if t.endswith(" music") and t != "world music":
        t = t[: -len(" music")]
    t = re.sub(r"^(?:19|20)(\d0s)$", lambda m: m.group(1), t)  # 1960s -> 60s
    return RENAME.get(t, t)


def keep(t: str, artist: str) -> bool:
    if not t or t in DROP_EXACT or any(s in t for s in DROP_CONTAINS):
        return False
    if t == artist.lower():
        return False
    return len(t) <= 30


def main(parquet, curated_path, out_path, embeddings=None):
    df = pd.read_parquet(parquet)
    curated = json.load(open(curated_path, encoding="utf-8"))
    out = {}
    for name, raw in zip(df["name"], df["prompt_by_facet"].fillna(df["prompt"]).fillna("")):
        name = unquote(html.unescape(str(name))).strip()  # some names carry %22 for quotes
        if not name:
            continue
        tags = []
        for t in str(raw).split(","):
            t = clean_tag(t)
            if keep(t, name) and t not in tags:
                tags.append(t)
        if tags and len(tags) > len(out.get(name, [])):  # duplicate names: keep the richest
            out[name] = tags
    out.update(curated)
    pop = {}
    if embeddings:
        e = pd.read_parquet(embeddings, columns=["name", "popularity_z"])
        for n, z in zip(e["name"], e["popularity_z"]):
            n = unquote(html.unescape(str(n))).strip()
            pop[n] = max(pop.get(n, -99.0), float(z))
    order = sorted(out, key=lambda n: (n not in curated, -pop.get(n, -99.0), n.lower()))
    out = {n: out[n] for n in order}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(out)} artists ({len(curated)} curated) -> {out_path}")


if __name__ == "__main__":
    main(*sys.argv[1:5])
