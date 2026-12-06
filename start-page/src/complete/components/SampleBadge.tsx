// Marks a panel whose values are placeholders (see ../placeholder.ts), so nobody reads them as their own results.
export function SampleBadge({ what = "These values" }: { what?: string }) {
  return (
    <span
      title={`${what} are sample data, not measured from your playing yet.`}
      className="inline-flex h-6 shrink-0 items-center rounded-control border border-dashed border-line-strong px-2 text-xs font-medium text-muted"
    >
      Sample data
    </span>
  );
}

// While the session's recording is being analysed: shown in place of the sample-data badge, inside the panel only.
export function AnalysingBadge() {
  return (
    <span role="status" className="inline-flex h-6 shrink-0 items-center gap-1.5 rounded-control border border-line-strong px-2 text-xs font-medium text-muted">
      <span aria-hidden className="size-1.5 animate-pulse rounded-full bg-accent" />
      Analysing…
    </span>
  );
}

/** What a panel's values are: placeholders ("sample"), being replaced ("analysing"), or the player's own ("real"). */
export type PanelState = "sample" | "analysing" | "real";

/** A panel heading, with a badge beside it unless the values are the player's own. */
export function PanelTitle({ id, title, note, state = "sample" }: { id: string; title: string; note: string; state?: PanelState }) {
  return (
    <>
      <div className="flex items-center justify-between gap-3">
        <h2 id={id} className="m-0 text-base font-semibold">{title}</h2>
        {state === "sample" && <SampleBadge />}
        {state === "analysing" && <AnalysingBadge />}
      </div>
      <p className="mb-4 mt-1 text-sm text-muted">{note}</p>
    </>
  );
}
