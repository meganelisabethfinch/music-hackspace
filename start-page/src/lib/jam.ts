// Pure jam-session logic ported from the legacy single-file mock. No DOM, no React.
// State is passed in explicitly and every update returns a new state object.
import artistTags_ from "../data/artist_tags.json";

export const ARTISTS: Record<string, string[]> = artistTags_;
export const FEATURED = ["Ed Sheeran", "Oasis", "Frank Sinatra"];

type BandParts = { keys?: string; guitar?: string; bass?: string; drums?: string };
export type Family = "keys" | "guitar" | "bass" | "drums";

export const GENRES: Record<string, BandParts> = {
  "Bossa Nova": { guitar: "nylon guitar comping", bass: "upright bass", drums: "light bossa percussion" },
  "Rock": { guitar: "crunchy rhythm guitar", bass: "electric bass", drums: "driving drums" },
  "Progressive Rock": { keys: "analog synth pads", guitar: "clean arpeggiated guitar", bass: "melodic electric bass", drums: "dynamic drums with odd-meter fills" },
  "Latin": { keys: "piano montuno", guitar: "tres guitar", bass: "baby bass", drums: "congas and timbales" },
  "Jazz": { keys: "comping piano chords", bass: "walking upright bass", drums: "brushed drums" },
  "Blues": { keys: "Hammond organ comping", guitar: "shuffle rhythm guitar", bass: "electric bass", drums: "shuffle drums" },
  "Funk": { keys: "clavinet", guitar: "muted rhythm guitar", bass: "slap bass", drums: "crisp tight drums" },
  "Neo-soul": { keys: "Rhodes electric piano chords", bass: "deep bass", drums: "laid-back drums" },
  "Pop": { keys: "piano chords", guitar: "acoustic guitar strumming", bass: "electric bass", drums: "pop drums" },
  "Reggae": { keys: "organ bubble", guitar: "offbeat skank guitar", bass: "deep bass", drums: "one drop drums" },
  "Hip hop": { keys: "dusty Rhodes chords", bass: "deep sub bass", drums: "boom bap drums" },
  "Electronic": { keys: "analog synth pads and arpeggios", bass: "synth bass", drums: "four-on-the-floor electronic drums" },
  "Soul": { keys: "Hammond organ", guitar: "clean rhythm guitar", bass: "warm electric bass", drums: "tight pocket drums" },
  "Metal": { guitar: "heavy distorted rhythm guitar", bass: "distorted electric bass", drums: "double kick drums" },
};
export const FEATURED_GENRES = ["Bossa Nova", "Rock", "Progressive Rock", "Latin"];

// Artist tag keyword -> genre weight. Order = tie-break priority (earlier wins a tie). A single matching tag is enough
// to suggest a genre (score >= 1). Ported from the reference simulation genre_sim.py (NEW rules).
const GENRE_RULES: [string, [string, number][]][] = [
  ["Progressive Rock", [["prog", 3]]],
  ["Metal", [["metal", 3], ["thrash", 3], ["metalcore", 3], ["deathcore", 3], ["djent", 3]]],
  ["Hip hop", [["hip hop", 2], ["rap", 2], ["trap", 2], ["boom bap", 3], ["grime", 2]]],
  ["Jazz", [["big band", 2], ["jazz", 1], ["bop", 1], ["swing", 1], ["lounge", 1]]],
  ["Blues", [["blues", 1]]],
  ["Funk", [["funk", 2]]],
  ["Neo-soul", [["neo soul", 3], ["neo-soul", 3], ["soul", 1]]],
  ["Soul", [["soul", 1], ["r&b", 2], ["rhythm and blues", 2], ["motown", 2], ["gospel", 1]]],
  ["Bossa Nova", [["bossa", 3], ["brazil", 2]]],
  ["Latin", [["latin", 2], ["salsa", 2], ["cuban", 2]]],
  ["Reggae", [["reggae", 3], ["dub", 1], ["ska", 1]]],
  ["Electronic", [["electronic", 2], ["electronica", 2], ["electro", 2], ["house", 2], ["techno", 3], ["trance", 3],
    ["edm", 3], ["dubstep", 3], ["drum and bass", 3], ["dance", 1], ["ambient", 1], ["idm", 3], ["synth", 1]]],
  ["Rock", [["rock", 1], ["britpop", 1], ["punk", 1], ["grunge", 1]]],
  ["Pop", [["pop", 1], ["folk", 2], ["country", 1], ["acoustic", 1]]],
];

