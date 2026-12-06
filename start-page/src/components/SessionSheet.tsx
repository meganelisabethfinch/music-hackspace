import type { ReactNode } from "react";
import { AnimatePresence, motion } from "motion/react";
import { exchangesNote, formatLength, plan, sectionsNote, startStatus, tradingSummary, type JamState } from "../lib/jam";
import { usePrompt } from "../lib/usePrompt";
import { LitButton } from "./LitButton";

function Row({ label, note, children }: { label: string; note?: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[84px_1fr] gap-3 border-b border-line py-3 last:border-b-0">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="m-0 min-w-0">
        {children}
        {note && <p className="mt-1 text-xs text-muted">{note}</p>}
      </dd>
    </div>
  );
}

const ITEM = {
  initial: { opacity: 0, y: 4 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -4 },
  transition: { duration: 0.14 },
};

// A list whose lines fade in and out as the session changes.
function Lines({ items, empty }: { items: string[]; empty: string }) {
  if (!items.length) return <span className="text-muted">{empty}</span>;
  return (
    <ul className="relative m-0 flex list-none flex-col gap-1 p-0">
      <AnimatePresence initial={false} mode="popLayout">
        {items.map(i => <motion.li key={i} layout="position" {...ITEM}>{i}</motion.li>)}
      </AnimatePresence>
    </ul>
  );
}

export function SessionSheet({ state, onStart }: { state: JamState; onStart: () => void }) {
  const { disabled, hint } = startStatus(state);
  const call = state.sessionMode === "call";
  const p = plan(state);
  const { preview, failed } = usePrompt(state);
  return (
    <aside aria-label="Session sheet" className="sticky top-6 flex max-h-[calc(100vh-3rem)] flex-col rounded-panel border border-line bg-panel shadow-[inset_0_1px_0_rgba(255,255,255,0.04)]">
      <div className="min-h-0 flex-1 overflow-y-auto px-5 pt-5">
        <h2 className="mb-1 text-base font-semibold">Session sheet</h2>
        <dl className="m-0">
          <Row label="Mode">{state.sessionMode === "call" ? "Call and response" : "Play along"}</Row>
          <Row label="Instrument">
            <AnimatePresence initial={false} mode="wait">
              <motion.span key={state.instrument ?? "none"} className={`inline-block ${state.instrument ? "" : "text-muted"}`} {...ITEM}>
                {state.instrument ?? "Not chosen yet"}
              </motion.span>
            </AnimatePresence>
          </Row>
          <AnimatePresence initial={false}>
            {call && (
              <motion.div key="call-rows" initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.14 }}>
                <Row label="Trading"><span className="font-mono text-[13px] leading-snug">{tradingSummary(state)}</span></Row>
              </motion.div>
            )}
          </AnimatePresence>
          <Row label="Band"><Lines items={preview?.band ?? []} empty="" /></Row>
          <Row label="Genres"><Lines items={state.genres} empty="None chosen" /></Row>
          <Row label="Key" note="Checked after generating. Followed in about 6 of 10 tests.">
            <span className="font-mono">{state.root ? `${state.root} ${state.mode}` : "Any (picked at random)"}</span>
          </Row>
          <Row label="Tempo" note="Followed in 8/8 test tracks.">
            <span className="font-mono">{p.tempo} BPM</span>
          </Row>
          <Row label="Length"><span className="font-mono">{formatLength(p.seconds)}</span></Row>
          <Row label="Sections"><span className="font-mono text-[13px] leading-snug">{sectionsNote(state)}</span></Row>
          {call && <Row label="Exchanges"><span className="font-mono text-[13px] leading-snug">{exchangesNote(state)}</span></Row>}
        </dl>
        <details className="group border-t border-line py-3">
          <summary className="inline-flex h-9 cursor-pointer items-center rounded-control border border-line bg-panel-2 px-3.5 text-sm font-medium text-ink hover:border-line-strong">See the prompt</summary>
          <pre className="mt-3 max-h-44 overflow-y-auto whitespace-pre-wrap break-words rounded-control border border-line bg-bg p-3 font-mono text-[12.5px] leading-relaxed text-ink">{preview?.prompt ?? (failed ? "The prompt couldn't be loaded." : "…")}</pre>
        </details>
      </div>
      <div className="shrink-0 border-t border-line px-5 py-4">
        <LitButton
          lit={!disabled}
          disabled={disabled}
          onClick={onStart}
          className={`h-12 w-full rounded-control text-base font-semibold tracking-wider ${disabled ? "bg-raised text-muted" : "text-accent-ink"}`}
        >
          START
        </LitButton>
        <p className="mt-2 min-h-5 whitespace-nowrap text-center text-[13px] text-muted">{hint}</p>
      </div>
    </aside>
  );
}
