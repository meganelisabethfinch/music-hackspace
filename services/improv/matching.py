"""Place the player among WASABI artists and pick their matches (mirror, stretch, foil).

Today the 36,839 WASABI artists stand in for a database of players near you: a new player is embedded
with the same v0.3 encoder that embeds a new artist (as wsim-tools' embed_artist.py does), but with
per-tag weights instead of equal ones.

Data lives in WASABI_DIR (default: <repo>/wasabi, git-ignored), wsim-tools in WSIM_DIR if it is elsewhere;
scripts/setup_analysis_data.sh fetches them.
"""

from __future__ import annotations

import gzip
import html
import json
import os
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

WASABI_DIR = Path(os.getenv("WASABI_DIR", Path(__file__).resolve().parents[2] / "wasabi")).expanduser()
# wsim-tools (artist embeddings, tag prompts, encoder): WSIM_DIR, else WASABI_DIR/wsim-tools.
WSIM = Path(os.getenv("WSIM_DIR", WASABI_DIR / "wsim-tools")).expanduser()
# The similarity graphs: WasabiDataset/similarity (as setup_analysis_data.sh clones it) or the
# wasabi-similarity-graphs-v1.0 release (the same folders: musical-similarity, dissimilarity, ...).
GRAPHS = next((d for d in (WASABI_DIR / "WasabiDataset" / "similarity", WASABI_DIR / "wasabi-similarity-graphs-v1.0")
               if d.is_dir()), WASABI_DIR / "WasabiDataset" / "similarity")


class DataMissing(RuntimeError):
    pass


def check_data() -> None:
    """Raise DataMissing with a setup hint if the WASABI files are not there."""
    needed = [WSIM / "encoder" / "encoder.pt", WSIM / "artist_embeddings_v0.3.parquet",
              GRAPHS / "musical-similarity", GRAPHS / "dissimilarity"]
    missing = [str(p) for p in needed if not p.exists()]
    if missing:
        raise DataMissing(f"WASABI data not found ({missing[0]}); run scripts/setup_analysis_data.sh")
    if str(WSIM / "encoder") not in sys.path:
        sys.path.insert(0, str(WSIM / "encoder"))


@lru_cache
def _encoder():
    check_data()
    import torch
    from e3_model import ArtistEncoder
    from scipy import sparse

    V = json.load(open(WSIM / "encoder/vocab.json"))
    cid = {c: i + 1 for i, c in enumerate(V["concepts"])}
    E = np.load(WSIM / "encoder/concept_graph_edges.npy")
    A = sparse.csr_matrix((E[:, 2], (E[:, 0].astype(int), E[:, 1].astype(int))), shape=(len(cid) + 1,) * 2)
    m = ArtistEncoder(len(cid) + 1, V["d"], use_bias=V["use_bias"])
    m.load_state_dict(torch.load(WSIM / "encoder/encoder.pt"))
    m.eval()
    return V, cid, A, m


ARTIST_URI = "http://ns.inria.fr/wasabi/artist/"
MIN_POPULARITY = 0.5  # matches are well-known artists (popularity z-score)
POOL = 40  # how many nearest artists the matches are picked from


def prompt_tags(prompt) -> list[str]:
    """'jazz, cool jazz, r&amp;b' -> ['jazz', 'cool jazz', 'r&b']."""
    return [html.unescape(t.strip()) for t in str(prompt).split(",") if t.strip()] if isinstance(prompt, str) else []


@lru_cache
def _artists():
    """The artist table (row order = rows of Z) and its 128-d vectors. Adds `tags` (parsed prompt), `generic`
    and `usable` (has tags and is not generic)."""
    check_data()
    import pandas as pd

    df = pd.read_parquet(WSIM / "artist_embeddings_v0.3.parquet")
    prompts = pd.read_parquet(WSIM / "artist_tag_prompts_v0.3.2.parquet").set_index("artist")["prompt"]
    df["prompt"] = df.artist.map(prompts)
    df = df.reset_index(drop=True)
    df["tags"] = df.prompt.map(prompt_tags)
    Z = np.stack(df.vector.values).astype(np.float32)
    # ~5,500 artists with sparse profiles collapse onto shared vectors; they match everything, so mark them
    dup = np.concatenate([((Z[a : a + 4000] @ Z.T) > 0.999).sum(1) for a in range(0, len(Z), 4000)])
    df["generic"] = dup > 5
    df["usable"] = df.prompt.notna() & ~df.generic
    return df, Z