export function suggestGenreFromTags(tags: string[]): string | null {
  let best: string | null = null, bestScore = 0;
  for (const [genre, rules] of GENRE_RULES) {
    let score = 0;
    for (const tag of tags) {
      if (tag === "rhythm and blues" && genre === "Blues") continue;                        // R&B is not blues
      if (genre === "Rock" && (tag.includes("prog") || tag.includes("metal"))) continue;    // those count for their own genres
      if (genre === "Soul" && (tag.includes("neo") || (tag.includes("blues") && tag !== "rhythm and blues"))) continue; // neo soul, soul-blues
      const hit = rules.filter(([kw]) => tag.includes(kw)).map(([, w]) => w);
      if (hit.length) score += Math.max(...hit);               // one match per tag
    }
    if (score > bestScore) { best = genre; bestScore = score; }
  }
  return best;
}

// Tags for an artist: curated hand-cleaned tags first, otherwise tags carried in from the full artist list.
export function suggestGenre(artist: string, tags?: string[]): string | null {
  return suggestGenreFromTags(tags ?? ARTISTS[artist] ?? []);
}

export const DEFAULT_BAND: BandParts = { keys: "piano chords", bass: "electric bass", drums: "drums" };
export const INSTRUMENTS: Record<string, { family?: Family; kw: string }> = {
  Guitar: { family: "guitar", kw: "guitar" }, Piano: { family: "keys", kw: "piano" }, Bass: { family: "bass", kw: "bass" },
  Drums: { family: "drums", kw: "drum" }, Saxophone: { kw: "sax" }, Trumpet: { kw: "trumpet" }, Voice: { kw: "vocal" },
  Violin: { kw: "violin" }, Flute: { kw: "flute" },
};
const FAMILIES: Family[] = ["keys", "guitar", "bass", "drums"];
export const ROOTS = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];
const MAX_TAGS = 10;

export type Mode = "major" | "minor";
export type SessionMode = "play" | "call";
export type Bars = 1 | 2 | 4;

// Call and response is "trading": the call and the reply are each this many bars.
export const TRADING: { bars: Bars; label: string; description: string }[] = [
  { bars: 1, label: "Trading 1s", description: "Echoing short licks. Quick reactions, hardest to keep up with." },
  { bars: 2, label: "Trading 2s", description: "Learning. Long enough to hear a phrase and answer it." },
  { bars: 4, label: "Trading 4s", description: "Developing an idea. The classic jazz format." },
];
export const DEFAULT_BARS: Bars = 2;
export const tradingOption = (bars: Bars) => TRADING.find(t => t.bars === bars)!;

// Seconds one call (or one reply) lasts: bars of 4 beats at the tempo.
export function phraseSeconds(bars: number, tempo: number): number {
  return bars * 4 * 60 / tempo;
}

// The one-line explainer for the selected trading option, e.g.
// "2 bars each way, 4.8 s each at 100 BPM. Learning. Long enough to hear a phrase and answer it."
export function tradingNote(s: JamState): string {
  return `${s.bars} ${s.bars === 1 ? "bar" : "bars"} each way, ${phraseSeconds(s.bars, s.tempo).toFixed(1)} s each at ${s.tempo} BPM. ${tradingOption(s.bars).description}`;
}

// Session sheet text, e.g. "Trading 2s (2 bars, 4.8 s each)".
export function tradingSummary(s: JamState): string {
  return `${tradingOption(s.bars).label} (${s.bars} ${s.bars === 1 ? "bar" : "bars"}, ${phraseSeconds(s.bars, s.tempo).toFixed(1)} s each)`;
}

// The /session page (and its metrics) know instruments by these ids.
export const INSTRUMENT_IDS: Record<string, string> = {
  Guitar: "guitar", Piano: "piano", Bass: "bass", Drums: "drums", Saxophone: "sax",
  Trumpet: "trumpet", Voice: "voice", Violin: "violin", Flute: "flute",
};
export interface JamState {
  instrument: string | null;
  artists: string[];
  genres: string[];
  // genre -> the artists that suggested it. A genre the user taps is theirs and leaves autoGenres.
  autoGenres: Record<string, string[]>;
  shownArtists: string[];
  // tags for artists picked from the full list (curated artists use ARTISTS)
  extraTags: Record<string, string[]>;
  genresExpanded: boolean;
  root: string;
  mode: Mode;
  // "play": a band plays and you improvise. "call": the AI plays a phrase, then leaves you the same number of bars.
  sessionMode: SessionMode;
  bars: Bars;
  // Who plays the call. null follows the player's instrument.
  callInstrument: string | null;
  length: number;
  transitions: number;
  tempo: number;
}

export const initialState: JamState = {
  instrument: null, artists: [], genres: [], autoGenres: {}, shownArtists: [...FEATURED], extraTags: {}, genresExpanded: false,
  root: "C", mode: "major", sessionMode: "play", bars: DEFAULT_BARS, callInstrument: null, length: 5, transitions: 16, tempo: 100,
};

export function tagsFor(s: JamState, a: string): string[] {
  return ARTISTS[a] ?? s.extraTags[a] ?? [];
}

