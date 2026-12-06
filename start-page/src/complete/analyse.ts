// Who to jam with next: the session's recording -> POST /api/analyse (docs/player-analysis.md) -> who the player
// sounds like, three players to jam with, and the path to their hero. Players near you are simulated: each one
// stands in for a WASABI artist (Persona, see data.ts). No React here; the only I/O is fetch.
import type { ArtistMatch, Matches, MetricInfo, Persona, SessionSettings, SessionSummary } from "./data";

// ---- The session's recording ------------------------------------------------------------------------------

/**
 * Where the session's recording is. The contract with /session: Finish saves the take (POST /api/takes) and puts
 * its URL in /complete's query string as `recording` (e.g. /complete?...&recording=/media/takes/1a2b.wav). With no
 * recording the page keeps its sample data. (`take` is already the session's id for its backing track.)
 */
export function takeUrl(search: string): string | null {
  const t = new URLSearchParams(search).get("recording");
  return t && t.startsWith("/") && !t.startsWith("//") ? t : null;  // same site only
}

// ---- POST /api/analyse ------------------------------------------------------------------------------------

export type Learn = { tag: string; kind: string };
export type Step = { name: string; learn: Learn[]; tags: string[]; is_hero: boolean };
export type MapPoint = { name: string; kind: string; x: number; y: number; popularity?: number };
export type Analysis = {
  settings: { key: string; scale: string; tempo: number };
  your_style: { tags: { tag: string; weight: number; source: string }[]; features?: Record<string, number> };
  you_sound_like: ArtistMatch[];
  matches: Matches;
  journey?: { hero: string; steps: Step[] } | null;
  map?: { points: MapPoint[] } | null;
  takeSeconds?: number | null; // not from the API: the length of the take that was sent (see analyseSession)
};

/** The form /api/analyse reads: the session's settings, and its first artist as the hero. */
export function analyseForm(take: Blob, s: SessionSettings): FormData {
  const form = new FormData();
  form.append("audio", take, "take.wav");
  if (s.key) form.append("key", s.key);
  if (s.tempo) form.append("tempo", String(s.tempo));
  if (s.instrument && s.instrument !== "other") form.append("instrument", s.instrument);
  if (s.artists.length) { form.append("artists", s.artists.join(",")); form.append("hero", s.artists[0]); }
  if (s.genres.length) form.append("genres", s.genres.join(","));
  return form;
}

/** Seconds of audio in a PCM WAV (from its header: data bytes / bytes per second); null if it isn't one. */
export function wavSeconds(header: ArrayBuffer, size: number): number | null {
  const v = new DataView(header);
  if (v.byteLength < 44 || v.getUint32(0, false) !== 0x52494646 || v.getUint32(8, false) !== 0x57415645) return null;
  const byteRate = v.getUint32(28, true);
  return byteRate ? Math.max(0, size - 44) / byteRate : null;
}

export async function analyseSession(url: string, s: SessionSettings): Promise<Analysis> {
  const audio = await fetch(url);
  if (!audio.ok) throw new Error("the session's recording could not be loaded");
  const take = await audio.blob();
  const r = await fetch("/api/analyse", { method: "POST", body: analyseForm(take, s) });
  const body = await r.json().catch(() => ({}));
  if (r.status === 503) throw new Error("the analysis isn't set up on this server (see docs/player-analysis.md)");
  if (!r.ok) throw new Error(body.error ?? `the server answered ${r.status}`);
  return { ...body, takeSeconds: wavSeconds(await take.slice(0, 44).arrayBuffer(), take.size) } as Analysis;
}

// ---- How you played: the take's measurements (your_style.features, services/improv/features.py) -----------

const metric = (name: string, label: string, ends: [string, string], range: [number, number],
                display?: "percent"): MetricInfo => ({ name, label, ends, range, expertRange: null, expertSource: null, display });

/** The tiles the summary shows for an analysed take, in order. */
export const PLAYED_METRICS: MetricInfo[] = [
  metric("in_key", "Notes in the key", ["outside", "in the key"], [0, 1], "percent"),
  metric("note_density", "Notes per second", ["sparse", "busy"], [0, 10]),
  metric("space", "Space between notes", ["packed", "spacious"], [0, 1], "percent"),
  metric("swing", "Swing feel", ["straight", "heavy swing"], [1, 3]),
];