@lru_cache
def _rows() -> tuple[dict[str, int], dict[str, int]]:
    """({uri: row}, {lower-case name: row}); for a shared name, the row with tags and the highest popularity."""
    df, _ = _artists()
    by_uri = {u: i for i, u in enumerate(df.artist.values)}
    by_name: dict[str, int] = {}
    for i in np.lexsort((df.popularity_z.values, df.prompt.notna().values)):  # ascending: best row written last
        if isinstance(df.name[i], str):  # a few artists have no name
            by_name[df.name[i].lower()] = int(i)
    return by_uri, by_name


def row_of_uri(uri: str) -> int | None:
    return _rows()[0].get(uri)


def find_artist(name: str) -> int | None:
    """Row of the artist with this name (case-insensitive), or None."""
    return _rows()[1].get(name.strip().lower())


def load_graph(path: str) -> list[dict]:
    """The nodes of a WASABI JSON-LD dump (not cached: cache what you build from it)."""
    check_data()
    file = GRAPHS / path
    if not file.exists():  # the v1.0 release calls artist-tag-prompts/ artist-prompts/
        file = GRAPHS / path.replace("artist-tag-prompts/", "artist-prompts/")
    return json.load(gzip.open(file))["@graph"]


def artist_links(nodes: list[dict], key: str):
    """(artist uri, its `key` links sorted by rank) for each artist node; link targets become uris too."""
    for x in nodes:
        if key in x and str(x.get("id", "")).startswith("wsart:"):
            links = sorted(x[key], key=lambda n: n["rank"])
            yield ARTIST_URI + x["id"][6:], [dict(n, target=ARTIST_URI + n["target"][6:]) for n in links]


@lru_cache
def _graph(path: str, key: str) -> dict[str, list[str]]:
    """{artist uri: [neighbour uris in rank order]}."""
    return {u: [n["target"] for n in links] for u, links in artist_links(load_graph(path), key)}


def musical_graph():
    return _graph("musical-similarity/artist_similarity_musical_chord_profiles_v0.4.jsonld.gz", "neighbours")


def cultural_graph():
    return _graph("cultural-similarity/artist_similarity_cultural_v0.3.jsonld.gz", "neighbours")


@lru_cache
def contrast_graph() -> dict[str, list[tuple[str, str]]]:
    """{artist uri: [(contrasting artist uri, genre label)]} from the within-genre dissimilarity graph (153 genres)."""
    g = load_graph("dissimilarity/artist_dissimilarity_within_genre_v0.3-dis.jsonld.gz")
    labels = {x["id"]: x["label"] for x in g if x.get("type") == "Genre"}
    label = lambda gid: labels.get(gid, gid.split("/")[-1].replace("-", " "))  # noqa: E731
    return {u: [(n["target"], label(n["withinGenre"])) for n in links] for u, links in artist_links(g, "contrasts")}


@lru_cache
def genre_members() -> dict[str, set[str]]:
    """{genre label: uris of the artists on either side of a contrast in that genre}."""
    out: dict[str, set[str]] = {}
    for src, links in contrast_graph().items():
        for u, gl in links:
            out.setdefault(gl, set()).update((src, u))
    return out


def graph_genre(chosen: dict[str, float]) -> str | None:
    """Map the player's chosen genres to one of the graph's 153 genres: exact match first, then a broader
    genre contained in the chosen one ("cool jazz" -> "jazz"), then the largest genre that contains the chosen
    one ("metal" -> "heavy metal": the graph has only metal subgenres)."""
    members = genre_members()
    known = members.keys()
    ordered = [g.lower() for g, _ in sorted(chosen.items(), key=lambda kv: -kv[1])]
    for g in ordered:
        if g in known:
            return g
    for g in ordered:
        broader = [k for k in known if f" {k}" in f" {g}" or g.endswith(k)]
        if broader:
            return max(broader, key=len)
    for g in ordered:
        narrower = [k for k in known if f" {g} " in f" {k} "]
        if narrower:
            return max(narrower, key=lambda k: len(members[k]))
    return None


