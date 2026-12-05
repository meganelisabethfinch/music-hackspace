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
    expect(Object.keys(PLACEHOLDER_SUMMARY.metrics)).toEqual(["chord_fit", "timing_spread", "note_density", "swing"]);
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
