import { describe, it, expect } from "vitest";
import { initialState, reducer, sessionParams, buildPrompt, INSTRUMENTS, INSTRUMENT_IDS, exchanges, exchangesNote, TRADING, DEFAULT_BARS, phraseSeconds, tradingNote, tradingSummary, resolvedCallInstrument, startStatus, type Action, type JamState } from "../src/lib/jam";

const run = (...actions: Action[]): JamState => actions.reduce(reducer, initialState);
// What the browser sees after navigating: the query string parsed back.
const roundTrip = (s: JamState) => Object.fromEntries(new URLSearchParams(sessionParams(s).toString()));

describe("sessionParams", () => {
  const s = run(
    { type: "instrument", name: "Guitar" }, { type: "artist", name: "Oasis" }, { type: "artist", name: "Frank Sinatra" },
    { type: "tempo", value: 120 }, { type: "transitions", value: 8 }, { type: "root", value: "F#" }, { type: "mode", value: "minor" },
    { type: "length", value: 3 },
  );

  it("round-trips every field through the query string", () => {
    expect(roundTrip(s)).toEqual({
      prompt: buildPrompt(s),
      duration: "180",
      instrument: "guitar",   // the session page's id, not the display name
      artists: "Oasis,Frank Sinatra",
      genres: "Rock,Jazz",
      key: "F# minor",
      tempo: "120",
      transitions: "8",
      length: "3",
      mode: "play",           // always sent; bars and call_instrument only in call mode
    });
  });

  it("duration is length in minutes times 60, for every length", () => {
    for (const m of [1, 2, 3, 4, 5, 6]) {
      const p = roundTrip(run({ type: "length", value: m }));
      expect(p.duration).toBe(String(m * 60));
      expect(p.length).toBe(String(m));
    }
  });

  it("transitions 0 (none) is sent as 0 and the prompt says one steady groove", () => {
    const p = roundTrip(run({ type: "transitions", value: 0 }));
    expect(p.transitions).toBe("0");
    expect(p.prompt).toContain("one steady groove throughout");
  });

  it("special characters survive encoding (apostrophe, dots, commas, hash)", () => {
    const t = run(
      { type: "instrument", name: "Bass" }, { type: "searchedArtist", name: "D'Angelo" }, { type: "searchedArtist", name: "B.B. King" },
      { type: "root", value: "F#" },
    );
    const p = roundTrip(t);
    expect(p.artists).toBe("D'Angelo,B.B. King");
    expect(p.key).toBe("F# major");
    expect(p.prompt).toBe(buildPrompt(t));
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

  it("call mode: mode=call, bars, and call_instrument defaulting to the player's instrument", () => {
    const sp = sessionParams(run(...base, { type: "sessionMode", value: "call" }));
    expect(sp.get("mode")).toBe("call");
    expect(sp.get("bars")).toBe("2");   // Trading 2s is the default
    expect(sp.get("call_instrument")).toBe("guitar");
    expect(sp.get("instrument")).toBe("guitar");
  });

  it("call mode with Trading 1s (bars=1) and an explicit call instrument (Saxophone -> sax)", () => {
    const sp = sessionParams(run(...base, { type: "sessionMode", value: "call" }, { type: "bars", value: 1 }, { type: "callInstrument", name: "Saxophone" }));
    expect(Object.fromEntries(sp)).toMatchObject({ mode: "call", bars: "1", call_instrument: "sax", instrument: "guitar" });
  });

  it("the prompt is identical in both modes", () => {
    const play = run(...base);
    const call = run(...base, { type: "sessionMode", value: "call" }, { type: "bars", value: 2 }, { type: "callInstrument", name: "Trumpet" });
    expect(buildPrompt(call)).toBe(buildPrompt(play));
    expect(sessionParams(call).get("prompt")).toBe(sessionParams(play).get("prompt"));
  });

  it("START requirement is the same in call mode", () => {
    expect(startStatus(run({ type: "sessionMode", value: "call" }))).toEqual({ disabled: true, hint: "Choose what you play and an artist or a genre to start." });
    expect(startStatus(run(...base, { type: "sessionMode", value: "call" })).disabled).toBe(false);
  });
});

describe("call instrument follows the player unless overridden", () => {
  it("null follows the player and tracks changes", () => {
    let s = run({ type: "sessionMode", value: "call" });
    expect(s.callInstrument).toBeNull();
    expect(resolvedCallInstrument(s)).toBeNull();                       // nothing chosen yet
    s = reducer(s, { type: "instrument", name: "Piano" });
    expect(resolvedCallInstrument(s)).toBe("Piano");
    s = reducer(s, { type: "instrument", name: "Piano" });              // toggled off
    expect(resolvedCallInstrument(s)).toBeNull();
    s = reducer(s, { type: "instrument", name: "Bass" });
    expect(resolvedCallInstrument(s)).toBe("Bass");
  });
  it("an explicit choice is kept when the player's instrument changes", () => {
    let s = run({ type: "instrument", name: "Guitar" }, { type: "callInstrument", name: "Flute" });
    expect(resolvedCallInstrument(s)).toBe("Flute");
    s = reducer(s, { type: "instrument", name: "Drums" });
    expect(resolvedCallInstrument(s)).toBe("Flute");
    s = reducer(s, { type: "callInstrument", name: null });             // back to "Same as me"
    expect(resolvedCallInstrument(s)).toBe("Drums");
  });
  it("an explicit call instrument is sent even before the player chose one", () => {
    const s = run({ type: "sessionMode", value: "call" }, { type: "callInstrument", name: "Voice" });
    expect(resolvedCallInstrument(s)).toBe("Voice");
  });
});

describe("exchanges", () => {
  const at = (length: number, tempo: number, bars: 2 | 4) =>
    run({ type: "length", value: length }, { type: "tempo", value: tempo }, { type: "bars", value: bars });

  it("5 min, 100 BPM, 4 bars: bar 2.4 s, exchange 19.2 s, 300 / 19.2 = 15.625 -> 16", () => {
    expect(exchanges(at(5, 100, 4))).toBe(16);
  });
  it("5 min, 120 BPM, 2 bars: bar 2 s, exchange 8 s, 300 / 8 = 37.5 -> 38", () => {
    expect(exchanges(at(5, 120, 2))).toBe(38);
  });
  it("1 min, 60 BPM, 4 bars: bar 4 s, exchange 32 s, 60 / 32 = 1.875 -> 2", () => {
    expect(exchanges(at(1, 60, 4))).toBe(2);
  });
  it("never below 1", () => {
    expect(exchanges(at(1, 60, 4))).toBeGreaterThanOrEqual(1);
    expect(exchanges({ ...at(1, 60, 4), length: 0.1 })).toBe(1);
  });
  it("note text", () => {
    expect(exchangesNote(at(5, 100, 4))).toBe("About 16 exchanges over 5 min at 100 BPM.");
  });
});

describe("trading options", () => {
  it("options table: 1s, 2s, 4s with the spec descriptions; default is Trading 2s", () => {
    expect(TRADING.map(t => [t.bars, t.label])).toEqual([[1, "Trading 1s"], [2, "Trading 2s"], [4, "Trading 4s"]]);
    expect(TRADING[0].description).toBe("Echoing short licks. Quick reactions, hardest to keep up with.");
    expect(TRADING[1].description).toBe("Learning. Long enough to hear a phrase and answer it.");
    expect(TRADING[2].description).toBe("Developing an idea. The classic jazz format.");
    expect(DEFAULT_BARS).toBe(2);
    expect(initialState.bars).toBe(2);
  });
  it("phraseSeconds at 100 BPM: 1/2/4 bars -> 2.4/4.8/9.6 s", () => {
    expect([1, 2, 4].map(b => phraseSeconds(b, 100))).toEqual([2.4, 4.8, 9.6].map(x => expect.closeTo(x, 10)));
    expect(phraseSeconds(1, 120)).toBe(2);
  });
  it("explainer text follows bars and tempo, singular for 1 bar", () => {
    const at = (bars: 1 | 2 | 4, tempo: number) => run({ type: "bars", value: bars }, { type: "tempo", value: tempo });
    expect(tradingNote(at(2, 100))).toBe("2 bars each way, 4.8 s each at 100 BPM. Learning. Long enough to hear a phrase and answer it.");
    expect(tradingNote(at(1, 120))).toBe("1 bar each way, 2.0 s each at 120 BPM. Echoing short licks. Quick reactions, hardest to keep up with.");
    expect(tradingNote(at(4, 100))).toBe("4 bars each way, 9.6 s each at 100 BPM. Developing an idea. The classic jazz format.");
  });
  it("sheet summary", () => {
    expect(tradingSummary(initialState)).toBe("Trading 2s (2 bars, 4.8 s each)");
    expect(tradingSummary(run({ type: "bars", value: 1 }))).toBe("Trading 1s (1 bar, 2.4 s each)");
  });
  it("exchanges for 5 min, 100 BPM, 1 bar: exchange 4.8 s, 300 / 4.8 = 62.5 -> 63", () => {
    expect(exchanges(run({ type: "bars", value: 1 }))).toBe(63);
  });
});
