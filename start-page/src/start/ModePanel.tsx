import { TRADING, type Action, type Bars, type JamState, type SessionMode } from "../lib/jam";
import { Word } from "./Row";

// The start page's own wording for each trading length (jam.ts keeps the shorter notes the tests pin).
const TRADING_NOTE: Record<Bars, string> = {
  1: "The machine plays 1 bar, then you answer with the next one. Short licks and quick reactions: the hardest to keep up with.",
  2: "The machine plays 2 bars, then you answer with the next 2. Long enough to hear a phrase and answer it, so it suits learning.",
  4: "The machine plays 4 bars, then you answer with the next 4. Room to develop an idea: the classic jazz format.",
};

const MODES: { value: SessionMode; label: string; blurb: string }[] = [
  { value: "play", label: "Play along", blurb: "The band plays and you improvise over it." },
  { value: "call", label: "Call and response", blurb: "The machine plays a phrase on your instrument, the band keeps the groove, and you answer." },
];

export function ModePanel({ state, dispatch }: { state: JamState; dispatch: (a: Action) => void }) {
  return (
    <div>
      <div role="group" aria-label="Session mode" className="ro-modes">
        {MODES.map(m => (
          <button key={m.value} type="button" className="ro-mode" aria-pressed={state.sessionMode === m.value}
            onClick={() => dispatch({ type: "sessionMode", value: m.value })}>
            <span className="ro-mode-name">{m.label}</span>
            <span className="ro-mode-blurb">{m.blurb}</span>
          </button>
        ))}
      </div>
      {state.sessionMode === "call" && (
        <div className="ro-trading">
          <span id="trading-l" className="ro-label">Trading</span>
          <div role="group" aria-labelledby="trading-l" className="ro-words">
            {TRADING.map(t => <Word key={t.bars} size="sm" label={t.label} on={state.bars === t.bars} onClick={() => dispatch({ type: "bars", value: t.bars })} />)}
          </div>
          <p className="ro-note">{TRADING_NOTE[state.bars]}</p>
        </div>
      )}
    </div>
  );
}
