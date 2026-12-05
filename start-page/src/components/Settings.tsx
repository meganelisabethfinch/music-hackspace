import type { ReactNode } from "react";
import { ROOTS, type JamState, type Mode } from "../lib/jam";
import { LitButton } from "./LitButton";

const SELECT = "h-9 rounded-control border border-line bg-raised px-3 text-sm text-ink";

function Module({ label, labelId, htmlFor, readout, children }: { label: string; labelId?: string; htmlFor?: string; readout: string; children: ReactNode }) {
  return (
    <div className="rounded-panel border border-line bg-panel p-3.5 shadow-[inset_0_1px_0_rgba(255,255,255,0.04)]">
      <div className="mb-2.5 flex items-baseline justify-between gap-3">
        {htmlFor
          ? <label htmlFor={htmlFor} className="text-sm font-medium text-muted">{label}</label>
          : <span id={labelId} className="text-sm font-medium text-muted">{label}</span>}
        <span className="font-mono text-xl text-ink">{readout}</span>
      </div>
      {children}
    </div>
  );
}

export function Settings({ state, dispatch }: {
  state: JamState;
  dispatch: (a:
    | { type: "root"; value: string }
    | { type: "mode"; value: Mode }
    | { type: "length"; value: number }
    | { type: "transitions"; value: number }
    | { type: "tempo"; value: number }) => void;
}) {
  const fill = ((state.tempo - 60) / (180 - 60)) * 100;
  return (
    <div className="grid grid-cols-2 gap-3 border-t border-line pt-4">
      <Module label="Key signature" labelId="key-l" readout={`${state.root} ${state.mode}`}>
        <div role="group" aria-labelledby="key-l" className="flex items-center gap-2">
          <select id="root" aria-label="Key root" value={state.root} onChange={e => dispatch({ type: "root", value: e.target.value })} className={`${SELECT} w-24`}>
            {ROOTS.map(r => <option key={r} value={r}>{r}</option>)}
          </select>
          <div className="inline-flex overflow-hidden rounded-control border border-line">
            {(["major", "minor"] as Mode[]).map(m => (
              <LitButton
                key={m}
                lit={state.mode === m}
                pressed={state.mode === m}
                onClick={() => dispatch({ type: "mode", value: m })}
                className={`h-[34px] px-4 text-sm font-medium ${state.mode === m ? "" : "bg-panel-2 text-muted hover:text-ink"}`}
              >
                {m === "major" ? "Major" : "Minor"}
              </LitButton>
            ))}
          </div>
        </div>
      </Module>

      <Module label="Length" htmlFor="length" readout={`${state.length} min`}>
        <select id="length" value={state.length} onChange={e => dispatch({ type: "length", value: +e.target.value })} className={`${SELECT} w-full`}>
          {[1, 2, 3, 4, 5, 6].map(m => <option key={m} value={m}>{`${m} minute${m > 1 ? "s" : ""}`}</option>)}
        </select>
        <p className="mt-1.5 text-xs text-muted">Stable Audio 3 generates up to about 6 minutes.</p>
      </Module>

      <Module label="Transitions" htmlFor="transitions" readout={state.transitions ? `${state.transitions} bars` : "none"}>
        <select id="transitions" value={state.transitions} onChange={e => dispatch({ type: "transitions", value: +e.target.value })} className={`${SELECT} w-full`}>
          <option value={0}>None (one steady groove)</option>
          <option value={32}>New section every 32 bars</option>
          <option value={16}>New section every 16 bars</option>
          <option value={8}>New section every 8 bars</option>
        </select>
      </Module>

      <Module label="Tempo" htmlFor="tempo" readout={`${state.tempo} BPM`}>
        <input
          id="tempo"
          type="range"
          min={60}
          max={180}
          value={state.tempo}
          onChange={e => dispatch({ type: "tempo", value: +e.target.value })}
          style={{ ["--fill" as string]: `${fill}%` }}
        />
        <div className="flex justify-between font-mono text-xs text-muted" aria-hidden="true"><span>60</span><span>180</span></div>
      </Module>
    </div>
  );
}
