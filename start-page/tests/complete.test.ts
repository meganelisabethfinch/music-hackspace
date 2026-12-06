import { describe, it, expect } from "vitest";
import { expertVerdict, formatTime, fraction, percent, sparkPath } from "../src/complete/data";
import { PLACEHOLDER_MATCHES, PLACEHOLDER_SOUNDS_LIKE, PLACEHOLDER_SUMMARY } from "../src/complete/placeholder";

describe("complete page helpers", () => {
  it("formats times and scores", () => {
    expect(formatTime(134)).toBe("2:14");
    expect(formatTime(5)).toBe("0:05");
    expect(percent(0.817)).toBe("82%");
  });

  it("clamps fractions to the range", () => {
    expect(fraction(5, [0, 10])).toBe(0.5);
    expect(fraction(-1, [0, 10])).toBe(0);
    expect(fraction(2, [1, 1])).toBe(1);  // empty range: no division by zero
  });

  it("breaks the sparkline at gaps", () => {
    expect(sparkPath([0, 1, null, 0.5], [0, 1], 30, 10)).toBe("M0.0 10.0 L10.0 0.0 M30.0 5.0");
    expect(sparkPath([null, null], [0, 1], 30, 10)).toBe("");
  });

  it("compares to the pro range as the value is shown (2 dp)", () => {
    expect(expertVerdict(0.7799, [0.78, 0.83])).toBe("In the pro range");  // shown as 0.78
    expect(expertVerdict(0.7, [0.78, 0.83])).toBe("Below the pro range");
    expect(expertVerdict(0.9, [0.78, 0.83])).toBe("Above the pro range");
    expect(expertVerdict(0.5, null)).toBeNull();
  });
});

// The placeholders stand in for real data, so they must keep its shape (docs/player-analysis.md for /api/analyse).
describe("placeholder data", () => {
  it("has a summary for every session metric", () => {
    expect(Object.keys(PLACEHOLDER_SUMMARY.metrics)).toEqual(DEV_PAGE.metrics.map(m => m.name));
  });

  it("has /api/analyse's match shapes", () => {
    expect(Object.keys(PLACEHOLDER_MATCHES).sort()).toEqual(["foil", "mirror", "stretch"]);
    for (const m of [...PLACEHOLDER_SOUNDS_LIKE, ...Object.values(PLACEHOLDER_MATCHES)]) {
      expect(m.score).toBeGreaterThanOrEqual(0);
      expect(m.score).toBeLessThanOrEqual(1);
      expect(Array.isArray(m.tags)).toBe(true);
    }
  });
});

// Who to jam with next (analyse.ts): the session's recording, the simulated players and the path's story.
import { analyseForm, instrumentOf, liveId, pathStory, personasFor, sharedTag, takeUrl, type Analysis } from "../src/complete/analyse";

describe("who to jam with next", () => {
  it("takes the recording only from this site", () => {
    expect(takeUrl("?key=D+dorian&take=k3j9x2ab&recording=/media/takes/1.wav")).toBe("/media/takes/1.wav");
    expect(takeUrl("?recording=https://evil.example/x.wav")).toBeNull();
    expect(takeUrl("?recording=//evil.example/x.wav")).toBeNull();
    expect(takeUrl("?key=C+major")).toBeNull();
    expect(takeUrl("?take=k3j9x2ab")).toBeNull();  // the session's backing-track id, not a recording
  });

  it("sends the session's settings to /api/analyse, with its first artist as the hero", () => {
    const f = analyseForm(new Blob(["x"]), { instrument: "guitar", key: "D dorian", tempo: 100, artists: ["Miles Davis", "Bill Evans"], genres: ["Jazz"], mode: "play" });
    expect(f.get("key")).toBe("D dorian");
    expect(f.get("tempo")).toBe("100");
    expect(f.get("instrument")).toBe("guitar");
    expect(f.get("artists")).toBe("Miles Davis,Bill Evans");
    expect(f.get("hero")).toBe("Miles Davis");
    expect(f.get("genres")).toBe("Jazz");
    const bare = analyseForm(new Blob(["x"]), { instrument: "other", key: null, tempo: null, artists: [], genres: [], mode: null });
    expect([...bare.keys()]).toEqual(["audio"]);
  });

  it("gives every artist one stable, unique player", () => {
    const artists = ["A", "B", "C", "D", "E"].map(name => ({ name, tags: [] }));
    const p = personasFor(artists, "guitar");
    expect(new Set(Object.values(p).map(x => x.name)).size).toBe(5);
    expect(personasFor(artists, "guitar")).toEqual(p);
    expect(instrumentOf(["jazz", "jazz piano"], "guitar")).toBe("Keys");
    expect(instrumentOf(["jazz"], "guitar")).toBe("Guitar");
  });

  it("tells the path as keeps / adds, from what you played to the hero", () => {
    expect(sharedTag(["blues", "electric guitar"], ["blues rock", "jam band"])).toBe("blues");
    const a = {
      your_style: { tags: [{ tag: "guitar", weight: 1, source: "instrument" }, { tag: "blues", weight: 0.6, source: "notes" }, { tag: "mellow", weight: 0.3, source: "sound" }] },
      journey: { hero: "Miles Davis", steps: [
        { name: "X", tags: ["blues rock"], learn: [{ tag: "southern rock", kind: "style" }], is_hero: false },
        { name: "Y", tags: ["jazz fusion"], learn: [{ tag: "jazz fusion", kind: "style" }], is_hero: false },
        { name: "Miles Davis", tags: ["trumpet", "cool jazz"], learn: [{ tag: "cool jazz", kind: "style" }, { tag: "bebop", kind: "style" }], is_hero: true },
      ] },
    } as unknown as Analysis;
    const s = pathStory(a)!;
    expect(s.you).toEqual(["blues", "mellow"]);
    expect(s.goal).toEqual(["cool jazz", "bebop", "trumpet"]);
    expect(s.steps[0]).toEqual({ keep: "blues", add: "southern rock", first: true });
    expect(s.steps[1]).toEqual({ keep: undefined, add: "jazz fusion", first: false });
  });
});

