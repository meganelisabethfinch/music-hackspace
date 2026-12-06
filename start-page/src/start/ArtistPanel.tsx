import { useEffect, useMemo, useState } from "react";
import { ARTISTS, artistTags, buildSearchIndex, searchArtists, MIN_QUERY, normalize, type Action, type JamState } from "../lib/jam";
import { artistPhoto, PHOTO_SIZE } from "../lib/photos";

const ARTISTS_URL = "/static/start/artists.json";
// The artists shown as photos: a spread across genres. Every other artist (the other curated ones and the full
// WASABI list) is found through search, and joins the grid once picked.
const GRID = [
  "Oasis", "Radiohead", "Arctic Monkeys", "Coldplay", "Jimi Hendrix", "B.B. King", "Miles Davis",
  "Norah Jones", "Frank Sinatra", "Amy Winehouse", "James Brown", "Ed Sheeran", "Daft Punk", "Antonio Carlos Jobim",
].filter(a => ARTISTS[a]);
type Full = { status: "idle" | "loading" | "error" } | { status: "ready"; tags: Record<string, string[]> };

// Every curated artist at once (small, dense), plus any picked from the full WASABI list. Typing searches the full
// list, which (about 2 MB) is fetched the first time someone types, never before.
export function ArtistPanel({ state, dispatch }: { state: JamState; dispatch: (a: Action) => void }) {
  const [query, setQuery] = useState("");
  const [full, setFull] = useState<Full>({ status: "idle" });
  const searching = normalize(query).length >= MIN_QUERY;

  useEffect(() => {
    if (!query || full.status !== "idle") return;
    setFull({ status: "loading" });
    fetch(ARTISTS_URL)
      .then(r => { if (!r.ok) throw new Error(String(r.status)); return r.json() as Promise<Record<string, string[]>>; })
      .then(tags => setFull({ status: "ready", tags }))
      .catch(() => setFull({ status: "error" }));
  }, [query, full.status]);

  const index = useMemo(() => buildSearchIndex(Object.keys(full.status === "ready" ? full.tags : ARTISTS)), [full]);
  const extras = state.shownArtists.filter(a => !ARTISTS[a]);
  const cells = [...new Set([...GRID, ...state.artists, ...extras])];
  const results = searching ? searchArtists(index, query, cells) : [];
  const tagsOf = (name: string) => (full.status === "ready" ? full.tags[name] : undefined) ?? ARTISTS[name] ?? [];
  const pickResult = (a: string) => {
    dispatch(ARTISTS[a] ? { type: "artist", name: a } : { type: "searchedArtist", name: a, tags: tagsOf(a) });
    setQuery("");
  };
  const { kept, removed } = artistTags(state);

  return (
    <div>
      <div className="ro-search">
        <input
          type="search"
          value={query}
          onChange={e => setQuery(e.target.value)}
          placeholder="Search 2,000+ artists from the WASABI dataset"
          aria-label="Search artists"
        />
        <span>{GRID.length} featured below</span>
      </div>
      {query && (
        <div className="ro-results">
          <p role="status" className="ro-note">
            {full.status === "loading" && "Loading artists..."}
            {full.status === "error" && "Could not load the full artist list. Searching the featured artists only."}
            {full.status !== "loading" && searching && !results.length && "No artists found."}
            {!searching && "Keep typing..."}
          </p>
          {results.length > 0 && (
            <ul>
              {results.map(a => <li key={a}><button type="button" onClick={() => pickResult(a)}>{a}</button></li>)}
            </ul>
          )}
        </div>
      )}
      <div role="group" aria-label="Artists" className="ro-grid">
        {cells.map(a => {
          const photo = artistPhoto(a);
          const on = state.artists.includes(a);
          return (
            <button key={a} type="button" className="ro-cell" title={a} aria-pressed={on} onClick={() => dispatch({ type: "artist", name: a })}>
              {photo
                ? <img src={photo} alt="" width={PHOTO_SIZE} height={PHOTO_SIZE} loading="lazy" decoding="async" draggable={false} />
                : <span className="ro-cell-text" aria-hidden>{a}</span>}
              <span className="ro-cell-name">{a}</span>
            </button>
          );
        })}
      </div>
      <p className="ro-tags" aria-live="polite">
        <span className="ro-tags-label">
          {kept.length || removed.length
            ? "Style tags sent (never the names):"
            : "Pick several to blend them. Only their style tags from QMUL's WASABI data reach the prompt, never the names."}
        </span>
        {kept.map(t => <span key={t}>{t}</span>)}
        {removed.map(t => <s key={t} title="Left out: you play this">{t}</s>)}
      </p>
    </div>
  );
}
