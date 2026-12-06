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
  { bars: 1, label: "1 bar", description: "Echoing short licks. Quick reactions, hardest to keep up with." },
  { bars: 2, label: "2 bars", description: "Learning. Long enough to hear a phrase and answer it." },
  { bars: 4, label: "4 bars", description: "Developing an idea. The classic jazz format." },
];
export const DEFAULT_BARS: Bars = 2;
export const tradingOption = (bars: Bars) => TRADING.find(t => t.bars === bars)!;

// The one-line explainer for the selected trading option, e.g.
// "2 bars each way at 100 BPM. Learning. Long enough to hear a phrase and answer it."
export function tradingNote(s: JamState): string {
  return `${tradingSummary(s)} at ${plan(s).tempo} BPM. ${tradingOption(s.bars).description}`;
}

// Session sheet text, e.g. "2 bars each way".
export function tradingSummary(s: JamState): string {
  return `${tradingOption(s.bars).label} each way`;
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
  root: string | null;  // null: any key (the server picks one at random, the same for the backing and the calls)
  mode: Mode;
  // "play": a band plays and you improvise. "call": the AI plays a phrase, then leaves you the same number of bars.
  sessionMode: SessionMode;
  bars: Bars;
  // Any two of tempo, length and sections can be set (null = Auto); the third follows from them (see plan).
  tempo: number | null;
  length: number | null;    // minutes: one pass through all the sections (the session then loops)
  sections: number | null;  // 1..MAX_SECTIONS, each generated separately and joined by inpainted transitions
  sectionBars: number;      // bars per section (in call mode, rounded up to whole call-and-response cycles)
}

export const initialState: JamState = {
  instrument: null, artists: [], genres: [], autoGenres: {}, shownArtists: [...FEATURED], extraTags: {}, genresExpanded: false,
  root: null, mode: "major", sessionMode: "play", bars: DEFAULT_BARS, tempo: null, length: null, sections: 2, sectionBars: 16,
};

// ---- tempo, length and sections ----
// One pass of the track is sections x section bars of 4/4, so length = sections * bars * 4 beats * 60 / tempo. Any
// two settings fix the third; the tempo always goes to the model, so the loop it makes is the length we cut.
export const TEMPO_MIN = 60, TEMPO_MAX = 180, DEFAULT_TEMPO = 100, MAX_SECTIONS = 4;
export const SECTION_BARS = [8, 16, 32];
export const LENGTHS = [0.5, 1, 1.5, 2, 3, 4, 5, 6];  // minutes
export type Setting = "tempo" | "length" | "sections";

// The unit the server generates: an 8-bar loop, or one call-and-response cycle (call + reply, for each of the call
// variations: services/loops/types.py default_variations).
export function loopBars(s: JamState): number {
  return s.sessionMode === "call" ? 2 * s.bars * Math.max(2, Math.ceil(8 / (2 * s.bars))) : 8;
}
export function sectionBarsUsed(s: JamState): number {
  const unit = loopBars(s);
  return Math.ceil(s.sectionBars / unit) * unit;
}

// Which setting can't be changed because the other two decide it (null while fewer than two are set).
export function lockedSetting(s: JamState): Setting | null {
  const set = { tempo: s.tempo !== null, length: s.length !== null, sections: s.sections !== null };
  const unset = (Object.keys(set) as Setting[]).filter(k => !set[k]);
  return unset.length === 1 ? unset[0] : null;
}

export interface Plan { tempo: number; sections: number; seconds: number; derived: Setting[]; error: string }

