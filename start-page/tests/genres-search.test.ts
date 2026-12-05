import { describe, it, expect } from "vitest";
import fs from "node:fs";
import { fileURLToPath } from "node:url";
import {
  ARTISTS, GENRES, FEATURED_GENRES, initialState, reducer, band, buildPrompt, suggestGenre, shownGenres, tagsFor,
  buildSearchIndex, searchArtists, normalize, curatedNotShown, SEARCH_LIMIT, type Action,
} from "../src/lib/jam";
import { slug, artistPhoto, genrePhoto, GENRES_WITH_PHOTO } from "../src/lib/photos";

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));
const full: Record<string, string[]> = JSON.parse(fs.readFileSync(here("../public/static/start/artists.json"), "utf8"));
const expected: Record<string, string | null> = JSON.parse(fs.readFileSync(here("./fixtures/genre_expected.json"), "utf8"));
const names = Object.keys(full);

describe("genre auto-pick over the full artist list", () => {
  it("has the 23,807 artists the expectations were generated for", () => {
    expect(names.length).toBe(23807);
    expect(Object.keys(expected).length).toBe(23807);
  });
  it("suggestGenre matches genre_expected.json for ALL artists", () => {
    const mismatches = names.filter(n => suggestGenre(n, full[n]) !== expected[n]);
    console.log(`genre mismatches: ${mismatches.length} of ${names.length}`, mismatches.slice(0, 10));
    expect(mismatches.length).toBe(0);
  });
  it("keeps file order: curated 31 first, and no integer-like keys (JSON.parse would reorder those)", () => {
    expect(names.slice(0, 31).sort()).toEqual(Object.keys(ARTISTS).sort());
    expect(names.filter(n => /^(0|[1-9]\d*)$/.test(n))).toEqual([]);
    expect(names.some(n => n.includes("%22"))).toBe(false);   // URL-encoded quotes were fixed in the data
  });
  it("curated tags inside artists_full.json equal the bundled curated tags", () => {
    for (const a of Object.keys(ARTISTS)) expect(full[a], a).toEqual(ARTISTS[a]);
  });
  it("spot checks named in the brief", () => {
    expect(suggestGenre("Billy Joel", full["Billy Joel"])).toBe("Rock");
    expect(suggestGenre("Kendrick Lamar", full["Kendrick Lamar"])).toBe("Hip hop");
  });
});

describe("genres", () => {
  it("has 14 genres, 4 featured, and the four new band templates", () => {
    expect(Object.keys(GENRES).length).toBe(14);
    expect(FEATURED_GENRES).toEqual(["Bossa Nova", "Rock", "Progressive Rock", "Latin"]);
    expect(GENRES["Hip hop"]).toEqual({ keys: "dusty Rhodes chords", bass: "deep sub bass", drums: "boom bap drums" });
    expect(GENRES["Electronic"]).toEqual({ keys: "analog synth pads and arpeggios", bass: "synth bass", drums: "four-on-the-floor electronic drums" });
    expect(GENRES["Soul"]).toEqual({ keys: "Hammond organ", guitar: "clean rhythm guitar", bass: "warm electric bass", drums: "tight pocket drums" });
    expect(GENRES["Metal"]).toEqual({ guitar: "heavy distorted rhythm guitar", bass: "distorted electric bass", drums: "double kick drums" });
  });
  it("+ More shows all 14", () => {
    expect(shownGenres({ ...initialState, genresExpanded: true }).length).toBe(14);
  });
  it("Metal has no keys, so a Piano player still gets a band line", () => {
    const s = [{ type: "instrument", name: "Piano" }, { type: "genre", name: "Metal" }].reduce((st, a) => reducer(st, a as Action), initialState);
    expect(band(s)).toEqual(["heavy distorted rhythm guitar", "distorted electric bass", "double kick drums"]);
  });
});

describe("picking an artist from the full list", () => {
  it("uses the loaded tags for the prompt and the auto genre (Billy Joel -> Rock, Kendrick Lamar -> Hip hop)", () => {
    for (const [artist, genre] of [["Billy Joel", "Rock"], ["Kendrick Lamar", "Hip hop"]]) {
      let s = reducer(initialState, { type: "instrument", name: "Guitar" });
      s = reducer(s, { type: "searchedArtist", name: artist, tags: full[artist] });
      expect(s.artists).toEqual([artist]);
      expect(s.shownArtists).toContain(artist);
      expect(s.genres).toEqual([genre]);
      expect(tagsFor(s, artist)).toEqual(full[artist]);
      expect(buildPrompt(s)).toContain(`Genre: ${genre}`);
      for (const t of full[artist].slice(0, 3)) if (!t.includes("guitar")) expect(buildPrompt(s)).toContain(t);
      // toggling it off removes the auto genre again
      s = reducer(s, { type: "artist", name: artist });
      expect(s.genres).toEqual([]);
    }
  });
});

