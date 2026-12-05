"""The path to your hero: who to jam with, in what order, to get from how you play today to how your hero plays.

The route runs through the WASABI cultural similarity graph (each artist's 20 nearest neighbours), from the
artist closest to the player's own playing to the hero they chose. Each step comes with what changes there:
the style, instrument, mood and rhythm tags the next stop adds. Today the stops are artists; in the product
each stop would be a player near you with that style.

Also builds a small 2D "style map" around the journey: x runs from you to your hero, y is the main way the
artists around the route differ otherwise.
"""

from __future__ import annotations

import heapq
import re
from functools import lru_cache

import numpy as np

from . import matching

LEARNABLE = {"genre": "style", "instruments": "sound", "mood": "mood", "tempo": "rhythm"}  # facets worth learning
NOISE = {"christmas", "beautiful", "awesome", "favorites", "favourite", "love", "good", "cool", "fun", "party", "seen live"}
HOP_COST = 0.08  # per-step penalty: prefer a few clear steps over many tiny ones
MIN_POPULARITY = -0.25  # stops can be less famous than matches
MAX_STEPS = 6


def _slug(tag: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", tag.lower()).strip("-")


@lru_cache
def _cultural() -> dict[int, list[int]]:
    """Undirected cultural similarity graph over row indices of the artist table."""
    adj: dict[int, set[int]] = {}
    for u, targets in matching.cultural_graph().items():
        a = matching.row_of_uri(u)
        for t in targets if a is not None else ():
            b = matching.row_of_uri(t)
            if b is not None and b != a:
                adj.setdefault(a, set()).add(b)
                adj.setdefault(b, set()).add(a)
    return {k: sorted(v) for k, v in adj.items()}


@lru_cache
def _facets() -> dict[str, str]:
    """tag slug -> facet name (genre, instruments, vocals, mood, tempo, era, place, other)."""
    g = matching.load_graph("artist-tag-prompts/artist_tag_prompts_v0.3.2.jsonld.gz")
    return {x["id"].split("/")[-1]: x.get("facet", "").split("/")[-1] for x in g if "PromptTag" in str(x.get("type"))}


def _clean(tag: str) -> str:
    return re.sub(r"\s*\((music|genre|band)\)", "", tag).replace(" music", "").strip()


def _words(tag: str) -> set[str]:
    return set(_slug(_clean(tag)).split("-")) - {"music", "tag", "and"}


def _learn(before: list[str], after: list[str], k: int = 3) -> list[dict]:
    """What the next stop adds: its learnable tags the previous stop did not have. One style tag first, then
    sound / mood / rhythm tags if any, then more style; near-duplicates ("folk", "folk music") count once."""
    fac = _facets()
    seen = [_words(t) for t in before]
    cands = []
    for t in after:
        f, w = fac.get(_slug(t), ""), _words(t)
        if f not in LEARNABLE or not w or " tag" in t or _clean(t).lower() in NOISE or any(w <= s or s <= w for s in seen if s):
            continue
        seen.append(w)
        cands.append({"tag": _clean(t), "kind": LEARNABLE[f]})
    style = [c for c in cands if c["kind"] == "style"]
    other = [c for c in cands if c["kind"] != "style"]
    return (style[:1] + other + style[1:])[:k]


def hero_path(z: np.ndarray, hero_name: str, your_tags: list[str], start: int | None = None):
    """Route from `start` (a row, e.g. the mirror match; default: the closest artist) to the hero.
    Returns (journey, route rows), or (None, None) if the hero is not in WASABI."""
    df, Z = matching._artists()
    hero = matching.find_artist(hero_name)
    if hero is None:
        return None, None
    zh = Z[hero]
    if start is None:
        start = matching.nearest(z, 1)[0]["i"]
    adj = _cultural()
    # allowed stops: recognisable, with tags, and not a copy of the hero's profile (WASABI merges some collaborators)
    ok = df.usable.values & (df.popularity_z.values >= MIN_POPULARITY) & (Z @ zh < 0.995)
    ok[[start, hero]] = True

    # Dijkstra: step cost = how different two neighbours are, plus a small per-step penalty
    dist, prev, heap = {start: 0.0}, {}, [(0.0, start)]
    while heap:
        d, u = heapq.heappop(heap)
        if u == hero:
            break
        if d > dist.get(u, 1e9):
            continue
        for v in adj.get(u, []):
            if not ok[v]:
                continue
            nd = d + (1 - float(Z[u] @ Z[v])) + HOP_COST
            if nd < dist.get(v, 1e9):
                dist[v], prev[v] = nd, u
                heapq.heappush(heap, (nd, v))
    via = "cultural similarity graph"
    if hero in prev or start == hero:
        route, u = [hero], hero
        while u != start:
            u = prev[u]
            route.append(u)
        route.reverse()
    else:  # not connected: step along the straight line in the artist space instead
        via = "artist space (no graph route)"
        route, zs = [start], Z[start]
        for t in (0.33, 0.66):
            p = (1 - t) * zs + t * zh
            route.append(next(int(i) for i in np.argsort(-(Z @ p)) if ok[i] and i not in route and i != hero))
        route.append(hero)
    if len(route) - 1 > MAX_STEPS:  # keep the story short: evenly spaced stops along the route
        keep = np.linspace(0, len(route) - 1, MAX_STEPS + 1).round().astype(int)
        route = [route[i] for i in sorted(set(keep))]

    # progress = share of the whole journey's distance covered (you -> first stop -> ... -> hero)
    legs = [1 - float(z @ Z[route[0]])] + [1 - float(Z[a] @ Z[b]) for a, b in zip(route, route[1:])]
    covered = np.cumsum(legs) / max(sum(legs), 1e-6)
    steps, before = [], your_tags
    for n, i in enumerate(route):
        tags = df.tags[i]
        steps.append({
            "name": df.name[i],
            "closeness_to_hero": round(float(Z[i] @ zh), 3),
            "progress": round(float(covered[n]), 3),
            "learn": _learn(before, tags),
            "tags": tags[:6],
            "is_hero": i == hero,
        })
        before = tags
    journey = {"hero": df.name[hero], "via": via, "you_closeness_to_hero": round(float(z @ zh), 3), "steps": steps}
    return journey, route


def style_map(z: np.ndarray, route: list[int], extra: dict[int, str], n_background: int = 120) -> dict:
    """2D positions: x from you (0) to your hero (1), y = main other difference among artists near the route.
    extra: {row: kind} for matches to place as well (mirror, stretch, foil); a match that is a stop stays a stop."""
    df, Z = matching._artists()
    adj = _cultural()
    kinds = {i: "stop" for i in route} | {route[-1]: "hero"}
    kinds |= {i: k for i, k in extra.items() if i not in kinds}
    near = {j for i in route for j in adj.get(i, [])} - kinds.keys()
    bg = sorted((j for j in near if not df.generic[j] and df.popularity_z[j] >= 0), key=lambda j: -df.popularity_z[j])
    bg = bg[:n_background]

    zh = Z[route[-1]]
    axis = zh - z
    span = max(float(np.linalg.norm(axis)), 1e-6)  # the hero's distance along the axis: puts the hero at x = 1
    axis /= span
    pts = np.vstack([z] + [Z[i] for i in list(kinds) + bg]) - z
    x = pts @ axis
    resid = pts - np.outer(x, axis)
    _, _, vt = np.linalg.svd(resid - resid.mean(0), full_matrices=False)
    y = resid @ vt[0]
    x, y = x / span, y / span
    points = [{"name": "you", "kind": "you", "x": 0.0, "y": 0.0}]
    for n, (i, kind) in enumerate(kinds.items(), start=1):
        points.append({"name": df.name[i], "kind": kind, "x": round(float(x[n]), 3), "y": round(float(y[n]), 3)})
    for n, j in enumerate(bg, start=1 + len(kinds)):
        points.append({"name": df.name[j], "kind": "background", "x": round(float(x[n]), 3),
                       "y": round(float(y[n]), 3), "popularity": round(float(df.popularity_z[j]), 2)})
    return {"axis": "x: from you (0) to your hero (1); y: the main other difference nearby", "points": points}