export const formatLength = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.round(seconds % 60)).padStart(2, "0")}`;

// What will be generated. Unset settings follow from the set ones; with fewer than two set, the tempo defaults to
// DEFAULT_TEMPO and the sections to as many as fit the length (or 1).
export function plan(s: JamState): Plan {
  const bars = sectionBarsUsed(s), beats = bars * 4;
  const target = s.length === null ? null : s.length * 60;
  let tempo = s.tempo, sections = s.sections;
  const derived: Setting[] = [];
  if (tempo === null && sections !== null && target !== null) {
    tempo = Math.round(sections * beats * 60 / target);
    derived.push("tempo");
  } else if (sections === null && target !== null) {
    const t = tempo ?? DEFAULT_TEMPO;
    sections = Math.min(MAX_SECTIONS, Math.max(1, Math.round(target * t / (beats * 60))));
    derived.push("sections");
    if (tempo === null) {  // only the length set: the tempo that fits it exactly, if it's in range
      tempo = Math.min(TEMPO_MAX, Math.max(TEMPO_MIN, Math.round(sections * beats * 60 / target)));
      derived.push("tempo");
    }
  } else {
    if (tempo === null) { tempo = DEFAULT_TEMPO; derived.push("tempo"); }
    if (sections === null) { sections = 1; derived.push("sections"); }
  }
  if (s.length === null || !derived.includes("length")) derived.push("length");
  const seconds = sections * beats * 60 / tempo;
  let error = "";
  if (tempo < TEMPO_MIN || tempo > TEMPO_MAX) {
    error = `${sections} section${sections > 1 ? "s" : ""} of ${bars} bars in ${formatLength(target ?? seconds)} needs ${tempo} BPM; ` +
      `the tempo can be ${TEMPO_MIN}-${TEMPO_MAX}. Change the length, the sections or the section length.`;
  } else if (target !== null && s.sections === null && s.tempo !== null && Math.round(target * tempo / (beats * 60)) > MAX_SECTIONS) {
    error = `${formatLength(target)} at ${tempo} BPM is more than ${MAX_SECTIONS} sections of ${bars} bars. ` +
      "Pick a shorter length, a slower tempo or longer sections.";
  }
  return { tempo, sections, seconds, derived: [...new Set(derived)].filter(d => s[d] === null), error };
}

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
  // Sections (Transitions) are not asked of the model: each is generated separately as its own steady groove, and
  // the sections are joined by inpainting (services/loops/generate.py).
  parts.push("one steady groove throughout");
  // The tempo always (set, or worked out from length and sections), so the loop the model makes is the one we cut.
  // The key only if chosen: otherwise the server picks one at random and adds it (services/loops/prompts.py).
  parts.push("no lead melody", `${plan(s).tempo} BPM`);
  if (s.root) parts.push(`${s.root} ${s.mode}`);
  return parts.join(", ");
}

export function sectionsNote(s: JamState): string {
  const p = plan(s), bars = sectionBarsUsed(s);
  const what = p.sections === 1 ? `One section of ${bars} bars` : `${p.sections} sections of ${bars} bars`;
  return `${what} at ${p.tempo} BPM: ${formatLength(p.seconds)}, then it repeats.`;
}

// One exchange is a call plus a reply: 2 * bars bars. Counted over one pass of the track.
export function exchanges(s: JamState): number {
  const p = plan(s);
  return Math.max(1, Math.floor(p.sections * sectionBarsUsed(s) / (2 * s.bars)));
}

export function exchangesNote(s: JamState): string {
  return `${exchanges(s)} exchanges per pass (${formatLength(plan(s).seconds)}) at ${plan(s).tempo} BPM.`;
}

export function startStatus(s: JamState): { disabled: boolean; hint: string } {
  const missing: string[] = [];
  if (!s.instrument) missing.push("what you play");
  if (!s.artists.length && !s.genres.length) missing.push("an artist or a genre");
  if (missing.length) return { disabled: true, hint: `Choose ${joinAnd(missing)} to start.` };
  const { error } = plan(s);
  return { disabled: Boolean(error), hint: error ? "The tempo, length and sections don't fit together." : "" };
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

// Query string handed to /session when START is pressed. Lists are comma-joined; instrument ids are the session
// page's (sax, not Saxophone). The tempo, sections and section bars are the plan's (whatever was set or worked out);
// duration is one pass in seconds. key is left out when any key will do (the server picks one). mode is always
// sent; bars only in call mode (the call is always played by the player's own instrument). The prompt is the same in
// both modes.
export function sessionParams(s: JamState): URLSearchParams {
  const p = plan(s);
  const params = new URLSearchParams({
    prompt: buildPrompt(s),
    duration: String(Math.round(p.seconds)),
    instrument: INSTRUMENT_IDS[s.instrument ?? ""] ?? "",
    artists: s.artists.join(","),
    genres: s.genres.join(","),
  });
  if (s.root) params.set("key", `${s.root} ${s.mode}`);
  params.set("tempo", String(p.tempo));
  params.set("sections", String(p.sections));
  params.set("section_bars", String(sectionBarsUsed(s)));
  params.set("mode", s.sessionMode);
  if (s.sessionMode === "call") params.set("bars", String(s.bars));
  return params;
}

export type Action =
  | { type: "instrument"; name: string }
  | { type: "artist"; name: string }
  | { type: "searchedArtist"; name: string; tags?: string[] }
  | { type: "genre"; name: string }
  | { type: "genresExpanded" }
  | { type: "root"; value: string | null }
  | { type: "mode"; value: Mode }
  | { type: "sessionMode"; value: SessionMode }
  | { type: "bars"; value: Bars }
  | { type: "length"; value: number | null }
  | { type: "sections"; value: number | null }
  | { type: "sectionBars"; value: number }
  | { type: "tempo"; value: number | null };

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
    // A setting the other two decide can't be set (the page disables it): set one of those to Auto first.
    case "length": return lockedSetting(s) === "length" && a.value !== null ? s : { ...s, length: a.value };
    case "sections": return lockedSetting(s) === "sections" && a.value !== null ? s : { ...s, sections: a.value };
    case "tempo": return lockedSetting(s) === "tempo" && a.value !== null ? s : { ...s, tempo: a.value };
    case "sectionBars": return { ...s, sectionBars: a.value };
  }
}