import { playedSummary, wavSeconds } from "../src/complete/analyse";
import { DEV_PAGE, formatMetric } from "../src/complete/data";
import { mixVolumes } from "../src/complete/components/TakePlayer";

describe("how you played, from the analysis", () => {
  const analysed = (metrics: Record<string, number | null>, takeSeconds: number | null = 95) =>
    ({ your_style: { tags: [] }, metrics, takeSeconds } as unknown as Analysis);

  it("shows the analysis's metrics in the page's tiles", () => {
    const s = playedSummary(analysed({ swing: 1.6, chord_fit: 0.8, note_density: 3.4, guide_voice_leading: null }), DEV_PAGE.metrics);
    expect(Object.keys(s.metrics)).toEqual(DEV_PAGE.metrics.map(m => m.name));
    expect(s.metrics.note_density).toEqual({ mean: 3.4, curve: [] });
    expect(s.metrics.swing?.mean).toBe(1.6);
    expect(s.metrics.guide_voice_leading).toBeNull();  // not measured (e.g. no chord changes heard)
    expect(s.playedSeconds).toBe(95);
  });

  it("sends the backing track, for the chords", () => {
    const live = "0123456789abcdef0123456789abcdef";
    const form = analyseForm(new Blob(), { ...DEV_PAGE.session, file: "loops/ab12/backing.wav" }, liveId(`?live=${live}`));
    expect(form.get("backing")).toBe("loops/ab12/backing.wav");
    expect(form.get("live")).toBe(live);  // the take processed while it was played
    expect(liveId("?live=../../etc")).toBeNull();
  });

  it("the player's mixer: both full in the middle, one alone at each end", () => {
    expect(mixVolumes(0.5)).toEqual({ recording: 1, backing: 1 });
    expect(mixVolumes(0)).toEqual({ recording: 1, backing: 0 });
    expect(mixVolumes(1)).toEqual({ recording: 0, backing: 1 });
  });

  it("shows shares as percentages and the rest to 2 dp", () => {
    const m = (n: string) => DEV_PAGE.metrics.find(x => x.name === n)!;
    expect(formatMetric(m("chord_fit"), 0.804)).toBe("80%");
    expect(formatMetric(m("note_density"), 3.4)).toBe("3.40");
  });

  it("reads a WAV's length from its header", () => {
    const h = new DataView(new ArrayBuffer(44));
    [..."RIFF"].forEach((c, i) => h.setUint8(i, c.charCodeAt(0)));
    [..."WAVE"].forEach((c, i) => h.setUint8(8 + i, c.charCodeAt(0)));
    h.setUint32(28, 96000, true); // 48 kHz, mono, 16-bit
    expect(wavSeconds(h.buffer, 44 + 96000 * 2.5)).toBe(2.5);
    expect(wavSeconds(new ArrayBuffer(44), 1000)).toBeNull();
  });
});
