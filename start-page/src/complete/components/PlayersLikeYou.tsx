import { LitButton } from "../../components/LitButton";
import type { PlayerMatch } from "../data";

// Rows in the style of the start page's session sheet: one line per player, separated by hairlines.
function PlayerRow({ player }: { player: PlayerMatch }) {
  return (
    <li className="flex items-center gap-3 border-b border-line py-3 last:border-b-0">
      <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-full border border-line bg-raised font-semibold">
        {player.name[0]}
      </span>
      <div className="min-w-0 flex-1">
        <p className="m-0 flex items-center gap-2 font-medium">
          {player.name}
          <span className="rounded-control border border-line-strong px-2 text-[11px] font-medium text-muted">{player.instrument}</span>
        </p>
        <p className="m-0 truncate text-[13px] text-muted">{player.level} · {player.shared}</p>
      </div>
      <span className="font-mono text-sm font-semibold text-accent">{player.match}%</span>
      <LitButton lit={false} disabled title="Coming soon"
                 className="h-9 rounded-control border border-line bg-panel-2 px-3.5 text-sm font-medium text-muted">
        Jam
      </LitButton>
    </li>
  );
}

export function PlayersLikeYou({ players }: { players: PlayerMatch[] }) {
  return (
    <section aria-labelledby="players-like-you" className="rounded-panel border border-line bg-panel p-5 shadow-[inset_0_1px_0_rgba(255,255,255,0.04)]">
      <h2 id="players-like-you" className="m-0 text-base font-semibold">Players like you</h2>
      <p className="mb-1 mt-1 text-sm text-muted">People at a similar level, who you could jam with.</p>
      <ul className="m-0 list-none p-0">
        {players.map(p => <PlayerRow key={p.name} player={p} />)}
      </ul>
    </section>
  );
}
