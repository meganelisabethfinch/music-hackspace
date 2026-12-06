// Data for the /complete page. Flask writes PageData into the page as JSON (see app.py `complete` and
// scripts/to-template.mjs); under `npm run dev` there is none, so the page uses DEV_PAGE.
// The session's results are not measured yet: they come from placeholder.ts. No DOM besides readPageData, no React.

/** The session's settings, as the start page put them in the /session URL. */
export type SessionSettings = {
  instrument: string;
  key: string | null;
  tempo: number | null;
  artists: string[];
  genres: string[];
  mode: string | null; // "play" (play along) or "call" (call and response)
  file?: string | null; // the backing track in audio/ (its chords and beats are used by the analysis)
  saved?: string | null; // saved backing and its call regions
};

/** A metric the session can report (services/metrics), with how it is shown to a novice (app.py SESSION_METRICS). */
export type MetricInfo = {
  name: string;
  label: string;
  ends: [string, string];
  range: [number, number];
  expertRange: [number, number] | null;
  expertSource: string | null;
  display?: "percent"; // a 0..1 share, shown as a percentage (default: the value to 2 dp)
};

export type PageData = {
  session: SessionSettings;
  backingUrl?: string | null;
  harmonyUrl?: string | null;
  beatsUrl?: string | null;
  metrics: MetricInfo[];
  replayUrl: string | null;
  startUrl: string;
  transcription?: boolean; // the take is transcribed (site menu): without it there are no metrics to show
};

// ---- Results: the shapes the real data will have ----------------------------------------------------------

/** One metric over the session: its average and its values along the track (null where nothing was heard; empty
 * when only the whole take was measured, as POST /api/analyse does). */
export type MetricStats = { mean: number; curve: (number | null)[] };

export type SessionSummary = {
  playedSeconds: number | null;
  trackSeconds: number;
  metrics: Record<string, MetricStats | null>;
};

/** An artist match, as POST /api/analyse returns it (docs/player-analysis.md). */
export type ArtistMatch = { name: string; score: number; tags: string[]; why?: string };

/** The three matches POST /api/analyse recommends to jam with. */
export type Matches = { mirror: ArtistMatch; stretch: ArtistMatch; foil: ArtistMatch };

/** A player standing in for a match until there is a player database (see docs/player-analysis.md). */
export type Persona = { name: string; instrument: string; distance: string };

export function readPageData(): PageData {
  const el = document.getElementById("complete-data");
  return el?.textContent ? JSON.parse(el.textContent) : DEV_PAGE;
}

// ---- Presentation helpers ---------------------------------------------------------------------------------

export const formatTime = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** A metric's value as the page shows it. */
export const formatMetric = (info: MetricInfo, v: number) =>
  info.display === "percent" ? `${Math.round(v * 100)}%` : v.toFixed(2);

/** A 0..1 similarity score as a whole percentage. */
export const percent = (score: number) => `${Math.round(score * 100)}%`;

/** Position of `value` in `range`, clamped to 0..1. */
export function fraction(value: number, [lo, hi]: [number, number]) {
  return Math.min(1, Math.max(0, (value - lo) / (hi - lo || 1)));
}

/** SVG path through a curve scaled to `range`, in a width x height box; gaps (null) break the line. */
export function sparkPath(curve: (number | null)[], range: [number, number], width: number, height: number) {
  const step = width / Math.max(1, curve.length - 1);
  let penDown = false;
  const parts: string[] = [];
  curve.forEach((v, i) => {
    if (v == null) { penDown = false; return; }
    parts.push(`${penDown ? "L" : "M"}${(i * step).toFixed(1)} ${(height - fraction(v, range) * height).toFixed(1)}`);
    penDown = true;
  });
  return parts.join(" ");
}

/** Where an average sits against the range measured on professional players, compared as shown (2 dp). */
export function expertVerdict(mean: number, expert: [number, number] | null): string | null {
  if (!expert) return null;
  const m = Math.round(mean * 100) / 100;
  if (m < expert[0]) return "Below the pro range";
  if (m > expert[1]) return "Above the pro range";
  return "In the pro range";
}

// ---- What Flask would send, for `npm run dev` -------------------------------------------------------------

export const DEV_PAGE: PageData = {
  session: { instrument: "guitar", key: "E minor", tempo: 96, artists: ["Stevie Ray Vaughan"], genres: ["Blues"], mode: "play" },
  metrics: [
    { name: "swing", label: "Swing feel", ends: ["straight", "heavy swing"], range: [1, 3], expertRange: null, expertSource: null },
    { name: "guide_voice_leading", label: "Leading into chord changes", ends: ["rarely", "often"], range: [0, 1], expertRange: null, expertSource: null, display: "percent" },
    { name: "chord_tones_spread", label: "Chord-tone consistency", ends: ["steady", "all over"], range: [0, 0.3], expertRange: null, expertSource: null },
    { name: "chord_fit", label: "Notes fit the chords", ends: ["clashing", "fitting"], range: [0, 1], expertRange: [0.78, 0.83], expertSource: "BebopNet (ISMIR 2020)", display: "percent" },
    { name: "note_density", label: "Notes per second", ends: ["sparse", "busy"], range: [0, 10], expertRange: null, expertSource: null },
  ],
  replayUrl: "/session",
  startUrl: "/start",
};
