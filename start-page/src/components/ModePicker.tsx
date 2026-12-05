import { INSTRUMENTS, TRADING, resolvedCallInstrument, tradingNote, type Action, type Bars, type JamState, type SessionMode } from "../lib/jam";
import { AnimatePresence, motion } from "motion/react";
import { LitButton } from "./LitButton";

const MODES: { value: SessionMode; label: string }[] = [
  { value: "play", label: "Play along" },
  { value: "call", label: "Call and response" },
];
const PLAY_BLURB = "A backing band plays and you improvise over it.";

function Seg<T extends string | number>({ options, value, onPick, label }: {
  options: { value: T; label: string }[]; value: T; onPick: (v: T) => void; label: string;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex overflow-hidden rounded-control border border-line">
      {options.map(o => (
        <LitButton
          key={o.value}
          lit={value === o.value}
          pressed={value === o.value}
          onClick={() => onPick(o.value)}
          className={`h-9 px-4 text-sm font-medium ${value === o.value ? "" : "bg-panel-2 text-muted hover:text-ink"}`}
        >
          {o.label}
        </LitButton>
      ))}
    </div>
  );
}

const FADE = { initial: { opacity: 0, y: -4 }, animate: { opacity: 1, y: 0 }, exit: { opacity: 0 }, transition: { duration: 0.14 } };

export function ModePicker({ state, dispatch }: { state: JamState; dispatch: (a: Action) => void }) {
  const call = state.sessionMode === "call";
  return (
    <div className="pb-3">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
        <Seg label="Session mode" options={MODES} value={state.sessionMode} onPick={v => dispatch({ type: "sessionMode", value: v })} />
        <AnimatePresence initial={false}>
          {call && (
            <motion.div key="call-by" {...FADE} className="flex items-center gap-2">
              <label htmlFor="call-instrument" className="text-sm text-muted">Call played by</label>
              <select
                id="call-instrument"
                value={state.callInstrument ?? ""}
                onChange={e => dispatch({ type: "callInstrument", name: e.target.value || null })}
                className="h-9 rounded-control border border-line bg-raised px-3 text-sm text-ink"
              >
                <option value="">Same as me{state.instrument ? ` (${resolvedCallInstrument(state)})` : ""}</option>
                {Object.keys(INSTRUMENTS).map(n => <option key={n} value={n}>{n}</option>)}
              </select>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
      <AnimatePresence initial={false}>
        {call && (
          <motion.div key="trading" {...FADE} className="mt-2 flex items-center gap-2">
            <span className="text-sm text-muted">Trading</span>
            <Seg
              label="Trading"
              options={TRADING.map(t => ({ value: t.bars as Bars, label: t.label }))}
              value={state.bars}
              onPick={v => dispatch({ type: "bars", value: v })}
            />
          </motion.div>
        )}
      </AnimatePresence>
      <p className="mt-1.5 text-sm text-muted">{call ? tradingNote(state) : PLAY_BLURB}</p>
    </div>
  );
}
