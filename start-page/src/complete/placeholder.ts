// PLACEHOLDER results for the /complete page. Nothing here is measured from the player: it is sample data, so the
// page can be designed before the real pieces are connected. Every panel that shows it says "Sample data".
//
// To replace:
// - PLACEHOLDER_SUMMARY: the session's metrics (services/metrics). /session does not send them for now.
// - PLACEHOLDER_SOUNDS_LIKE, PLACEHOLDER_MATCHES: `you_sound_like` and `matches` from POST /api/analyse
//   (docs/player-analysis.md), given a recording of the session. Same shapes, so they can be swapped in directly.
// - PLACEHOLDER_PERSONAS: invented players standing in for the matches until there is a player database.
import type { ArtistMatch, Matches, MetricStats, Persona, SessionSummary } from "./data";

const curve = (base: number, amp: number, n = 60) =>
  Array.from({ length: n }, (_, i) => (i < 3 ? null : base + amp * Math.sin(i / 5) + amp * 0.4 * Math.sin(i * 1.7)));
const stats = (c: (number | null)[]): MetricStats => {
  const v = c.filter((x): x is number => x != null);
  return { mean: v.reduce((a, b) => a + b, 0) / v.length, curve: c };
};

export const PLACEHOLDER_SUMMARY: SessionSummary = {
  playedSeconds: 134,
  trackSeconds: 150,
  metrics: {
    swing: stats(curve(1.4, 0.15)),
    guide_voice_leading: stats(curve(0.42, 0.1)),
    chord_tones_spread: stats(curve(0.12, 0.03)),
    chord_fit: stats(curve(0.79, 0.05)),
    note_density: stats(curve(3.2, 1.1)),
  },
};

export const PLACEHOLDER_SOUNDS_LIKE: ArtistMatch[] = [
  { name: "Stevie Ray Vaughan", score: 0.82, tags: ["blues rock", "electric blues", "guitar"] },
  { name: "John Mayer", score: 0.74, tags: ["blues rock", "singer-songwriter", "mellow"] },
  { name: "B.B. King", score: 0.61, tags: ["electric blues", "soul-blues", "swing"] },
];

export const PLACEHOLDER_MATCHES: Matches = {
  mirror: { name: "Stevie Ray Vaughan", score: 0.82, why: "closest artist to your playing", tags: ["blues rock", "electric blues"] },
  stretch: { name: "Robert Glasper", score: 0.71, why: "close in style, different chord vocabulary", tags: ["neo soul", "jazz"] },
  foil: { name: "Muddy Waters", score: 0.34, why: "same genre (blues), opposite corner", tags: ["delta blues", "chicago blues"] },
};

export const PLACEHOLDER_PERSONAS: Record<keyof Matches, Persona> = {
  mirror: { name: "Maya R.", instrument: "Guitar", distance: "2 km away" },
  stretch: { name: "Priya S.", instrument: "Keys", distance: "5 km away" },
  foil: { name: "Dan O.", instrument: "Harmonica", distance: "8 km away" },
};
