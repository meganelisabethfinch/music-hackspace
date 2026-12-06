import { GENRES, genreAutoText, type Action, type JamState } from "../lib/jam";
import { genrePhoto, PHOTO_SIZE } from "../lib/photos";

export function GenrePanel({ state, dispatch }: { state: JamState; dispatch: (a: Action) => void }) {
  const auto = genreAutoText(state);
  return (
    <div>
      <div role="group" aria-label="Genres" className="ro-grid">
        {GENRES.map(g => {
          const photo = genrePhoto(g);
          return (
            <button key={g} type="button" className="ro-cell" aria-pressed={state.genres.includes(g)} onClick={() => dispatch({ type: "genre", name: g })}>
              {photo
                ? <img src={photo} alt="" width={PHOTO_SIZE} height={PHOTO_SIZE} loading="lazy" decoding="async" draggable={false} />
                : <span className="ro-cell-text" aria-hidden>{g}</span>}
              <span className="ro-cell-name">{g}</span>
            </button>
          );
        })}
      </div>
      <p className="ro-note" aria-live="polite">{auto || "Optional when you have picked an artist: the genre then follows from their style."}</p>
    </div>
  );
}
