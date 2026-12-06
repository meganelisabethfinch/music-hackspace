import { describe, it, expect } from "vitest";
import { initialState, reducer, sessionParams, promptSettings, INSTRUMENTS, INSTRUMENT_IDS, exchanges, exchangesNote, TRADING, DEFAULT_BARS, tradingNote, tradingSummary, startStatus, plan, anyTempo, lockedSetting, sectionsNote, sectionBarsUsed, SECTION_BARS, type Action, type JamState } from "../src/lib/jam";

const run = (...actions: Action[]): JamState => actions.reduce(reducer, initialState);
// The arithmetic tests below are written for 2 sections of 16 bars (the defaults are 1 section of 8 bars).
const TWO_BY_16: JamState = { ...initialState, sections: 2, sectionBars: 16 };
const run16 = (...actions: Action[]): JamState => actions.reduce(reducer, TWO_BY_16);
// What the browser sees after navigating: the query string parsed back.
const roundTrip = (s: JamState) => Object.fromEntries(new URLSearchParams(sessionParams(s).toString()));

describe("sessionParams", () => {
  const s = run(
    { type: "instrument", name: "Guitar" }, { type: "artist", name: "Oasis" }, { type: "artist", name: "Frank Sinatra" },
    { type: "tempo", value: 120 }, { type: "sections", value: 3 }, { type: "root", value: "F#" }, { type: "mode", value: "minor" },
    { type: "sectionBars", value: 16 },
  );

  it("round-trips every field through the query string", () => {
    expect(roundTrip(s)).toEqual({
      duration: "96",         // 3 sections x 16 bars x 4 beats at 120 BPM
      instrument: "guitar",   // the session page's id, not the display name
      artists: "Oasis,Frank Sinatra",
      genres: "Rock,Jazz",
      key: "F# minor",
      tempo: "120",
      sections: "3",
      section_bars: "16",
      mode: "play",           // always sent; bars only in call mode
      seed: String(s.seed),   // so the prompt (and any random key) shown here is the one the loop is made from
    });
  });

  it("no prompt is sent (the server writes it); any key: no key sent, the tempo always", () => {
    const p = roundTrip(run({ type: "instrument", name: "Guitar" }, { type: "genre", name: "Jazz" }));
    expect(p.prompt).toBeUndefined();
    expect(p.key).toBeUndefined();
    expect(p.tempo).toBe(String(anyTempo(initialState.seed)));  // tempo Any: the one picked, always sent
  });

  it("the prompt preview asks with the same settings as START", () => {
    const s = run({ type: "instrument", name: "Saxophone" }, { type: "genre", name: "Jazz" }, { type: "root", value: "Eb" });
    expect(promptSettings(s)).toEqual({ instrument: "sax", artists: "", genres: "Jazz", key: "Eb major",
      tempo: String(plan(s).tempo), seed: String(s.seed) });
    expect(promptSettings(initialState).key).toBe("");  // any key: the server picks it from the seed
  });

  it("special characters survive encoding (apostrophe, dots, commas, hash)", () => {
    const t = run(
      { type: "instrument", name: "Bass" }, { type: "searchedArtist", name: "D'Angelo" }, { type: "searchedArtist", name: "B.B. King" },
      { type: "root", value: "F#" },
    );
    const p = roundTrip(t);
    expect(p.artists).toBe("D'Angelo,B.B. King");
    expect(p.key).toBe("F# major");
  });

  it("empty lists are present as empty strings", () => {
    const p = roundTrip(run({ type: "instrument", name: "Piano" }));
    expect(p.artists).toBe("");
    expect(p.genres).toBe("");
  });
});

