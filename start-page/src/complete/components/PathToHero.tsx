import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { Persona } from "../data";
import { joinAnd, pathStory, type Analysis } from "../analyse";
import { JamButton, type Jams } from "./JamDialog";
import { AnalysingBadge } from "./SampleBadge";
import { Skeleton } from "./Skeleton";

const W = 1000, H = 420, M = 70, STEP_MS = 800;
export const KIND_COLOUR: Record<string, string> = { mirror: "#7fb2ff", stretch: "#ff6a1a", foil: "#c99bff" };

type Label = { x: number; y: number; text: string; anchor: "start" | "middle" | "end" };
type Layout = {
  line: string;
  you: [number, number];
  stops: { x: number; y: number; label: Label; hero: boolean }[];
  marks: { x: number; y: number; colour: string; label: Label }[];
  background: { x: number; y: number; label?: Label }[];
};

// Places the map: the route through the stops as a smooth curve (Catmull-Rom), and labels that never overlap
// (YOU and the stops first, then the three matches, then the 20 best-known background artists).
function layout(a: Analysis, people: Record<string, Persona>): Layout | null {
  const J = a.journey, pts = a.map?.points;
  if (!J || !pts?.length) return null;
  const xs = pts.map(p => p.x), ys = pts.map(p => p.y);
  const x0 = Math.min(...xs, -0.08), x1 = Math.max(...xs, 1.08), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const sx = (x: number) => M + (x - x0) / (x1 - x0) * (W - 2 * M);
  const sy = (y: number) => 46 + (y - y0) / ((y1 - y0) || 1) * (H - 100);
  const by = Object.fromEntries(pts.map(p => [p.name, p]));
  const route = [by.you, ...J.steps.map(s => by[s.name])];
  if (route.some(p => !p)) return null;
  const P = route.map(p => [sx(p.x), sy(p.y)] as [number, number]);
  let line = `M${P[0][0]},${P[0][1]}`;
  for (let i = 0; i < P.length - 1; i++) {
    const p = P[i - 1] ?? P[i], b = P[i], c = P[i + 1], e = P[i + 2] ?? c;
    line += ` C${b[0] + (c[0] - p[0]) / 6},${b[1] + (c[1] - p[1]) / 6} ${c[0] - (e[0] - b[0]) / 6},${c[1] - (e[1] - b[1]) / 6} ${c[0]},${c[1]}`;
  }

  const boxes: number[][] = [];
  const tw = (t: string, fs: number) => t.length * fs * 0.6 + 6;
  const free = (x: number, y: number, w: number, h: number) =>
    !boxes.some(b => x < b[0] + b[2] && b[0] < x + w && y < b[1] + b[3] && b[1] < y + h);
  const take = (x: number, y: number, w: number, h: number) => { boxes.push([x, y, w, h]); return true; };
  P.forEach(([x, y]) => take(x - 12, y - 12, 24, 24));
  take(P[0][0] - 20, P[0][1] - 32, 40, 18);

  const stops = J.steps.map((s, i) => {
    const [x, y] = P[i + 1], fs = s.is_hero ? 16 : 14;
    const text = s.is_hero ? s.name : people[s.name]?.name ?? s.name, w = tw(text, fs);
    const ty = [y - 20, y + 30, y - 36, y + 46].find(t => free(x - w / 2, t - fs, w, fs + 3)) ?? y - 20;
    take(x - w / 2, ty - fs, w, fs + 3);
    return { x, y, hero: s.is_hero, label: { x, y: ty, text, anchor: "middle" as const } };
  });

  const marks = pts.filter(p => KIND_COLOUR[p.kind]).map(p => {
    const x = sx(p.x), y = sy(p.y), text = people[p.name]?.name ?? p.name, w = tw(text, 12);
    take(x - 9, y - 9, 18, 18);
    const spots: [number, number, Label["anchor"], number][] = [
      [x - w / 2, y + 22, "middle", x], [x - w / 2, y - 14, "middle", x], [x + 12, y + 4, "start", x + 12],
      [x - 12 - w, y + 4, "end", x - 12], [x - w / 2, y + 38, "middle", x], [x - w / 2, y - 30, "middle", x]];
    const s = spots.find(([bx, by_]) => free(bx, by_ - 12, w, 15)) ?? spots[0];
    take(s[0], s[1] - 12, w, 15);
    return { x, y, colour: KIND_COLOUR[p.kind], label: { x: s[3], y: s[1], text, anchor: s[2] } };
  });

  const bg = pts.filter(p => p.kind === "background");
  const famous = new Set([...bg].sort((a, b) => (b.popularity ?? 0) - (a.popularity ?? 0)).slice(0, 20).map(p => p.name));
  const background = bg.map(p => {
    const x = sx(p.x), y = sy(p.y), w = tw(p.name, 11);
    const label = famous.has(p.name) && free(x + 5, y - 7, w, 13) && take(x + 5, y - 7, w, 13)
      ? { x: x + 5, y: y + 4, text: p.name, anchor: "start" as const } : undefined;
    return { x, y, label };
  });
  return { line, you: P[0], stops, marks, background };
}