/** Each tile's value from the features (null where the take had too few notes to measure it), as a summary. */
export function playedSummary(a: Analysis): SessionSummary {
  const f = a.your_style.features ?? {};
  const one = (v: number | undefined) => (typeof v === "number" && Number.isFinite(v) ? { mean: v, curve: [] } : null);
  return {
    playedSeconds: a.takeSeconds ?? null,
    trackSeconds: a.takeSeconds ?? 0,
    metrics: {
      in_key: one(f.outside_share == null ? undefined : 1 - f.outside_share),
      note_density: one(f.density),
      space: one(f.space),
      swing: one(f.swing_ratio),
    },
  };
}

// ---- Players near you (simulated) -------------------------------------------------------------------------

const NAMES = ["Priya", "Sam", "Jonas", "Maya", "Leo", "Inès", "Kofi", "Hana", "Tom", "Zoë", "Ravi", "Alex", "Noor", "Mateo"];
const INSTRUMENTS: [RegExp, string][] = [
  [/guitar/, "Guitar"], [/piano|keys|keyboard|organ/, "Keys"], [/bass/, "Bass"], [/drum|percussion/, "Drums"],
  [/sax/, "Sax"], [/trumpet|horn/, "Trumpet"], [/violin|fiddle/, "Violin"], [/flute/, "Flute"],
  [/vocal|singer|voice|a cappella/, "Vocals"],
];

/** The instrument an artist's tags point to, else the player's own (a mirror usually plays what you play). */
export function instrumentOf(tags: string[], fallback: string) {
  for (const [re, name] of INSTRUMENTS) if (tags.some(t => re.test(t.toLowerCase()))) return name;
  return fallback ? fallback[0].toUpperCase() + fallback.slice(1) : "Music";
}

/** One stable, unique persona per artist on the page (same artist, same person, across the boxes). */
export function personasFor(artists: { name: string; tags: string[] }[], playerInstrument: string): Record<string, Persona> {
  const out: Record<string, Persona> = {};
  const used = new Set<string>();
  for (const a of artists) {
    if (out[a.name]) continue;
    let h = 0;
    for (const c of a.name) h = (h * 31 + c.charCodeAt(0)) >>> 0;
    let k = h % NAMES.length;
    while (used.has(NAMES[k]) && used.size < NAMES.length) k = (k + 1) % NAMES.length;
    used.add(NAMES[k]);
    out[a.name] = { name: NAMES[k], instrument: instrumentOf(a.tags, playerInstrument), distance: `${(0.4 + (h % 47) / 10).toFixed(1)} km away` };
  }
  return out;
}

/** Everyone the page shows as a person: the three matches, then the path's stops (not the hero). */
export const peopleFor = (a: Analysis, playerInstrument: string) => personasFor([
  a.matches.mirror, a.matches.stretch, a.matches.foil,
  ...(a.journey?.steps ?? []).filter(s => !s.is_hero),
], playerInstrument);

// ---- The story of the path --------------------------------------------------------------------------------
// You played X, the hero plays Y, and each stop keeps something you already have and adds one thing (its first
// "learn" tag from the API, a style when there is one) on the way to the hero.

/** The strongest things heard in the take, in plain words (the instrument hint is not news). */
export const heard = (a: Analysis, n: number) =>
  a.your_style.tags.filter(t => t.source !== "instrument").slice(0, n).map(t => t.tag);

const words = (t: string) => t.toLowerCase().split(/[\s-]+/).filter(w => w && !["music", "the", "and", "of"].includes(w));

/** The first tag from `before` that shares a word with `tags`. */
export function sharedTag(before: string[], tags: string[]) {
  const w = new Set(tags.flatMap(words));
  return before.find(t => words(t).some(x => w.has(x)));
}

export type StepStory = { keep?: string; add?: string; first: boolean };
export type PathStory = { you: string[]; goal: string[]; steps: StepStory[] };

export function pathStory(a: Analysis): PathStory | null {
  const J = a.journey;
  if (!J?.steps.length) return null;
  const hero = J.steps[J.steps.length - 1];
  const you = heard(a, 2);
  const goal = [...new Set(hero.learn.filter(l => l.kind === "style").map(l => l.tag).concat(hero.tags))].slice(0, 3);
  let before = you;
  const steps = J.steps.map((s, i) => {
    const step = { keep: sharedTag(before, s.tags), add: s.learn[0]?.tag, first: i === 0 };
    before = s.tags;
    return step;
  });
  return { you, goal, steps };
}

/** "a", "a and b", "a, b and c". */
export const joinAnd = (xs: string[]) => xs.length > 1 ? `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}` : xs[0] ?? "";