function toggled(list: string[], v: string): string[] {
  return list.includes(v) ? list.filter(x => x !== v) : [...list, v];
}

export function toggleArtist(s: JamState, a: string): JamState {
  const artists = toggled(s.artists, a);
  const g = suggestGenre(a, tagsFor(s, a));
  if (!g) return { ...s, artists };
  let genres = s.genres;
  const autoGenres = { ...s.autoGenres };
  if (artists.includes(a)) {
    if (!genres.includes(g)) { genres = [...genres, g]; autoGenres[g] = [a]; }
    else if (autoGenres[g]) autoGenres[g] = [...autoGenres[g], a];
  } else if (autoGenres[g]) {
    autoGenres[g] = autoGenres[g].filter(x => x !== a);
    if (!autoGenres[g].length) { delete autoGenres[g]; genres = toggled(genres, g); }
  }
  return { ...s, artists, genres, autoGenres };
}

export function toggleGenre(s: JamState, g: string): JamState {
  const autoGenres = { ...s.autoGenres };
  delete autoGenres[g];
  return { ...s, genres: toggled(s.genres, g), autoGenres };
}

// Picking an artist from the "More artists" search adds its pad, then arms it.
export function pickSearchedArtist(s: JamState, a: string, tags?: string[]): JamState {
  const extraTags = tags && !ARTISTS[a] ? { ...s.extraTags, [a]: tags } : s.extraTags;
  return toggleArtist({ ...s, shownArtists: [...s.shownArtists, a], extraTags }, a);
}

export function joinAnd(a: string[]): string {
  return a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a[a.length - 1];
}

export function artistTags(s: JamState): { kept: string[]; removed: string[] } {
  const kw = s.instrument ? INSTRUMENTS[s.instrument].kw : null;
  const lists = s.artists.map(a => tagsFor(s, a));
  const kept: string[] = [], removed: string[] = [];
  for (let i = 0; lists.some(l => i < l.length); i++) {   // interleave so each artist contributes equally
    for (const l of lists) {
      const t = l[i];
      if (!t || t === "instrumental" || kept.includes(t) || removed.includes(t)) continue;
      if (kw && t.includes(kw)) removed.push(t); else kept.push(t);
    }
  }
  return { kept: kept.slice(0, MAX_TAGS), removed };
}

export function band(s: JamState): string[] {
  const fam = s.instrument ? INSTRUMENTS[s.instrument].family ?? null : null;
  const sources = s.genres.length ? s.genres.map(g => GENRES[g]) : [DEFAULT_BAND];
  const parts: Partial<Record<Family, string>> = {};
  for (const f of FAMILIES) {
    if (f === fam) continue;
    for (const src of sources) if (src[f]) { parts[f] = src[f]; break; }
  }
  if (!parts.keys && !parts.guitar) {
    parts[fam === "keys" ? "guitar" : "keys"] = fam === "keys" ? "rhythm guitar comping" : "electric piano comping";
  }
  return FAMILIES.filter(f => parts[f]).map(f => parts[f] as string);
}

export function buildPrompt(s: JamState): string {
  const g = s.genres;
  const desc = g.length ? `a ${joinAnd(g.map(x => x.toLowerCase()))} backing track` : "a backing track";
  const parts = ["TrackType: Music"];
  if (g.length) parts.push(`Genre: ${g.join(", ")}`);
  parts.push(`${desc} for a soloist to improvise over`, joinAnd(band(s)));
  const tags = artistTags(s).kept;
  if (tags.length) parts.push(tags.join(", "));
  parts.push(s.transitions ? `moving through distinct sections, changing every ${s.transitions} bars` : "one steady groove throughout");
  parts.push("no lead melody", `${s.tempo} BPM`, `${s.root} ${s.mode}`);
  return parts.join(", ");
}

export function sectionsNote(s: JamState): string {
  const barSecs = 4 * 60 / s.tempo;
  return s.transitions
    ? `About ${Math.max(1, Math.round(s.length * 60 / (barSecs * s.transitions)))} sections over ${s.length} min at ${s.tempo} BPM.`
    : "The same groove for the whole track.";
}

export function resolvedCallInstrument(s: JamState): string | null {
  return s.callInstrument ?? s.instrument;
}

// One exchange is a call plus a reply: 2 * bars bars of 4 beats.
export function exchanges(s: JamState): number {
  const barSecs = 4 * 60 / s.tempo;
  return Math.max(1, Math.round(s.length * 60 / (2 * s.bars * barSecs)));
}

export function exchangesNote(s: JamState): string {
  return `About ${exchanges(s)} exchanges over ${s.length} min at ${s.tempo} BPM.`;
}

