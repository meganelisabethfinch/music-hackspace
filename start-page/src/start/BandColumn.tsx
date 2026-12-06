import { useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { exchangesNote, sectionsNote, startStatus, type JamState } from "../lib/jam";
import { usePrompt } from "../lib/usePrompt";

const LINE = { initial: { opacity: 0, y: 6 }, animate: { opacity: 1, y: 0 }, exit: { opacity: 0, y: -6 }, transition: { duration: 0.18 } };

// The band line-up (written by the server, see usePrompt), your own instrument struck out of it, and the count-in.
export function BandColumn({ state, onStart }: { state: JamState; onStart: () => void }) {
  const { disabled, hint } = startStatus(state);
  const { preview, failed } = usePrompt(state);
  const [showPrompt, setShowPrompt] = useState(false);
  const band = preview?.band ?? [];
  return (
    <aside className="ro-side" aria-label="Your band">
      <h2 className="ro-side-h">The band</h2>
      <ul className="ro-band">
        <AnimatePresence initial={false} mode="popLayout">
          {band.map(b => <motion.li key={b} layout="position" {...LINE}>{b.charAt(0).toUpperCase() + b.slice(1)}</motion.li>)}
          <motion.li key={`you-${state.instrument ?? "none"}`} layout="position" {...LINE} className="ro-you">
            {state.instrument
              ? <><s>{state.instrument}</s><span className="ro-you-tag">You</span></>
              : <><span className="ro-you-empty">Your instrument</span><span className="ro-you-tag">You</span></>}
          </motion.li>
        </AnimatePresence>
      </ul>
      {!preview && <p className="ro-note">{failed ? "The band couldn't be loaded." : "Loading the band..."}</p>}

      <button type="button" className="ro-count" disabled={disabled} onClick={onStart}>
        <span className="ro-count-main">Count in</span>
        <span className="ro-count-sub">Start the session</span>
      </button>
      <p className="ro-hint" aria-live="polite">{hint}</p>

      <p className="ro-meta">{state.sessionMode === "call" ? exchangesNote(state) : sectionsNote(state)}</p>
      <button type="button" className="ro-link" aria-expanded={showPrompt} onClick={() => setShowPrompt(s => !s)}>
        {showPrompt ? "Hide the prompt" : "See the prompt"}
      </button>
      {showPrompt && (
        <pre className="ro-prompt">{preview?.prompt ?? (failed ? "The prompt couldn't be loaded." : "...")}</pre>
      )}
    </aside>
  );
}