describe("session mode", () => {
  const base = [{ type: "instrument", name: "Guitar" }, { type: "artist", name: "Oasis" }] as Action[];

  it("every instrument maps to a session id", () => {
    expect(Object.keys(INSTRUMENT_IDS).sort()).toEqual(Object.keys(INSTRUMENTS).sort());
    const want: Record<string, string> = { Guitar: "guitar", Piano: "piano", Bass: "bass", Drums: "drums", Saxophone: "sax", Trumpet: "trumpet", Voice: "voice", Violin: "violin", Flute: "flute" };
    for (const [name, id] of Object.entries(want)) expect(roundTrip(run({ type: "instrument", name }))).toMatchObject({ instrument: id });
  });

  it("play mode: mode=play and no bars or call_instrument", () => {
    const sp = sessionParams(run(...base));
    expect(sp.get("mode")).toBe("play");
    expect(sp.has("bars")).toBe(false);
    expect(sp.has("call_instrument")).toBe(false);
  });

  it("call mode: mode=call and bars (2 bars default), instrument is the player's, no call_instrument", () => {
    const sp = sessionParams(run(...base, { type: "sessionMode", value: "call" }));
    expect(sp.get("mode")).toBe("call");
    expect(sp.get("bars")).toBe("2");   // 2 bars is the default
    expect(sp.get("instrument")).toBe("guitar");
    expect(sp.has("call_instrument")).toBe(false);
  });

  it("call mode with 1 bar sends bars=1", () => {
    const sp = sessionParams(run(...base, { type: "sessionMode", value: "call" }, { type: "bars", value: 1 }));
    expect(Object.fromEntries(sp)).toMatchObject({ mode: "call", bars: "1", instrument: "guitar" });
  });

  it("START requirement is the same in call mode", () => {
    expect(startStatus(run({ type: "sessionMode", value: "call" }))).toEqual({ disabled: true, hint: "Choose what you play and an artist or a genre to start." });
    expect(startStatus(run(...base, { type: "sessionMode", value: "call" })).disabled).toBe(false);
  });
});

describe("tempo, length and sections", () => {
  it("defaults: 1 section of 8 bars at any tempo, nothing locked", () => {
    expect(initialState).toMatchObject({ sections: 1, sectionBars: 8, tempo: null });
    expect(plan(initialState)).toMatchObject({ sections: 1, error: "", anyTempo: true });
    expect(lockedSetting(initialState)).toBeNull();
  });
  it("tempo Any: picked from the seed (75-130 BPM, the same each time), and the length agrees with it exactly", () => {
    const tempos = new Set<number>();
    for (let seed = 0; seed < 300; seed++) {
      const s = { ...initialState, seed }, p = plan(s);
      expect(p.tempo).toBe(anyTempo(seed));
      expect(Number.isInteger(p.tempo) && p.tempo >= 75 && p.tempo <= 130).toBe(true);
      expect(p.seconds).toBeCloseTo(p.sections * 8 * 4 * 60 / p.tempo, 9);  // bars x beats at that tempo
      tempos.add(p.tempo);
    }
    expect(tempos.size).toBeGreaterThan(40);  // spread over the range
    const set = run({ type: "tempo", value: 120 });
    expect(plan(set)).toMatchObject({ tempo: 120, anyTempo: false });  // a chosen tempo isn't Any
    expect(plan(run({ type: "length", value: 1 })).anyTempo).toBe(false);  // nor one that fits the length
  });
  it("length + sections -> tempo: 2 x 16 bars in 1 min is 128 BPM, and the tempo is locked", () => {
    const s = run16({ type: "length", value: 1 });
    expect(plan(s)).toMatchObject({ tempo: 128, sections: 2, seconds: 60, error: "" });
    expect(lockedSetting(s)).toBe("tempo");
    expect(reducer(s, { type: "tempo", value: 90 })).toBe(s);  // locked: ignored
  });
  it("length + tempo -> sections: 2 min at 120 BPM with 16-bar sections is 3.75 -> 4", () => {
    const s = run16({ type: "sections", value: null }, { type: "tempo", value: 120 }, { type: "length", value: 2 });
    expect(plan(s)).toMatchObject({ tempo: 120, sections: 4, error: "" });
    expect(lockedSetting(s)).toBe("sections");
  });
  it("tempo + sections -> length", () => {
    const s = run16({ type: "tempo", value: 120 }, { type: "sections", value: 1 });
    expect(plan(s).seconds).toBe(32);
    expect(lockedSetting(s)).toBe("length");
  });
  it("a tempo out of range is an error and START is off: 4 x 16 bars in 1 min needs 256 BPM", () => {
    const s = run16({ type: "instrument", name: "Guitar" }, { type: "genre", name: "Jazz" }, { type: "sections", value: 4 }, { type: "length", value: 1 });
    expect(plan(s).tempo).toBe(256);
    expect(plan(s).error).toMatch(/needs 256 BPM/);
    expect(startStatus(s).disabled).toBe(true);
  });
  it("only the length set: sections that fit at the picked tempo, then the tempo that makes it exact", () => {
    const seen = new Set<number>();
    for (let seed = 0; seed < 40; seed++) {
      const s = { ...run16({ type: "sections", value: null }, { type: "length", value: 1 }), seed };
      const fit = Math.round(anyTempo(seed) / 64);  // 16-bar sections (64 beats) in one minute at the picked tempo
      expect(plan(s)).toMatchObject({ sections: fit, tempo: fit * 64, seconds: 60 });
      seen.add(fit);
    }
    expect(seen).toEqual(new Set([1, 2]));  // both happen
  });
  it("every section length fits any trading: 4-bar trading in 8 bars is one exchange (4 bars call, 4 bars you)", () => {
    for (const bars of [1, 2, 4] as const)
      for (const sectionBars of SECTION_BARS) {  // every choice fits whole exchanges
        const s = run({ type: "sessionMode", value: "call" }, { type: "bars", value: bars }, { type: "sectionBars", value: sectionBars });
        expect(sectionBarsUsed(s)).toBe(sectionBars);
      }
  });
  it("call mode sends the section length as chosen (4-bar trading, 8-bar sections: one exchange each)", () => {
    const s = run16({ type: "sessionMode", value: "call" }, { type: "bars", value: 4 }, { type: "sectionBars", value: 8 });
    expect(sessionParams(s).get("section_bars")).toBe("8");
  });
});

