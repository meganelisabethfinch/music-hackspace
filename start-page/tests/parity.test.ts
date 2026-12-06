import { describe, it, expect } from "vitest";
import fs from "node:fs";
import vm from "node:vm";
import { fileURLToPath } from "node:url";
import {
  ARTISTS, initialState, reducer, buildPrompt, artistTags, band, startStatus,
  shownGenres, genreAutoText, curatedNotShown, buildSearchIndex, searchArtists, suggestGenre, type Action, type JamState,
} from "../src/lib/jam";

// Frozen copy of the original single-file mock (the behaviour the React port must match).
const LEGACY = fileURLToPath(new URL("./fixtures/legacy-mock.html", import.meta.url));

// ---- minimal fake DOM so the legacy render() and START handler can run for real ----
class FakeEl {
  tag: string; children: FakeEl[] = []; attrs: Record<string, string> = {}; dataset: Record<string, string> = {};
  value = ""; disabled = false; _text = ""; classes = new Set<string>();
  onclick: any; oninput: any; onchange: any;
  constructor(tag: string) { this.tag = tag; }
  setAttribute(k: string, v: string) {
    this.attrs[k] = String(v);
    if (k === "class") this.classes = new Set(String(v).split(/\s+/));
    if (k.startsWith("data-")) this.dataset[k.slice(5)] = String(v);
  }
  getAttribute(k: string) { return this.attrs[k]; }
  append(...n: FakeEl[]) { this.children.push(...n); }
  set innerHTML(_v: string) { this.children = []; this._text = ""; }
  set textContent(v: string) { this._text = String(v); this.children = []; }
  get textContent() { return this._text; }
  get classList() {
    const s = this.classes;
    return { contains: (c: string) => s.has(c), add: (c: string) => { s.add(c); }, toggle: (c: string) => { s.has(c) ? s.delete(c) : s.add(c); } };
  }
  querySelectorAll(sel: string) { return this.children.filter(c => c.tag === sel); }
  focus() {}
  scrollIntoView() {}
}

function loadLegacy() {
  const html = fs.readFileSync(LEGACY, "utf8");
  const m = html.match(/<script>([\s\S]*)<\/script>/);
  if (!m) throw new Error("no script in legacy file");
  let script = m[1];
  const tail = script.lastIndexOf("init();");
  expect(tail).toBeGreaterThan(0);
  script = script.slice(0, tail) +
    "globalThis.__legacy = { state, toggleArtist, toggleGenre, buildPrompt, artistTags, band, render, init, ARTISTS };";
  const els: Record<string, FakeEl> = {};
  const document = {
    getElementById: (id: string) => (els[id] ??= new FakeEl("div")),
    createElement: (tag: string) => new FakeEl(tag),
  };
  const mode = (els["mode"] = new FakeEl("div"));
  for (const v of ["major", "minor"]) { const b = new FakeEl("button"); b.dataset.v = v; mode.append(b); }
  const ctx: any = { document };
  vm.createContext(ctx);
  vm.runInContext(script, ctx);
  return { L: ctx.__legacy, els };
}

// The legacy mock started in C major and asked for sections in the prompt. Now any key is the default and each section
// is generated on its own (always one steady groove), so the port starts from C major and the legacy prompt is
// compared with that phrase replaced. Length and transitions became tempo / length / sections (tests/params.test.ts).
const START: JamState = { ...initialState, root: "C" };
const legacyPrompt = (p: string) => p.replace(/moving through distinct sections, changing every \d+ bars/, "one steady groove throughout");

// ---- scenarios: an action sequence applied to both implementations ----
type Step = ["instrument" | "artist" | "searched" | "genre" | "root" | "mode" | "length" | "transitions" | "tempo", string | number] | ["more"];
const I = (n: string): Step => ["instrument", n];
const A = (n: string): Step => ["artist", n];
const G = (n: string): Step => ["genre", n];