def embed(tags: dict[str, float], genres: dict[str, float] | None = None) -> tuple[np.ndarray, list[str]]:
    """Weighted vocabulary terms -> 128-d unit vector in the artist space. Returns (vector, unknown terms)."""
    import torch

    V, cid, A, m = _encoder()
    seq, typ, wts, unknown = [], [], [], []
    for kind, terms, t in [("genre", genres or {}, 2), ("tag", tags, 1)]:
        for term, w in sorted(terms.items(), key=lambda kv: -kv[1]):
            term = term.lower()
            key = f"{kind}:{term}" if f"{kind}:{term}" in cid else (f"tag:{term}" if f"tag:{term}" in cid else None)
            if key is None:
                unknown.append(term)
                continue
            seq.append(cid[key]); typ.append(1 if key.startswith("tag:") else 2); wts.append(w)
    if not seq:
        raise ValueError("no known vocabulary terms")
    L = V["max_tags"] + V["max_genres"] + V["max_subjects"]
    seq, typ, wts = seq[:L], typ[:L], np.array(wts[:L]) / sum(wts[:L])
    s = torch.zeros(1, L, dtype=torch.long); ty = torch.zeros(1, L, dtype=torch.long); w = torch.zeros(1, L)
    s[0, : len(seq)] = torch.tensor(seq); ty[0, : len(seq)] = torch.tensor(typ); w[0, : len(seq)] = torch.tensor(wts, dtype=torch.float)
    kg = torch.zeros(1, L, L); kg[0, : len(seq), : len(seq)] = torch.from_numpy(A[seq][:, seq].toarray())
    with torch.no_grad():
        z = m(s, ty, w, kg)[0].numpy()
    return z / np.linalg.norm(z), unknown


def genres_from_artist(name: str, n: int = 3) -> tuple[str | None, dict[str, float]]:
    """The player picked an artist to practise: return (their tag prompt, their top genres as context).
    Genres are the prompt terms that exist as genre:<term> in the vocabulary, weighted by order."""
    df, _ = _artists()
    i = find_artist(name)
    if i is None or not df.tags[i]:
        return None, {}
    _, cid, _, _ = _encoder()
    gs = [t for t in df.tags[i] if f"genre:{t.lower()}" in cid][:n]
    return df.prompt[i], {g: round(1.0 - 0.2 * k, 2) for k, g in enumerate(gs)}


def _artist(i: int, z: np.ndarray) -> dict:
    df, Z = _artists()
    return dict(i=int(i), name=df.name[i], uri=df.artist[i], score=round(float(Z[i] @ z), 3), tags=df.tags[i])


def nearest(z: np.ndarray, k: int = 10, min_popularity: float = MIN_POPULARITY) -> list[dict]:
    """Closest well-known artists, closest first: dicts with i (row), name, uri, score, tags."""
    df, Z = _artists()
    idx = np.flatnonzero(df.usable.values & (df.popularity_z.values >= min_popularity))
    sc = Z[idx] @ z
    return [_artist(i, z) for i in idx[np.argsort(-sc)[:k]]]


def pick_match(z: np.ndarray, mode: str = "stretch", genres: dict[str, float] | None = None,
               cands: list[dict] | None = None) -> tuple[dict, str]:
    """(match, why). mirror: closest artist. stretch: culturally close but harmonically different from the
    closest. foil: an artist at the opposite corner of the genre the player chose (within-genre dissimilarity).
    cands: nearest(z, POOL), if already computed."""
    cands = cands or nearest(z, POOL)
    anchor = cands[0]
    if mode == "mirror":
        return anchor, "closest artist to your playing"

    df, Z = _artists()
    if mode == "stretch":
        mus = musical_graph()
        near_harm = set(mus.get(anchor["uri"], []))
        for c in cands[3:]:  # skip the very closest: a stretch should not be a mirror
            if c["uri"] in mus and c["uri"] not in near_harm:
                return c, "close in style, different chord vocabulary"
        return cands[min(5, len(cands) - 1)], "close in style (no chord data, fallback)"

    if mode == "foil":
        con = contrast_graph()
        target = graph_genre(genres) if genres else None

        def row(u):  # the row of a usable, not-too-obscure artist, else None
            i = row_of_uri(u)
            return i if i is not None and df.usable[i] and df.popularity_z[i] >= MIN_POPULARITY - 1 else None

        # 1. a well-known artist near you whose contrasts lie in the chosen genre (any genre if none chosen)
        for a in cands[:10]:
            opts = [(i, gl) for u, gl in con.get(a["uri"], []) if (i := row(u)) is not None and (target is None or gl == target)]
            if opts:
                i, gl = max(opts, key=lambda o: df.popularity_z[o[0]])
                return _artist(i, z), f"same genre ({gl}), opposite corner"
        # 2. otherwise: the artist of the chosen genre furthest from your playing
        members = [i for u in genre_members().get(target, ()) if (i := row(u)) is not None] if target else []
        if members:
            return _artist(min(members, key=lambda i: Z[i] @ z), z), f"the {target} artist furthest from your playing"
        return cands[-1], "far end of your neighbourhood (no contrast data, fallback)"
    raise ValueError(mode)