describe("exchanges", () => {
  it("per pass: 2 sections x 16 bars of 2-bar trading is 8 exchanges", () => {
    const s = run16({ type: "sessionMode", value: "call" });
    expect(exchanges(s)).toBe(8);
    expect(exchangesNote(reducer(s, { type: "tempo", value: 100 }))).toBe("8 exchanges per pass (1:17) at 100 BPM.");
    expect(exchangesNote(s)).toMatch(/^8 exchanges per pass \(\d:\d\d\)\.$/);  // tempo Any: no BPM
  });
});

describe("trading options", () => {
  it("options table: 1/2/4 bars with the spec descriptions; default is 2 bars", () => {
    expect(TRADING.map(t => [t.bars, t.label])).toEqual([[1, "1 bar"], [2, "2 bars"], [4, "4 bars"]]);
    expect(TRADING[0].description).toBe("Echoing short licks. Quick reactions, hardest to keep up with.");
    expect(TRADING[1].description).toBe("Learning. Long enough to hear a phrase and answer it.");
    expect(TRADING[2].description).toBe("Developing an idea. The classic jazz format.");
    expect(DEFAULT_BARS).toBe(2);
    expect(initialState.bars).toBe(2);
  });
  it("explainer text says who plays when, singular for 1 bar, and no tempo", () => {
    const at = (bars: 1 | 2 | 4, tempo: number) => run({ type: "bars", value: bars }, { type: "tempo", value: tempo });
    expect(tradingNote(at(2, 100))).toBe("The machine plays 2 bars, then you answer with the next 2. Learning. Long enough to hear a phrase and answer it.");
    expect(tradingNote(at(1, 120))).toBe("The machine plays 1 bar, then you answer with the next one. Echoing short licks. Quick reactions, hardest to keep up with.");
    expect(tradingNote(at(4, 100))).toBe("The machine plays 4 bars, then you answer with the next 4. Developing an idea. The classic jazz format.");
    expect(tradingNote(at(2, 140))).not.toMatch(/BPM/);
  });
  it("sheet summary", () => {
    expect(tradingSummary(initialState)).toBe("2 bars each way");
    expect(tradingSummary(run({ type: "bars", value: 1 }))).toBe("1 bar each way");
  });
  it("exchanges for 1-bar trading: 2 sections x 16 bars / 2 = 16", () => {
    expect(exchanges(run16({ type: "bars", value: 1 }))).toBe(16);
  });
});
