import { LitButton } from "../../components/LitButton";
import { expertVerdict, formatTime, fraction, sparkPath, type MetricInfo, type MetricStats, type PageData } from "../data";

const SPARK_W = 240, SPARK_H = 40;

// Where the average sits between the metric's two ends, with the pro range shaded where it is known.
function Scale({ info, stats }: { info: MetricInfo; stats: MetricStats }) {
  const at = fraction(stats.mean, info.range);
  const expert = info.expertRange?.map(x => fraction(x, info.range));
  return (
    <div role="img" aria-label={`Average ${stats.mean.toFixed(2)}, on a scale from ${info.ends[0]} to ${info.ends[1]}`}>
      <div className="relative h-1 rounded-sm bg-line-strong">
        {expert && (
          <div
            title={`Range measured on professional players${info.expertSource ? ` (${info.expertSource})` : ""}`}
            className="absolute -top-1 -bottom-1 rounded-sm border border-accent/60 bg-accent/25"
            style={{ left: `${expert[0] * 100}%`, width: `${Math.max(1, (expert[1] - expert[0]) * 100)}%` }}
          />
        )}
        <div
          className="absolute top-1/2 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-accent bg-ink"
          style={{ left: `${at * 100}%` }}
        />
      </div>
      <div className="mt-1.5 flex justify-between text-xs text-muted"><span>{info.ends[0]}</span><span>{info.ends[1]}</span></div>
    </div>
  );
}

function Sparkline({ info, stats, end }: { info: MetricInfo; stats: MetricStats; end: number }) {
  return (
    <div>
      <svg viewBox={`0 0 ${SPARK_W} ${SPARK_H}`} preserveAspectRatio="none" className="block h-10 w-full" role="img"
           aria-label={`${info.label} over the track`}>
        <path d={sparkPath(stats.curve, info.range, SPARK_W, SPARK_H)} fill="none" vectorEffect="non-scaling-stroke"
              className="stroke-accent" strokeWidth={1.5} strokeLinejoin="round" />
      </svg>
      <div className="mt-0.5 flex justify-between font-mono text-[11px] text-muted"><span>0:00</span><span>{formatTime(end)}</span></div>
    </div>
  );
}

function StatTile({ info, stats, end }: { info: MetricInfo; stats: MetricStats | null; end: number }) {
  const verdict = stats && expertVerdict(stats.mean, info.expertRange);
  return (
    <div className="flex flex-col gap-3 rounded-panel border border-line bg-panel-2 p-3.5">
      <h3 className="m-0 text-sm font-medium text-muted">{info.label}</h3>
      {stats ? (
        <>
          <p className="m-0 flex items-baseline gap-2">
            <span className="font-mono text-2xl font-semibold leading-none">{stats.mean.toFixed(2)}</span>
            <span className="text-xs text-muted">average</span>
            {verdict && (
              <span className={`ml-auto rounded-control border px-2 py-0.5 text-[11px] font-medium ${verdict.startsWith("In") ? "border-accent text-accent" : "border-line-strong text-muted"}`}>
                {verdict}
              </span>
            )}
          </p>
          <Scale info={info} stats={stats} />
          <Sparkline info={info} stats={stats} end={end} />
        </>
      ) : (
        <p className="m-0 text-sm text-muted">Not enough playing to measure this.</p>
      )}
    </div>
  );
}

export function SummaryPanel({ data }: { data: PageData }) {
  const { summary } = data;
  return (
    <section aria-labelledby="summary-title" className="rounded-panel border border-line bg-panel p-5 shadow-[inset_0_1px_0_rgba(255,255,255,0.04)]">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 id="summary-title" className="m-0 text-3xl font-semibold tracking-tight">Session complete</h1>
          <p className="mt-1.5 text-[15px] text-muted">
            {summary
              ? <>You played for <span className="font-mono text-ink">{formatTime(summary.played_seconds)}</span>. Here's how it went.</>
              : "There's no session to sum up: it may have expired, or the server restarted."}
          </p>
        </div>
        <div className="flex gap-2.5">
          <a href={data.startUrl}
             className="inline-flex h-12 items-center rounded-control border border-line bg-panel-2 px-5 text-sm font-medium text-ink hover:border-line-strong">
            New session
          </a>
          {data.replayUrl && (
            <LitButton lit onClick={() => { window.location.href = data.replayUrl!; }}
                       className="h-12 rounded-control px-6 text-base font-semibold tracking-wider text-accent-ink">
              PLAY AGAIN
            </LitButton>
          )}
        </div>
      </header>

      {summary && (
        <div className="mt-5 grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-3">
          {data.metrics.map(m => <StatTile key={m.name} info={m} stats={summary.metrics[m.name] ?? null} end={summary.end} />)}
        </div>
      )}
    </section>
  );
}
