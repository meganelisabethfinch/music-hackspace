import type { ReactNode } from "react";
import { LitButton } from "../../components/LitButton";
import {
  expertVerdict, formatMetric, formatTime, fraction, sparkPath,
  type MetricInfo, type MetricStats, type PageData, type SessionSettings, type SessionSummary,
} from "../data";
import { AnalysingBadge, SampleBadge, type PanelState } from "./SampleBadge";
import { Skeleton } from "./Skeleton";

const SPARK_W = 240, SPARK_H = 40;
const capitalise = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** "Guitar · E minor · 96 BPM · Play along": the session's real settings. */
function settingsLine(s: SessionSettings) {
  return [
    s.instrument !== "other" && capitalise(s.instrument),
    s.key,
    s.tempo && `${s.tempo} BPM`,
    s.mode === "call" ? "Call and response" : s.mode === "play" ? "Play along" : null,
  ].filter(Boolean).join(" · ");
}

// Where the average sits between the metric's two ends, with the pro range shaded where it is known.
function Scale({ info, stats }: { info: MetricInfo; stats: MetricStats }) {
  const at = fraction(stats.mean, info.range);
  const expert = info.expertRange?.map(x => fraction(x, info.range));
  return (
    <div role="img" aria-label={`Average ${formatMetric(info, stats.mean)}, on a scale from ${info.ends[0]} to ${info.ends[1]}`}>
      <div className="relative h-1 rounded-xs bg-line-strong">
        {expert && (
          <div
            title={`Range measured on professional players${info.expertSource ? ` (${info.expertSource})` : ""}`}
            className="absolute -top-1 -bottom-1 rounded-xs border border-accent/60 bg-accent/25"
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
              className="stroke-ink" strokeWidth={1.5} strokeLinejoin="round" />
      </svg>
      <div className="mt-0.5 flex justify-between text-[11px] tabular-nums text-muted"><span>0:00</span><span>{formatTime(end)}</span></div>
    </div>
  );
}

const missingMetricMessage: Record<string, string> = {
  swing: "Play more to measure your swing feel.",
  guide_voice_leading: "Play more to see how you lead into chord changes.",
  chord_tones_spread: "Play more to measure your chord-tone consistency.",
  chord_fit: "Play more to see how your notes fit the chords.",
  note_density: "Play more to measure your notes per second.",
};

function StatTile({ info, stats, end }: { info: MetricInfo; stats: MetricStats | null; end: number }) {
  const verdict = stats && expertVerdict(stats.mean, info.expertRange);
  return (
    <div className="flex flex-col gap-3 rounded-panel border border-line bg-panel-2 p-3.5">
      <h3 className="m-0 text-sm font-medium text-muted">{info.label}</h3>
      {stats ? (
        <>
          <p className="m-0 flex items-baseline gap-2">
            <span className="text-2xl font-semibold leading-none tracking-tight tabular-nums">{formatMetric(info, stats.mean)}</span>
            {stats.curve.length > 0 && <span className="text-xs text-muted">average</span>}
            {verdict && (
              <span className={`ml-auto rounded-control border px-2 py-0.5 text-[11px] font-medium ${verdict.startsWith("In") ? "border-line-strong text-ink" : "border-line text-muted"}`}>
                {verdict}
              </span>
            )}
          </p>
          <Scale info={info} stats={stats} />
          {stats.curve.length > 0 && <Sparkline info={info} stats={stats} end={end} />}
        </>
      ) : (
        <p className="m-0 text-sm text-muted">{missingMetricMessage[info.name] ?? "Play more to measure this."}</p>
      )}
    </div>
  );
}

// While the take is analysed: a tile in the shape of StatTile, empty.
function TileSkeleton() {
  return (
    <div className="flex flex-col gap-3 rounded-panel border border-line bg-panel-2 p-3.5">
      <Skeleton className="h-3.5 w-1/2 rounded-xs" />
      <Skeleton className="h-6 w-16 rounded-xs" />
      <Skeleton className="h-1 rounded-xs" />
      <Skeleton className="h-3 rounded-xs" />
    </div>
  );
}

// `metrics` are the tiles to show (default: the session metrics Flask describes); `state` says whose values they are.
// `player`: the take's playback (TakePlayer), under the tiles, once it has been analysed. `played`: show "How you
// played" at all (not without transcription: there is nothing to measure).
export function SummaryPanel({ data, summary, metrics = data.metrics, state = "sample", player, played = true }: {
  data: PageData; summary: SessionSummary; metrics?: MetricInfo[]; state?: PanelState; player?: ReactNode; played?: boolean;
}) {
  const settings = settingsLine(data.session);
  return (
    <section aria-labelledby="summary-title" className="rounded-panel border border-line bg-panel p-5">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 id="summary-title" className="m-0 text-3xl font-semibold tracking-tight">Session complete</h1>
          {settings && <p className="mt-1.5 text-[15px] text-muted">{settings}</p>}
        </div>
        <div className="flex gap-2.5">
          <a href={data.startUrl}
             className="inline-flex h-12 items-center rounded-control border border-line bg-panel-2 px-5 text-sm font-medium text-ink hover:border-line-strong">
            New session
          </a>
          {data.replayUrl && (
            <LitButton lit onClick={() => { window.location.href = data.replayUrl!; }}
                       className="h-12 rounded-control px-6 text-base font-semibold text-accent-ink">
              Play again
            </LitButton>
          )}
        </div>
      </header>

      {played && <>
      <div className="mt-5 flex items-center justify-between gap-3 border-t border-line pt-4">
        <h2 className="m-0 text-base font-semibold">
          How you played
          {state !== "analysing" && summary.playedSeconds != null && (
            <span className="ml-2 text-sm font-normal text-muted">
              for <span className="tabular-nums">{formatTime(summary.playedSeconds)}</span>
            </span>
          )}
        </h2>
        {state === "sample" && <SampleBadge />}
        {state === "analysing" && <AnalysingBadge />}
      </div>
      <div aria-busy={state === "analysing"} className="mt-3 grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-3">
        {state === "analysing"
          ? metrics.map(m => <TileSkeleton key={m.name} />)
          : metrics.map(m => <StatTile key={m.name} info={m} stats={summary.metrics[m.name] ?? null} end={summary.trackSeconds} />)}
      </div>
      {player}
      </>}
    </section>
  );
}
