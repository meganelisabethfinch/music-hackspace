import { LitButton } from "./LitButton";

const BASE =
  "flex aspect-square items-end rounded-panel border p-2.5 text-left font-medium leading-tight " +
  "shadow-[inset_0_1px_0_rgba(255,255,255,0.05),0_2px_0_rgba(0,0,0,0.4)]";

export function Pad({ label, armed, onClick, size = "lg" }: { label: string; armed: boolean; onClick: () => void; size?: "lg" | "sm" }) {
  return (
    <LitButton
      lit={armed}
      pressed={armed}
      onClick={onClick}
      className={`${BASE} ${size === "lg" ? "text-[15px]" : "text-sm"} ${armed ? "border-accent" : "border-line bg-panel-2 text-ink hover:border-line-strong"}`}
    >
      {label}
    </LitButton>
  );
}

// The "+ More ..." pad: dashed, never armed, reports expansion instead of a pressed state.
export function MorePad({ label, expanded, onClick, size = "lg" }: { label: string; expanded: boolean; onClick: () => void; size?: "lg" | "sm" }) {
  return (
    <LitButton
      lit={false}
      aria-expanded={expanded}
      onClick={onClick}
      className={`${BASE} ${size === "lg" ? "text-[15px]" : "text-sm"} border-dashed border-line-strong bg-transparent text-muted hover:text-ink`}
    >
      {label}
    </LitButton>
  );
}
