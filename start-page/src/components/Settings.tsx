import type { ReactNode } from "react";
import {
  LENGTHS, MAX_SECTIONS, ROOTS, SECTION_BARS, TEMPO_MAX, TEMPO_MIN, formatLength, lockedSetting, plan, sectionBarsUsed,
  type JamState, type Mode,
} from "../lib/jam";
import { LitButton } from "./LitButton";

const SELECT = "h-9 rounded-control border border-line bg-raised px-3 text-sm text-ink disabled:cursor-not-allowed disabled:opacity-60";

function Module({ label, labelId, htmlFor, readout, children }: {
  label: string; labelId?: string; htmlFor?: string; readout: string; children: ReactNode;
}) {
  return (
    <div className="rounded-panel border border-line bg-panel p-3 shadow-[inset_0_1px_0_rgba(255,255,255,0.04)]">
      <div className="mb-2 flex items-baseline justify-between gap-3">
        {htmlFor
          ? <label htmlFor={htmlFor} className="text-sm font-medium text-muted">{label}</label>
          : <span id={labelId} className="text-sm font-medium text-muted">{label}</span>}
        <span className="font-mono text-xl text-ink">{readout}</span>
      </div>
      {children}
    </div>
  );
}

type SettingsAction =
  | { type: "root"; value: string | null }
  | { type: "mode"; value: Mode }
  | { type: "length"; value: number | null }
  | { type: "sections"; value: number | null }
  | { type: "sectionBars"; value: number }
  | { type: "tempo"; value: number | null };

export function Settings({ state, dispatch }: { state: JamState; dispatch: (a: SettingsAction) => void }) {
  const p = plan(state);
  const locked = lockedSetting(state);
  const fill = ((Math.min(TEMPO_MAX, Math.max(TEMPO_MIN, p.tempo)) - TEMPO_MIN) / (TEMPO_MAX - TEMPO_MIN)) * 100;
  const tempoAuto = state.tempo === null;
  const unit = sectionBarsUsed(state);
  return (
    <div className="grid grid-cols-2 gap-3 border-t border-line pt-3">
      <Module label="Key signature" labelId="key-l" readout={state.root ? `${state.root} ${state.mode}` : "Any"}>
        <div role="group" aria-labelledby="key-l" className="flex items-center gap-2">
          <select id="key-root" aria-label="Key root" value={state.root ?? ""}
            onChange={e => dispatch({ type: "root", value: e.target.value || null })} className={`${SELECT} w-24`}>
            <option value="">Any</option>
            {ROOTS.map(r => <option key={r} value={r}>{r}</option>)}
          </select>
          <div className="inline-flex overflow-hidden rounded-control border border-line">
            {(["major", "minor"] as Mode[]).map(m => (
              <LitButton
                key={m}
                lit={Boolean(state.root) && state.mode === m}
                pressed={Boolean(state.root) && state.mode === m}
                disabled={!state.root}
                onClick={() => dispatch({ type: "mode", value: m })}
                className={`h-[34px] px-4 text-sm font-medium ${state.root && state.mode === m ? "" : "bg-panel-2 text-muted hover:text-ink"} disabled:cursor-not-allowed disabled:opacity-60`}
              >
                {m === "major" ? "Major" : "Minor"}
              </LitButton>
            ))}
          </div>
        </div>
      </Module>

      <Module label="Tempo" htmlFor="tempo" readout={p.anyTempo ? "Any" : `${p.tempo} BPM`}>
        <div className="flex items-center gap-3">
          <LitButton
            lit={tempoAuto}
            pressed={tempoAuto}
            disabled={locked === "tempo"}
            onClick={() => dispatch({ type: "tempo", value: tempoAuto ? p.tempo : null })}
            className={`h-[30px] shrink-0 rounded-control px-3 text-xs font-medium ${tempoAuto ? "" : "border border-line bg-panel-2 text-muted hover:text-ink"} disabled:cursor-not-allowed disabled:opacity-60`}
          >
            Any
          </LitButton>
          <input
            id="tempo"
            type="range"
            min={TEMPO_MIN}
            max={TEMPO_MAX}
            value={Math.min(TEMPO_MAX, Math.max(TEMPO_MIN, p.tempo))}
            disabled={locked === "tempo"}
            onChange={e => dispatch({ type: "tempo", value: +e.target.value })}
            className="min-w-0 flex-1 disabled:cursor-not-allowed disabled:opacity-60"
            style={{ ["--fill" as string]: `${fill}%` }}
          />
        </div>
      </Module>

      <Module label="Length" htmlFor="length" readout={formatLength(p.seconds)}>
        <select id="length" value={state.length ?? ""} disabled={locked === "length"}
          onChange={e => dispatch({ type: "length", value: e.target.value ? +e.target.value : null })} className={`${SELECT} w-full`}>
          <option value="">Auto</option>
          {LENGTHS.map(m => <option key={m} value={m}>{m < 1 ? `${m * 60} seconds` : `${m} minute${m > 1 ? "s" : ""}`}</option>)}
        </select>
      </Module>

      <Module label="Sections" htmlFor="sections" readout={String(p.sections)}>
        <select id="sections" value={state.sections ?? ""} disabled={locked === "sections"}
          onChange={e => dispatch({ type: "sections", value: e.target.value ? +e.target.value : null })} className={`${SELECT} w-full`}>
          <option value="">Auto</option>
          {Array.from({ length: MAX_SECTIONS }, (_, i) => i + 1).map(n =>
            <option key={n} value={n}>{n}</option>)}
        </select>
      </Module>

      <Module label="Section length" htmlFor="section-bars" readout={`${unit} bars`}>
        <select id="section-bars" value={state.sectionBars}
          onChange={e => dispatch({ type: "sectionBars", value: +e.target.value })} className={`${SELECT} w-full`}>
          {SECTION_BARS.map(b => <option key={b} value={b}>{`${b} bars`}</option>)}
        </select>
      </Module>

      {p.error && (  // only when START is off because of it
        <div className="flex items-center rounded-panel border border-line bg-panel p-3 text-sm">
          <p className="m-0 text-accent" role="status">{p.error}</p>
        </div>
      )}
    </div>
  );
}
