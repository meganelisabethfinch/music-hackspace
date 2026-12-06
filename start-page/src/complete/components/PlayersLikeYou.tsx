import type { ReactNode } from "react";
import { LitButton } from "../../components/LitButton";
import { percent, type ArtistMatch, type Matches, type Persona } from "../data";
import { PanelTitle, type PanelState } from "./SampleBadge";
import { JamButton, type Jams } from "./JamDialog";
import { Skeleton } from "./Skeleton";

// The three kinds of match POST /api/analyse recommends (docs/player-analysis.md), in words for the player.
const KINDS: { key: keyof Matches; label: string }[] = [
  { key: "mirror", label: "Plays like you" },
  { key: "stretch", label: "Stretches you" },
  { key: "foil", label: "Challenges you" },
];

// Rows in the style of the start page's session sheet: one line per player, separated by hairlines.
function PlayerRow({ label, match, persona, jam }: { label: string; match: ArtistMatch; persona: Persona; jam?: ReactNode }) {
  return (
    <li className="flex items-center gap-3 border-b border-line py-3 last:border-b-0">
      <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-full border border-line bg-raised font-semibold">
        {persona.name[0]}
      </span>
      <div className="min-w-0 flex-1">
        <p className="m-0 flex items-center gap-2 font-medium">
          {persona.name}
          <span className="rounded-control border border-line-strong px-2 text-[11px] font-medium text-muted">{persona.instrument}</span>
          <span className="whitespace-nowrap text-[13px] font-normal text-muted max-[520px]:hidden">{persona.distance}</span>
        </p>
        <p className="m-0 truncate text-[13px] text-muted">
          <span className="text-ink">{label}</span> · plays like {match.name}{match.why ? `: ${match.why}` : ""}
        </p>
      </div>
      <span className="font-mono text-sm font-semibold text-accent">{percent(match.score)}</span>
      {jam ?? (
        <LitButton lit={false} disabled title="Coming soon"
                   className="h-9 rounded-control border border-line bg-panel-2 px-3.5 text-sm font-medium text-muted">
          Jam
        </LitButton>
      )}
    </li>
  );
}

// While the take is analysed: a row in the shape of PlayerRow, empty.
function RowSkeleton() {
  return (
    <li className="flex items-center gap-3 border-b border-line py-3 last:border-b-0">
      <Skeleton className="size-10 shrink-0 rounded-full" />
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <Skeleton className="h-3.5 w-2/5 rounded-sm" />
        <Skeleton className="h-3 w-4/5 rounded-sm" />
      </div>
      <Skeleton className="h-4 w-9 rounded-sm" />
      <Skeleton className="h-9 w-14 rounded-control" />
    </li>
  );
}

// With onJam (real results), each row's Jam button opens the jam request (JamDialog); with sample data it stays off.
export function PlayersLikeYou({ matches, personas, state = "sample", jams = {}, onJam }: {
  matches: Matches; personas: Record<keyof Matches, Persona>; state?: PanelState; jams?: Jams; onJam?: (key: string) => void;
}) {
  return (
    <section aria-labelledby="players-like-you" aria-busy={state === "analysing"} className="rounded-panel border border-line bg-panel p-5 shadow-[inset_0_1px_0_rgba(255,255,255,0.04)]">
      <PanelTitle id="players-like-you" title="Players like you" note="People near you to jam with next." state={state} />
      <ul className="m-0 list-none p-0">
        {state === "analysing" ? KINDS.map(k => <RowSkeleton key={k.key} />) : KINDS.map(k => (
          <PlayerRow key={k.key} label={k.label} match={matches[k.key]} persona={personas[k.key]}
                     jam={onJam && <JamButton jamKey={`match:${k.key}`} jams={jams} onJam={onJam} />} />
        ))}
      </ul>
    </section>
  );
}