const scenarios: Record<string, Step[]> = {
  "initial state": [],
  "guitar only": [I("Guitar")],
  "piano only": [I("Piano")],
  "bass only": [I("Bass")],
  "drums only": [I("Drums")],
  "saxophone only": [I("Saxophone")],
  "trumpet only": [I("Trumpet")],
  "voice only": [I("Voice")],
  "violin only": [I("Violin")],
  "flute only": [I("Flute")],
  "instrument toggled off": [I("Guitar"), I("Guitar")],
  "instrument switched": [I("Guitar"), I("Piano")],
  "single artist, no instrument": [A("Oasis")],
  "Guitar + Oasis + Frank Sinatra": [I("Guitar"), A("Oasis"), A("Frank Sinatra")],
  "Trumpet + Miles Davis (tag contains instrument)": [I("Trumpet"), A("Miles Davis")],
  "Saxophone + John Coltrane (tag contains instrument)": [I("Saxophone"), A("John Coltrane")],
  "Guitar + Jimi Hendrix (tag contains instrument)": [I("Guitar"), A("Jimi Hendrix")],
  "Piano + Herbie Hancock + Bill Evans": [I("Piano"), A("Herbie Hancock"), A("Bill Evans")],
  "Voice + Ed Sheeran": [I("Voice"), A("Ed Sheeran")],
  "artist then instrument chosen after": [A("Miles Davis"), I("Trumpet")],
  "auto genre add then remove (Pink Floyd)": [A("Pink Floyd"), A("Pink Floyd")],
  "two artists sharing auto genre, remove one": [A("Oasis"), A("Coldplay"), A("Oasis")],
  "two artists sharing auto genre, remove both": [A("Oasis"), A("Coldplay"), A("Oasis"), A("Coldplay")],
  "artist whose genre was manually picked first": [G("Rock"), A("Oasis"), A("Oasis")],
  "manual toggle overrides auto genre": [A("Oasis"), G("Rock"), A("Oasis")],
  "manual genre off then artist re-add": [A("Pink Floyd"), G("Progressive Rock"), A("Pink Floyd")],
  "genre only, jazz": [I("Piano"), G("Jazz")],
  "multiple manual genres": [I("Bass"), G("Blues"), G("Funk"), G("Reggae")],
  "genres expanded then manual pick": [["more"], G("Neo-soul"), ["more"]],
  "searched artist (Pat Metheny)": [["searched", "Pat Metheny"]],
  "searched artist then toggled off": [["searched", "Santana"], A("Santana")],
  "artist with no suggested genre": [A("Ed Sheeran"), A("Adele")],
  "many artists (tag cap)": [I("Guitar"), A("Oasis"), A("Coldplay"), A("Arctic Monkeys"), A("Radiohead"), A("Pink Floyd")],
  "key + mode": [I("Guitar"), A("Oasis"), ["root", "F#"], ["mode", "minor"]],
  "tempo extremes": [I("Drums"), G("Rock"), ["tempo", 60]],
  "tempo high": [I("Drums"), G("Rock"), ["tempo", 180]],
  "transitions 0": [I("Piano"), G("Jazz"), ["transitions", 0]],
  "transitions 8": [I("Piano"), G("Jazz"), ["transitions", 8], ["tempo", 140]],
  "transitions 32, length 1": [I("Piano"), G("Jazz"), ["transitions", 32], ["length", 1], ["tempo", 60]],
  "length 6, transitions 8, tempo 180": [I("Guitar"), A("Oasis"), ["length", 6], ["transitions", 8], ["tempo", 180]],
  "keys instrument with no keys/guitar genre": [I("Piano"), G("Bossa Nova")],
  "guitar with only keys genre": [I("Guitar"), G("Jazz")],
};

// An artist pad only exists for featured artists or ones picked via "More artists", so the first
// tap on any other artist must go through the search path (exactly as in the real UI).
function realise(steps: Step[]): Step[] {
  const shown = new Set(initialState.shownArtists);
  return steps.map((st): Step => {
    if (st[0] === "artist" && !shown.has(st[1] as string)) { shown.add(st[1] as string); return ["searched", st[1]]; }
    if (st[0] === "searched") shown.add(st[1] as string);
    return st;
  });
}

