import type { ReactNode } from "react";
import { AnimatePresence, motion } from "motion/react";

const EASE = [0.16, 1, 0.3, 1] as const;

// One line of the running order: a numbered label and a large value. The whole line is the button that opens its
// picker in place underneath.
export function Row({ n, id, label, value, empty, open, onToggle, children }: {
  n: string; id: string; label: string; value: ReactNode; empty: boolean; open: boolean; onToggle: () => void; children: ReactNode;
}) {
  return (
    <section className="ro-row" data-open={open || undefined} aria-labelledby={`${id}-h`}>
      <h2 id={`${id}-h`} className="ro-row-h">
        <button type="button" className="ro-row-btn" aria-expanded={open} aria-controls={`${id}-p`} onClick={onToggle}>
          <span className="ro-num">{n}</span>
          <span className="ro-row-text">
            <span className="ro-label">{label}</span>
            <span className={`ro-value${empty ? " is-empty" : ""}`}>{value}</span>
          </span>
          <span className="ro-act">{open ? "Done" : empty ? "Choose" : "Change"}</span>
        </button>
      </h2>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            key="panel"
            id={`${id}-p`}
            className="ro-panel"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.34, ease: EASE }}
          >
            <div className="ro-panel-in">{children}</div>
          </motion.div>
        )}
      </AnimatePresence>
    </section>
  );
}

// A word-sized toggle: the running order's printed mark for a choice.
export function Word({ label, on, onClick, disabled, size = "md" }: {
  label: string; on: boolean; onClick: () => void; disabled?: boolean; size?: "md" | "lg" | "sm";
}) {
  return (
    <button type="button" className={`ro-word ro-word-${size}`} aria-pressed={on} disabled={disabled} onClick={onClick}>
      {label}
    </button>
  );
}
