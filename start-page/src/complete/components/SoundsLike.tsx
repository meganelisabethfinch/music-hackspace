import { motion } from "motion/react";
import { PhotoBackdrop } from "../../components/Pad";
import { PHOTO_BASE, slug } from "../../lib/photos";
import type { ArtistMatch } from "../data";

// Same pad look as the start page's artist pads (photo, dimming, scrim), not pressable. The closest match is lit
// with the accent ring.
function ArtistPad({ artist, top }: { artist: ArtistMatch; top: boolean }) {
  return (
    <li className="flex flex-col gap-2">
      <div className="relative flex aspect-square items-end overflow-hidden rounded-panel border border-line bg-panel-2 p-2.5 shadow-[inset_0_1px_0_rgba(255,255,255,0.05),0_2px_0_rgba(0,0,0,0.4)]">
        <PhotoBackdrop src={`${PHOTO_BASE}/${slug(artist.name)}.webp`} armed={top} eager />
        {top && <span aria-hidden className="pointer-events-none absolute inset-0 rounded-panel border-2 border-accent" />}
        <span className="relative flex w-full items-end justify-between gap-2 leading-tight [text-shadow:0_1px_2px_rgba(0,0,0,0.7)]">
          <span className="text-[15px] font-medium">{artist.name}</span>
          <span className={`font-mono text-sm font-semibold ${top ? "text-accent" : "text-ink"}`}>{artist.match}%</span>
        </span>
      </div>
      <div className="h-1 overflow-hidden rounded-sm bg-line-strong" aria-hidden>
        <motion.div className="h-full bg-accent" initial={{ width: 0 }} animate={{ width: `${artist.match}%` }}
                    transition={{ duration: 0.4, ease: "easeOut" }} />
      </div>
      <p className="m-0 text-[13px] leading-snug text-muted">{artist.why}</p>
    </li>
  );
}

export function SoundsLike({ artists }: { artists: ArtistMatch[] }) {
  return (
    <section aria-labelledby="sounds-like" className="rounded-panel border border-line bg-panel p-5 shadow-[inset_0_1px_0_rgba(255,255,255,0.04)]">
      <h2 id="sounds-like" className="m-0 text-base font-semibold">You sounded most like</h2>
      <p className="mb-4 mt-1 text-sm text-muted">Matched on how you played: timing, note choice and phrasing.</p>
      <ol className="m-0 grid list-none grid-cols-3 gap-3 p-0">
        {artists.map((a, i) => <ArtistPad key={a.name} artist={a} top={i === 0} />)}
      </ol>
    </section>
  );
}
