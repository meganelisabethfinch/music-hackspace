import { useState, type ReactNode } from "react";
import {
  MAX_SECTIONS, ROOTS, SECTION_BARS, TEMPO_MAX, TEMPO_MIN, formatLength, lockedSetting, plan, sectionBarsUsed,
  type Action, type JamState, type Mode,
} from "../lib/jam";
import { Word } from "./Row";

const CREDITS_PER_GENERATION = 8;  // Stable Audio 3 on the Stability API, text-to-audio and inpaint alike

// Key, tempo and length side by side, one control each; the values themselves are read on the line above. Sections
// and section length (rarely needed) sit behind "Song structure". Any two of tempo, length and sections decide the
// third (jam.ts plan), so the one they decide is disabled.

function Column({ label, labelId, children }: { label: string; labelId: string; children: ReactNode }) {
  return (
    <div className="ro-col" role="group" aria-labelledby={labelId}>
      <div id={labelId} className="ro-col-head">{label}</div>
      {children}
    </div>
  );
}

function StepIcon({ plus }: { plus?: boolean }) {
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden>
      <path d={plus ? "M2 7h10M7 2v10" : "M2 7h10"} stroke="currentColor" strokeWidth="1.75" strokeLinecap="square" />
    </svg>
  );
}

export function SettingsPanel({ state, dispatch }: { state: JamState; dispatch: (a: Action) => void }) {
  const [structureOpen, setStructureOpen] = useState(false);
  const p = plan(state);
  const locked = lockedSetting(state);
  const fill = ((Math.min(TEMPO_MAX, Math.max(TEMPO_MIN, p.tempo)) - TEMPO_MIN) / (TEMPO_MAX - TEMPO_MIN)) * 100;
  const tempoAuto = state.tempo === null;

  // Length is the song structure at your tempo: the stepper adds or removes a section, never changes the tempo. Each
  // section is one generation, and with two or more each also gets a transition (services/loops/generate.py).
  const bars = sectionBarsUsed(state);
  const setSections = (n: number) => {
    if (state.length !== null) dispatch({ type: "length", value: null });  // a fixed length would bend the tempo
    dispatch({ type: "sections", value: n });
  };
  const generations = p.sections === 1 ? 1 : 2 * p.sections;
  const cost = `${p.sections === 1 ? "1 section" : `${p.sections} sections`}, ${generations * CREDITS_PER_GENERATION} credits` +
    (state.sessionMode === "call" ? " plus the calls" : "");

  return (
    <div>
      <div className="ro-settings">
        <Column label="Key" labelId="key-l">
          <Word size="sm" label="Any" on={!state.root} onClick={() => dispatch({ type: "root", value: null })} />
          <div className="ro-keygrid">
            {ROOTS.map(r => <Word key={r} size="sm" label={r} on={state.root === r} onClick={() => dispatch({ type: "root", value: r })} />)}
          </div>
          <div className="ro-words ro-words-tight">
            {(["major", "minor"] as Mode[]).map(m => (
              <Word key={m} size="sm" label={m === "major" ? "Major" : "Minor"} on={Boolean(state.root) && state.mode === m}
                disabled={!state.root} onClick={() => dispatch({ type: "mode", value: m })} />
            ))}
          </div>
        </Column>

        <Column label="Tempo" labelId="tempo-l">
          <Word size="sm" label="Auto" on={tempoAuto} disabled={locked === "tempo"}
            onClick={() => dispatch({ type: "tempo", value: tempoAuto ? p.tempo : null })} />
          <input id="tempo" type="range" min={TEMPO_MIN} max={TEMPO_MAX} aria-labelledby="tempo-l"
            aria-valuetext={p.anyTempo ? `Auto (${p.tempo} BPM)` : `${p.tempo} BPM`} className={`ro-slider${tempoAuto ? " is-auto" : ""}`}
            value={Math.min(TEMPO_MAX, Math.max(TEMPO_MIN, p.tempo))} disabled={locked === "tempo"}
            onChange={e => dispatch({ type: "tempo", value: +e.target.value })}
            style={{ ["--fill" as string]: tempoAuto ? "0%" : `${fill}%` }} />
          <div className="ro-scale" aria-hidden><span>{TEMPO_MIN}</span><span>{TEMPO_MAX} BPM</span></div>
          {locked === "tempo" && <p className="ro-note">Set by the length and the song structure.</p>}
        </Column>

        <Column label="Length" labelId="length-l">
          <div className="ro-stepper">
            <button type="button" aria-label="Shorter: one section fewer" disabled={p.sections <= 1}
              onClick={() => setSections(p.sections - 1)}><StepIcon /></button>
            <output aria-live="polite">{formatLength(p.seconds)}</output>
            <button type="button" aria-label="Longer: one section more" disabled={p.sections >= MAX_SECTIONS}
              onClick={() => setSections(p.sections + 1)}><StepIcon plus /></button>
          </div>
          <p className="ro-note">{cost}. One pass; the session then loops.</p>
        </Column>
      </div>

      <div className="ro-structure">
        <span className="ro-structure-text">
          Song structure: {p.sections === 1 ? "1 section" : `${p.sections} sections`} of {bars} bars, then it repeats.
        </span>
        <button type="button" className="ro-more" aria-expanded={structureOpen} aria-controls="structure-p"
          onClick={() => setStructureOpen(o => !o)}>
          {structureOpen ? "Done" : "Change"}
        </button>
      </div>
      {structureOpen && (
        <div id="structure-p" className="ro-structure-p">
          <div role="group" aria-labelledby="sections-l" className="ro-words ro-words-tight">
            <span id="sections-l" className="ro-inline-label">Sections</span>
            <Word size="sm" label="Auto" on={state.sections === null} onClick={() => dispatch({ type: "sections", value: null })} />
            {Array.from({ length: MAX_SECTIONS }, (_, i) => i + 1).map(n => (
              <Word key={n} size="sm" label={String(n)} on={state.sections === n} disabled={locked === "sections"}
                onClick={() => dispatch({ type: "sections", value: n })} />
            ))}
          </div>
          <div role="group" aria-labelledby="bars-l" className="ro-words ro-words-tight">
            <span id="bars-l" className="ro-inline-label">Each section</span>
            {SECTION_BARS.map(b => (
              <Word key={b} size="sm" label={`${b} bars`} on={state.sectionBars === b} onClick={() => dispatch({ type: "sectionBars", value: b })} />
            ))}
          </div>
          <p className="ro-note">Each section is generated separately and joined with a transition. More sections make a longer, more varied track.</p>
        </div>
      )}

      {p.error && <p className="ro-error" role="status">{p.error}</p>}
    </div>
  );
}