function applyNew(steps: Step[]): JamState {
  let s = START;
  for (const st of steps) {
    let a: Action;
    switch (st[0]) {
      case "instrument": a = { type: "instrument", name: st[1] as string }; break;
      case "artist": a = { type: "artist", name: st[1] as string }; break;
      case "searched": a = { type: "searchedArtist", name: st[1] as string }; break;
      case "genre": a = { type: "genre", name: st[1] as string }; break;
      case "more": a = { type: "genresExpanded" }; break;
      case "root": a = { type: "root", value: st[1] as string }; break;
      case "mode": a = { type: "mode", value: st[1] as "major" | "minor" }; break;
      case "length": continue;       // decides the tempo or sections now, not the prompt's wording
      case "transitions": continue;  // gone: sections are generated separately
      case "tempo": a = { type: "tempo", value: st[1] as number }; break;
    }
    s = reducer(s, a);
  }
  return s;
}

// What the legacy page's own handlers do for each action (copied from init/render onclick code).
function applyLegacy(L: any, steps: Step[]) {
  for (const st of steps) {
    const S = L.state;
    switch (st[0]) {
      case "instrument": S.instrument = S.instrument === st[1] ? null : st[1]; break;
      case "artist": L.toggleArtist(st[1]); break;
      case "searched": S.shownArtists.push(st[1]); L.toggleArtist(st[1]); break;
      case "genre": L.toggleGenre(st[1]); break;
      case "more": S.genresExpanded = !S.genresExpanded; break;
      case "root": S.root = st[1]; break;
      case "mode": S.mode = st[1]; break;
      case "length": S.length = +st[1]; break;
      case "transitions": S.transitions = +st[1]; break;
      case "tempo": S.tempo = +st[1]; break;
    }
  }
}

const norm = (x: unknown) => JSON.parse(JSON.stringify(x));

describe("data", () => {
  it("ARTISTS (src/data/artist_tags.json) equals the legacy embedded ARTISTS", () => {
    const { L } = loadLegacy();
    expect(norm(ARTISTS)).toEqual(norm(L.ARTISTS));
  });
  // The auto-pick rules were intentionally loosened (a single tag is enough, four new genres). Of the 31 curated
  // artists exactly these four change; everyone else must still match the legacy result.
  const CHANGED: Record<string, [string | null, string | null]> = {
    "Daft Punk": [null, "Electronic"],
    "Portishead": [null, "Electronic"],
    "James Brown": ["Funk", "Soul"],
    "Robert Glasper": [null, "Soul"],
  };
  it("suggestGenre matches legacy for every curated artist except the four intended changes", () => {
    const changed: string[] = [];
    for (const a of Object.keys(ARTISTS)) {
      const { L } = loadLegacy();
      L.toggleArtist(a);
      const legacyGenre = L.state.genres[0] ?? null;
      const now = suggestGenre(a);
      if (now !== legacyGenre) changed.push(a);
      if (CHANGED[a]) expect([legacyGenre, now], a).toEqual(CHANGED[a]);
      else expect(now, a).toBe(legacyGenre);
    }
    expect(changed.sort()).toEqual(Object.keys(CHANGED).sort());
  });
});

