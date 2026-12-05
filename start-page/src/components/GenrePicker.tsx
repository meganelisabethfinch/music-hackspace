import { FEATURED_GENRES, genreAutoText, shownGenres, type JamState } from "../lib/jam";
import { genrePhoto } from "../lib/photos";
import { MorePad, Pad } from "./Pad";
import { Section } from "./Section";

export function GenrePicker({ state, onToggle, onMore }: { state: JamState; onToggle: (g: string) => void; onMore: () => void }) {
  return (
    <Section id="genre-h" title="Genre">
      <div className="grid grid-cols-[repeat(auto-fill,minmax(104px,1fr))] gap-3">
        {shownGenres(state).map(g => (
          <Pad key={g} size="sm" label={g} armed={state.genres.includes(g)} onClick={() => onToggle(g)} photo={genrePhoto(g)} eager={FEATURED_GENRES.includes(g)} />
        ))}
        <MorePad size="sm" label={state.genresExpanded ? "Fewer" : "+ More"} expanded={state.genresExpanded} onClick={onMore} />
      </div>
      <p className="mt-2.5 min-h-5 text-sm text-muted" aria-live="polite">{genreAutoText(state)}</p>
    </Section>
  );
}