describe("artist search", () => {
  const idx = buildSearchIndex(names);

  it("is accent and case insensitive (beyonce finds Beyoncé)", () => {
    const r = searchArtists(idx, "beyonce", []);
    expect(r.some(n => n.normalize("NFC") === "Beyoncé")).toBe(true);
    expect(searchArtists(idx, "BEYONCE", [])).toEqual(r);
    expect(normalize("  Beyoncé ")).toBe("beyonce");
  });
  it("ranks prefix matches before substring matches, each group in file (popularity) order", () => {
    const pos = new Map(names.map((n, i) => [n, i]));
    for (const q of ["billy", "joel", "the b", "bob", "ma"]) {
      const r = searchArtists(idx, q, []);
      const kinds = r.map(n => (normalize(n).startsWith(normalize(q)) ? 0 : 1));
      expect(kinds, q).toEqual([...kinds].sort());                                   // all prefix matches before substring ones
      for (const kind of [0, 1]) {
        const group = r.filter((_, i) => kinds[i] === kind).map(n => pos.get(n)!);
        expect(group, `${q} group ${kind}`).toEqual([...group].sort((x, y) => x - y)); // popularity order, not alphabetical
      }
    }
    const m = searchArtists(idx, "joel", []);
    expect(new Set(m.map(n => (normalize(n).startsWith("joel") ? 0 : 1))).size).toBe(2); // both groups really occur here
  });
  it("puts well-known artists near the top", () => {
    expect(searchArtists(idx, "billy", []).slice(0, 5)).toContain("Billy Joel");
    expect(searchArtists(idx, "the b", []).slice(0, 5)).toContain("The Beatles");
    expect(searchArtists(idx, "bob", []).slice(0, 10)).toContain("Bob Dylan");
    console.log("billy:", searchArtists(idx, "billy", []).slice(0, 5), "| the b:", searchArtists(idx, "the b", []).slice(0, 5), "| bob:", searchArtists(idx, "bob", []).slice(0, 10));
  });
  it("caps at 30 results", () => {
    expect(searchArtists(idx, "the", []).length).toBe(30);
    expect(searchArtists(idx, "an", []).length).toBe(30);
  });
  it("returns nothing below 2 characters (the UI falls back to the curated list)", () => {
    expect(searchArtists(idx, "", [])).toEqual([]);
    expect(searchArtists(idx, "b", [])).toEqual([]);
    expect(searchArtists(idx, " b ", [])).toEqual([]);
    const curated = curatedNotShown(initialState);
    expect(curated.length).toBe(Object.keys(ARTISTS).length - 3);
    expect(curated).not.toContain("Oasis");
    expect(curated).toEqual([...curated].sort());
  });
  it("excludes artists that already have a pad", () => {
    expect(searchArtists(idx, "oasis", ["Oasis"])).not.toContain("Oasis");
    expect(searchArtists(idx, "oasis", [])).toContain("Oasis");
  });
  it("is fast enough per keystroke on the full list", () => {
    const t = performance.now();
    for (let i = 0; i < 200; i++) searchArtists(idx, ["bi", "bil", "bill", "billy"][i % 4], []);
    const per = (performance.now() - t) / 200;
    console.log(`search: ${per.toFixed(2)} ms per query over ${names.length} artists`);
    expect(per).toBeLessThan(10);
  });
});

describe("photos", () => {
  it("slug rule", () => {
    expect(slug("B.B. King")).toBe("b-b-king");
    expect(slug("D'Angelo")).toBe("d-angelo");
    expect(slug("Progressive Rock")).toBe("progressive-rock");
    expect(slug("Neo-soul")).toBe("neo-soul");
  });
  it("every curated artist and every listed genre photo file exists", () => {
    for (const a of Object.keys(ARTISTS)) {
      expect(artistPhoto(a), a).toBeTruthy();
      expect(fs.existsSync(here(`../public${artistPhoto(a)}`)), a).toBe(true);
    }
    for (const g of GENRES_WITH_PHOTO) expect(fs.existsSync(here(`../public${genrePhoto(g)}`)), g).toBe(true);
    expect([...GENRES_WITH_PHOTO].sort()).toEqual(Object.keys(GENRES).sort());   // all 14 genres have a photo
    expect(artistPhoto("Billy Joel")).toBeNull();
  });
});
