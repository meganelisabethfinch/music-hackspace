import { useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { ARTISTS, FEATURED, artistTags, buildSearchIndex, curatedNotShown, searchArtists, MIN_QUERY, normalize, type JamState } from "../lib/jam";
import { artistPhoto } from "../lib/photos";
import { Chip } from "./Chip";
import { MorePad, Pad } from "./Pad";
import { Section } from "./Section";

const ARTISTS_URL = "/static/start/artists.json";
type Full = { status: "idle" | "loading" | "error" } | { status: "ready"; tags: Record<string, string[]> };

export function ArtistPicker({ state, onToggle, onPickSearched }: {
  state: JamState; onToggle: (a: string) => void; onPickSearched: (a: string, tags: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [full, setFull] = useState<Full>({ status: "idle" });
  const input = useRef<HTMLInputElement>(null);
  const { kept, removed } = artistTags(state);

  useEffect(() => { if (open) input.current?.focus(); }, [open]);

  // The full list (about 2 MB) is fetched the first time the search opens, never before.
  useEffect(() => {
    if (!open || full.status !== "idle") return;
    setFull({ status: "loading" });
    fetch(ARTISTS_URL)
      .then(r => { if (!r.ok) throw new Error(String(r.status)); return r.json() as Promise<Record<string, string[]>>; })
      .then(tags => setFull({ status: "ready", tags }))
      .catch(() => setFull({ status: "error" }));
  }, [open, full.status]);

  // Search index built once per data set (curated only until the full list arrives or if it fails).
  const index = useMemo(
    () => buildSearchIndex(Object.keys(full.status === "ready" ? full.tags : ARTISTS)),
    [full],
  );
  const searching = normalize(query).length >= MIN_QUERY;
  const results = searching ? searchArtists(index, query, state.shownArtists) : curatedNotShown(state);
  const tagsOf = (name: string) => (full.status === "ready" ? full.tags[name] : undefined) ?? ARTISTS[name] ?? [];

  return (
    <Section id="artist-h" title="In the style of">
      <div className="grid grid-cols-[repeat(auto-fill,minmax(112px,1fr))] gap-3">
        {state.shownArtists.map(a => (
          <Pad key={a} label={a} armed={state.artists.includes(a)} onClick={() => onToggle(a)} photo={artistPhoto(a)} eager={FEATURED.includes(a)} />
        ))}
        <MorePad label="+ More artists" expanded={open} onClick={() => setOpen(o => !o)} />
      </div>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            key="search"
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.14 }}
            className="mt-4"
          >
            <input
              ref={input}
              type="search"
              value={query}
              onChange={e => setQuery(e.target.value)}
              placeholder="Search artists"
              aria-label="Search artists"
              className="h-9 w-full max-w-sm rounded-control border border-line bg-raised px-3 text-sm text-ink"
            />
            <p className="mt-2 min-h-5 text-sm text-muted" role="status">
              {full.status === "loading" && "Loading artists..."}
              {full.status === "error" && "Could not load the full artist list. Showing the curated artists only."}
              {full.status !== "loading" && full.status !== "error" && searching && !results.length && "No artists found."}
            </p>
            <ul className="mt-2 flex max-w-3xl list-none flex-wrap gap-2 p-0">
              {results.map(a => (
                <li key={a}><Chip label={a} onClick={() => { onPickSearched(a, tagsOf(a)); setQuery(""); }} /></li>
              ))}
            </ul>
          </motion.div>
        )}
      </AnimatePresence>

      <div className="relative mt-4 flex flex-wrap gap-1.5 empty:mt-0" aria-live="polite">
        <AnimatePresence initial={false} mode="popLayout">
          {kept.map(t => (
            <motion.span
              key={`k-${t}`}
              layout="position"
              initial={{ opacity: 0, y: 4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -4 }}
              transition={{ duration: 0.14 }}
              className="rounded-control border border-line bg-panel-2 px-2.5 py-1 text-[13px] leading-none text-ink"
            >
              {t}
            </motion.span>
          ))}
          {removed.map(t => (
            <motion.span
              key={`r-${t}`}
              layout="position"
              title="removed: you play this"
              initial={{ opacity: 0, y: 4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -4 }}
              transition={{ duration: 0.14 }}
              className="rounded-control border border-dashed border-line px-2.5 py-1 text-[13px] leading-none text-muted line-through"
            >
              {t}
            </motion.span>
          ))}
        </AnimatePresence>
      </div>
      <p className="mt-2.5 text-sm text-muted">
        Pick several to blend them. Artist names never go into the prompt, only style tags from QMUL's WASABI similarity data.
      </p>
    </Section>
  );
}
