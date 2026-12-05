import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { artistTags, searchResults, type JamState } from "../lib/jam";
import { Chip } from "./Chip";
import { MorePad, Pad } from "./Pad";
import { Section } from "./Section";

export function ArtistPicker({ state, onToggle, onPickSearched }: { state: JamState; onToggle: (a: string) => void; onPickSearched: (a: string) => void }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const { kept, removed } = artistTags(state);

  useEffect(() => { if (open) input.current?.focus(); }, [open]);

  return (
    <Section id="artist-h" title="In the style of">
      <div className="grid grid-cols-[repeat(auto-fill,minmax(112px,1fr))] gap-3">
        {state.shownArtists.map(a => (
          <Pad key={a} label={a} armed={state.artists.includes(a)} onClick={() => onToggle(a)} />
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
            <ul className="mt-3 flex max-w-3xl list-none flex-wrap gap-2 p-0">
              {searchResults(state, query).map(a => (
                <li key={a}><Chip label={a} onClick={() => onPickSearched(a)} /></li>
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