// Labels get a halo in the panel colour so they stay readable over the line and the dots.
const halo = { paintOrder: "stroke", stroke: "var(--color-panel)", strokeWidth: 4, strokeLinejoin: "round" } as const;

export function PathToHero({ analysis, people, jams, onJam }: {
  analysis: Analysis; people: Record<string, Persona>; jams: Jams; onJam: (key: string) => void;
}) {
  const J = analysis.journey!;
  const map = useMemo(() => layout(analysis, people), [analysis, people]);
  const story = useMemo(() => pathStory(analysis), [analysis]);
  const lineRef = useRef<SVGPathElement>(null);
  const [shown, setShown] = useState(0);  // stops revealed so far

  // Draw the line from YOU to the hero, lighting each stop (and its card) as the line reaches it.
  useLayoutEffect(() => {
    const el = lineRef.current;
    if (!el) return;
    const L = el.getTotalLength();
    el.style.transition = "none";
    el.style.strokeDasharray = `${L}`;
    el.style.strokeDashoffset = `${L}`;
    el.getBoundingClientRect();
    el.style.transition = `stroke-dashoffset ${J.steps.length * STEP_MS}ms linear`;
    el.style.strokeDashoffset = "0";
    setShown(0);
  }, [map, J.steps.length]);
  useEffect(() => {
    const timers = J.steps.map((_, i) => setTimeout(() => setShown(i + 1), (i + 1) * STEP_MS - 150));
    return () => timers.forEach(clearTimeout);
  }, [map, J.steps.length]);

  const goal = story?.goal ?? [];
  return (
    <section aria-labelledby="path-title" className="rounded-panel border border-line bg-panel p-5 shadow-[inset_0_1px_0_rgba(255,255,255,0.04)]">
      <header>
        <div>
          <h2 id="path-title" className="m-0 text-base font-semibold">Your path to {J.hero}</h2>
          <p className="mb-0 mt-1 text-sm text-muted">
            {J.steps.length - 1} jams. Each one keeps something you already play and adds one thing closer to {J.hero}.
          </p>
        </div>
      </header>

      {story && (
        <div className="mt-4 grid grid-cols-[1fr_auto_1fr] items-center gap-4 max-[700px]:grid-cols-1">
          <div className="rounded-panel border border-line bg-panel-2 px-3.5 py-2.5 text-[15px]">
            <span className="block font-mono text-[11px] uppercase text-muted">You played</span>
            <b className="font-semibold">{joinAnd(story.you) || "a few notes"}</b>
          </div>
          <span aria-hidden className="text-xl text-muted max-[700px]:hidden">→</span>
          <div className="rounded-panel border border-accent bg-panel-2 px-3.5 py-2.5 text-[15px]">
            <span className="block font-mono text-[11px] uppercase text-muted">{J.hero} plays</span>
            <b className="font-semibold text-accent">{joinAnd(goal)}</b>
          </div>
        </div>
      )}

      {map && (
        <svg viewBox={`0 0 ${W} ${H}`} className="mt-2 block h-auto w-full font-sans" role="img"
             aria-label={`Your path from how you play today to ${J.hero}`}>
          <defs>
            <linearGradient id="path-grad" x1="0" x2="1">
              <stop offset="0" stopColor="#99a2ad" /><stop offset="1" stopColor="#ff6a1a" />
            </linearGradient>
            <filter id="path-glow">
              <feGaussianBlur stdDeviation="4" result="b" />
              <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
            </filter>
          </defs>
          {map.background.map((b, i) => (
            <g key={i}>
              <circle cx={b.x} cy={b.y} r={2.6} fill="#2a3038" />
              {b.label && <text x={b.label.x} y={b.label.y} fontSize={11} fill="#4b535e" style={halo}>{b.label.text}</text>}
            </g>
          ))}
          <path ref={lineRef} d={map.line} fill="none" stroke="url(#path-grad)" strokeWidth={4} strokeLinecap="round"
                filter="url(#path-glow)" />
          {map.marks.map((m, i) => (
            <g key={i}>
              <circle cx={m.x} cy={m.y} r={7} fill="none" stroke={m.colour} strokeWidth={2} />
              <text x={m.label.x} y={m.label.y} textAnchor={m.label.anchor} fontSize={12} fill={m.colour} style={halo}>{m.label.text}</text>
            </g>
          ))}
          {map.stops.map((s, i) => (
            <g key={i} style={{ opacity: i < shown ? 1 : 0, transition: "opacity .5s" }}>
              <circle cx={s.x} cy={s.y} r={s.hero ? 13 : 9} fill={s.hero ? "#ff6a1a" : "#e6e8eb"} stroke="#15181c" strokeWidth={3} />
              <text x={s.x} y={s.y + 4} textAnchor="middle" fontSize={s.hero ? 12 : 10} fontWeight={700} fill="#15181c">{s.hero ? "★" : i + 1}</text>
              <text x={s.label.x} y={s.label.y} textAnchor="middle" fontSize={s.hero ? 16 : 14} fontWeight={600}
                    fill={s.hero ? "#ff6a1a" : "#e6e8eb"} style={halo}>{s.label.text}</text>
            </g>
          ))}
          <circle cx={map.you[0]} cy={map.you[1]} r={7} fill="none" stroke="#e6e8eb" strokeWidth={2} className="animate-ping [transform-box:fill-box] [transform-origin:center]" />
          <circle cx={map.you[0]} cy={map.you[1]} r={8} fill="#e6e8eb" />
          <text x={map.you[0]} y={map.you[1] - 18} textAnchor="middle" fontSize={14} fontWeight={700} fill="#e6e8eb" style={halo}>YOU</text>
        </svg>
      )}

      <ol className="m-0 mt-3 grid list-none auto-cols-[minmax(150px,1fr)] grid-flow-col gap-2.5 overflow-x-auto p-0">
        {J.steps.map((s, i) => {
          const st = story?.steps[i], p = people[s.name];
          return (
            <li key={s.name}
                className={`flex flex-col gap-1.5 rounded-panel border bg-panel-2 p-3 transition-opacity duration-500 ${i < shown ? "opacity-100" : "opacity-35"} ${s.is_hero ? "border-accent" : "border-line"}`}>
              <span className="font-mono text-[11px] uppercase text-muted">{s.is_hero ? "your hero" : `jam ${i + 1}`}</span>
              <span className="font-semibold">{s.is_hero ? s.name : p?.name}</span>
              {!s.is_hero && p && <span className="text-xs text-muted">{p.instrument} · {p.distance} · plays like <b className="font-medium text-ink">{s.name}</b></span>}
              {st && <StepLine step={st} hero={s.is_hero} goal={goal} />}
              {!s.is_hero && <JamButton jamKey={`step:${i}`} jams={jams} onJam={onJam} small />}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function StepLine({ step, hero, goal }: { step: { keep?: string; add?: string; first: boolean }; hero: boolean; goal: string[] }) {
  const b = (t: string) => <b className="font-semibold text-accent">{t}</b>;
  let body;
  if (hero) {
    const g = goal.slice(0, 2);
    body = <>Your goal: {g.map((t, i) => <span key={t}>{i ? " and " : ""}{b(t)}</span>)}</>;
  } else {
    // the first stop is picked by how you sound, so if it shares no tag with you, say that instead
    const from = step.keep ? <>Keeps {step.first ? "your " : ""}{b(step.keep)}</> : step.first ? <>Sounds closest to you today</> : null;
    const add = step.add ? <>{from ? ", adds " : "Adds "}{b(step.add)}</> : null;
    body = <>{from}{add}</>;
  }
  return <p className="m-0 mb-1 text-[13px] leading-snug text-muted">{body}</p>;
}

// While the take is analysed: the path panel's shape, empty (the hero is known from the session's settings; the
// analysis decides whether there is a path, so if it finds none this goes away).
export function PathSkeleton({ hero }: { hero: string }) {
  return (
    <section aria-labelledby="path-title" aria-busy className="rounded-panel border border-line bg-panel p-5 shadow-[inset_0_1px_0_rgba(255,255,255,0.04)]">
      <header className="flex items-center justify-between gap-3">
        <h2 id="path-title" className="m-0 text-base font-semibold">Your path to {hero}</h2>
        <AnalysingBadge />
      </header>
      <Skeleton className="mt-2 h-3.5 w-1/2 rounded-sm" />
      <div className="mt-4 grid grid-cols-[1fr_auto_1fr] items-center gap-4 max-[700px]:grid-cols-1">
        <Skeleton className="h-14 rounded-panel" />
        <span aria-hidden className="text-xl text-line-strong max-[700px]:hidden">→</span>
        <Skeleton className="h-14 rounded-panel" />
      </div>
      <Skeleton className="mt-4 rounded-panel" style={{ aspectRatio: `${W} / ${H}` }} />
      <ol className="m-0 mt-3 grid list-none auto-cols-[minmax(150px,1fr)] grid-flow-col gap-2.5 overflow-x-auto p-0">
        {[0, 1, 2, 3].map(i => <li key={i}><Skeleton className="h-28 rounded-panel" /></li>)}
      </ol>
    </section>
  );
}