export function startStatus(s: JamState): { disabled: boolean; hint: string } {
  const missing: string[] = [];
  if (!s.instrument) missing.push("what you play");
  if (!s.artists.length && !s.genres.length) missing.push("an artist or a genre");
  return { disabled: missing.length > 0, hint: missing.length ? `Choose ${joinAnd(missing)} to start.` : "" };
}

export function shownGenres(s: JamState): string[] {
  return s.genresExpanded ? Object.keys(GENRES) : [...new Set([...FEATURED_GENRES, ...s.genres])];
}

export function genreAutoText(s: JamState): string {
  const auto = Object.entries(s.autoGenres).map(([g, by]) => `${g} (from ${joinAnd(by)})`);
  return auto.length ? `Picked for you: ${auto.join(", ")}. Tap to change.` : "";
}

// ---- artist search ----
const strip = (x: string) => x.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
export const normalize = (x: string) => strip(x).trim();

export interface SearchIndex { names: string[]; norm: string[] }
export const SEARCH_LIMIT = 30;
export const MIN_QUERY = 2;

// Built once per data set. The names keep the order they were given in: artists_full.json is ordered curated first,
// then by popularity, and that position is the ranking. Normalised forms sit alongside so a keystroke is one pass of
// indexOf and never re-normalises the names.
export function buildSearchIndex(names: string[]): SearchIndex {
  return { names: [...names], norm: names.map(strip) };
}

// Prefix matches first, then substring matches; each group in index order (popularity); shown artists excluded; capped.
export function searchArtists(idx: SearchIndex, query: string, exclude: readonly string[], limit = SEARCH_LIMIT): string[] {
  const q = normalize(query);
  if (q.length < MIN_QUERY) return [];
  const skip = new Set(exclude);
  const prefix: string[] = [], sub: string[] = [];
  for (let i = 0; i < idx.norm.length && prefix.length < limit; i++) {
    const at = idx.norm[i].indexOf(q);
    if (at < 0 || skip.has(idx.names[i])) continue;
    if (at === 0) prefix.push(idx.names[i]);
    else if (sub.length < limit) sub.push(idx.names[i]);
  }
  return [...prefix, ...sub].slice(0, limit);
}

// Before 2 characters are typed: the curated artists that do not have a pad yet, alphabetical.
export function curatedNotShown(s: JamState): string[] {
  return Object.keys(ARTISTS).filter(a => !s.shownArtists.includes(a)).sort();
}

// Query string handed to /session when START is pressed. Lists are comma-joined; transitions is bars (0 = none);
// duration is seconds and length is minutes; instrument ids are the session page's (sax, not Saxophone).
// mode is always sent; bars and call_instrument only in call mode. The prompt is the same in both modes.
export function sessionParams(s: JamState): URLSearchParams {
  const params = new URLSearchParams({
    prompt: buildPrompt(s),
    duration: String(s.length * 60),
    instrument: INSTRUMENT_IDS[s.instrument ?? ""] ?? "",
    artists: s.artists.join(","),
    genres: s.genres.join(","),
    key: `${s.root} ${s.mode}`,
    tempo: String(s.tempo),
    transitions: String(s.transitions),
    length: String(s.length),
    mode: s.sessionMode,
  });
  if (s.sessionMode === "call") {
    params.set("bars", String(s.bars));
    params.set("call_instrument", INSTRUMENT_IDS[resolvedCallInstrument(s) ?? ""] ?? "");
  }
  return params;
}

export type Action =
  | { type: "instrument"; name: string }
  | { type: "artist"; name: string }
  | { type: "searchedArtist"; name: string; tags?: string[] }
  | { type: "genre"; name: string }
  | { type: "genresExpanded" }
  | { type: "root"; value: string }
  | { type: "mode"; value: Mode }
  | { type: "sessionMode"; value: SessionMode }
  | { type: "bars"; value: Bars }
  | { type: "callInstrument"; name: string | null }
  | { type: "length"; value: number }
  | { type: "transitions"; value: number }
  | { type: "tempo"; value: number };

export function reducer(s: JamState, a: Action): JamState {
  switch (a.type) {
    case "instrument": return { ...s, instrument: s.instrument === a.name ? null : a.name };
    case "artist": return toggleArtist(s, a.name);
    case "searchedArtist": return pickSearchedArtist(s, a.name, a.tags);
    case "genre": return toggleGenre(s, a.name);
    case "genresExpanded": return { ...s, genresExpanded: !s.genresExpanded };
    case "root": return { ...s, root: a.value };
    case "mode": return { ...s, mode: a.value };
    case "sessionMode": return { ...s, sessionMode: a.value };
    case "bars": return { ...s, bars: a.value };
    case "callInstrument": return { ...s, callInstrument: a.name };
    case "length": return { ...s, length: a.value };
    case "transitions": return { ...s, transitions: a.value };
    case "tempo": return { ...s, tempo: a.value };
  }
}
