import { describe, it, expect } from "vitest";
import { initialState, reducer, sessionParams, buildPrompt, type Action, type JamState } from "../src/lib/jam";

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
      instrument: "Guitar",
      artists: "Oasis,Frank Sinatra",
      genres: "Rock,Jazz",
      key: "F# minor",
      tempo: "120",
      transitions: "8",
      length: "3",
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
