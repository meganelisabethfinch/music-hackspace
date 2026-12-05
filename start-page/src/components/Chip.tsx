import { LitButton } from "./LitButton";

export function Chip({ label, armed, onClick }: { label: string; armed?: boolean; onClick: () => void }) {
  return (
    <LitButton
      lit={!!armed}
      pressed={armed === undefined ? undefined : armed}
      onClick={onClick}
      className={`h-9 rounded-control border px-3.5 text-sm font-medium ${armed ? "border-accent" : "border-line bg-panel-2 text-ink hover:border-line-strong"}`}
    >
      {label}
    </LitButton>
  );
}