describe("legacy parity", () => {
  for (const [name, raw] of Object.entries(scenarios)) {
    it(name, () => {
      const steps = realise(raw);
      const { L, els } = loadLegacy();
      L.init();                      // runs the legacy init() against the fake DOM (also renders once)
      applyLegacy(L, steps);
      L.render();
      const s = applyNew(steps);

      // raw state
      expect(norm(s.artists)).toEqual(norm(L.state.artists));
      expect(norm(s.genres)).toEqual(norm(L.state.genres));
      expect(norm(s.autoGenres)).toEqual(norm(L.state.autoGenres));
      expect(Object.keys(s.autoGenres)).toEqual(Object.keys(L.state.autoGenres)); // insertion order drives the "Picked for you" text

      // prompt, tags, band
      expect(buildPrompt(s)).toBe(legacyPrompt(L.buildPrompt()));
      expect(buildPrompt(s)).toBe(legacyPrompt(els["prompt"].textContent));
      expect(norm(artistTags(s))).toEqual(norm(L.artistTags()));
      expect(norm(band(s))).toEqual(norm(L.band()));

      // rendered legacy DOM: tags, sections note, start button, hint, genre-auto line
      const tagEls = els["artist-tags"].children;
      expect(tagEls.filter(e => !e.classes.has("off")).map(e => e._text)).toEqual(artistTags(s).kept);
      expect(tagEls.filter(e => e.classes.has("off")).map(e => e._text)).toEqual(artistTags(s).removed);
      const st = startStatus(s);
      expect(st.disabled).toBe(els["start"].disabled);
      expect(st.hint).toBe(els["start-hint"].textContent);
      expect(genreAutoText(s)).toBe(els["genre-auto"].textContent);
      expect(shownGenres(s)).toEqual(els["genres"].children.filter(e => !e.classes.has("more")).map(e => e._text));
      expect(s.shownArtists).toEqual(els["artists"].children.filter(e => !e.classes.has("more")).map(e => e._text));
      expect(curatedNotShown(s)).toEqual(els["artist-list"].children.map(li => li.children[0]._text));

      // pressed states
      const pressed = (box: string) => els[box].children.filter(e => e.attrs["aria-pressed"] === "true" && !e.classes.has("more")).map(e => e._text);
      expect(pressed("artists")).toEqual(s.artists);
      expect(pressed("genres")).toEqual(shownGenres(s).filter(g => s.genres.includes(g)));
    });
  }

  // Every curated artist, picked alone with Guitar: prompt and auto-genre line identical to legacy, except the four
  // artists whose auto-pick intentionally changed (asserted explicitly below).
  const INTENDED: Record<string, { genre: string; promptGenre: string; legacyGenre: string | null }> = {
    "Daft Punk": { genre: "Electronic", promptGenre: "Genre: Electronic", legacyGenre: null },
    "Portishead": { genre: "Electronic", promptGenre: "Genre: Electronic", legacyGenre: null },
    "James Brown": { genre: "Soul", promptGenre: "Genre: Soul", legacyGenre: "Funk" },
    "Robert Glasper": { genre: "Soul", promptGenre: "Genre: Soul", legacyGenre: null },
  };
  for (const artist of Object.keys(ARTISTS)) {
    it(`curated artist ${artist}${INTENDED[artist] ? " (intended change)" : ""}`, () => {
      const { L } = loadLegacy();
      L.state.instrument = "Guitar"; L.toggleArtist(artist);
      const s = reducer(reducer(START, { type: "instrument", name: "Guitar" }), { type: "artist", name: artist });
      if (!INTENDED[artist]) {
        expect(buildPrompt(s)).toBe(legacyPrompt(L.buildPrompt()));
        expect(norm(s.autoGenres)).toEqual(norm(L.state.autoGenres));
        return;
      }
      const want = INTENDED[artist];
      expect(L.state.genres[0] ?? null).toBe(want.legacyGenre);          // legacy really did differ
      expect(s.genres).toEqual([want.genre]);
      expect(genreAutoText(s)).toBe(`Picked for you: ${want.genre} (from ${artist}). Tap to change.`);
      expect(buildPrompt(s)).toContain(want.promptGenre);
      expect(startStatus(s)).toEqual({ disabled: false, hint: "" });
    });
  }

  it("covers at least 25 scenarios", () => {
    expect(Object.keys(scenarios).length).toBeGreaterThanOrEqual(25);
  });

  it("curated search (2+ chars) returns the same artists as the legacy filter, ordering aside", () => {
    const { L, els } = loadLegacy();
    L.init();
    const idx = buildSearchIndex(Object.keys(ARTISTS));
    for (const q of ["jazz", "  MI ", "an", "zzz"]) {
      els["artist-q"].value = q;
      els["artist-q"].oninput();
      const legacy = els["artist-list"].children.map(li => li.children[0]._text);
      expect(searchArtists(idx, q, initialState.shownArtists).sort(), q).toEqual([...legacy].sort());
    }
  });
});
