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

/** A panel heading with the sample-data badge beside it. */
export function PanelTitle({ id, title, note }: { id: string; title: string; note: string }) {
  return (
    <>
      <div className="flex items-center justify-between gap-3">
        <h2 id={id} className="m-0 text-base font-semibold">{title}</h2>
        <SampleBadge />
      </div>
      <p className="mb-4 mt-1 text-sm text-muted">{note}</p>
    </>
  );
}
