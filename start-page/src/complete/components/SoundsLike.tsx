import { motion } from "motion/react";
import { PhotoBackdrop } from "../../components/Pad";
import { artistPhoto } from "../../lib/photos";
import { percent, type ArtistMatch } from "../data";
import { PanelTitle, type PanelState } from "./SampleBadge";
import { Skeleton } from "./Skeleton";

const PAD =
  "relative flex items-end overflow-hidden rounded-panel border border-line bg-panel-2 p-2.5 " +
  "shadow-[inset_0_1px_0_rgba(255,255,255,0.05),0_2px_0_rgba(0,0,0,0.4)]";

// Same look as the start page's artist pads (photo, dimming, scrim; a text pad when there is no photo), but not
// pressable. The closest match is lit with the accent ring.
function ArtistPad({ artist, top }: { artist: ArtistMatch; top: boolean }) {
  const photo = artistPhoto(artist.name);
  return (
    <li className="flex flex-col gap-2">
      <div className={`${PAD} ${photo ? "aspect-square" : "h-24"}`}>
        {photo && <PhotoBackdrop src={photo} armed={top} eager />}
        {top && <span aria-hidden className="pointer-events-none absolute inset-0 rounded-panel border-2 border-accent" />}
        <span className="relative flex w-full items-end justify-between gap-2 leading-tight [text-shadow:0_1px_2px_rgba(0,0,0,0.7)]">
          <span className="text-[15px] font-medium">{artist.name}</span>
          <span className={`font-mono text-sm font-semibold ${top ? "text-accent" : "text-ink"}`}>{percent(artist.score)}</span>
        </span>
      </div>
      <div className="h-1 overflow-hidden rounded-sm bg-line-strong" aria-hidden>
        <motion.div className="h-full bg-accent" initial={{ width: 0 }} animate={{ width: percent(artist.score) }}
                    transition={{ duration: 0.4, ease: "easeOut" }} />
      </div>
      <p className="m-0 text-[13px] leading-snug text-muted">{artist.tags.slice(0, 3).join(" · ")}</p>
    </li>
  );
}

// While the take is analysed: three empty pads in the shape of the real ones.
function PadSkeleton() {
  return (
    <li className="flex flex-col gap-2">
      <Skeleton className="aspect-square rounded-panel" />
      <Skeleton className="h-1 rounded-sm" />
      <Skeleton className="h-3 w-3/4 rounded-sm" />
    </li>
  );
}

export function SoundsLike({ artists, state = "sample" }: { artists: ArtistMatch[]; state?: PanelState }) {
  return (
    <section aria-labelledby="sounds-like" aria-busy={state === "analysing"} className="rounded-panel border border-line bg-panel p-5 shadow-[inset_0_1px_0_rgba(255,255,255,0.04)]">
      <PanelTitle id="sounds-like" title="You sounded most like" note="Matched on how you played: timing, note choice and sound." state={state} />
      <ol className="m-0 grid list-none grid-cols-3 gap-3 p-0">
        {state === "analysing"
          ? [0, 1, 2].map(i => <PadSkeleton key={i} />)
          : artists.slice(0, 3).map((a, i) => <ArtistPad key={a.name} artist={a} top={i === 0} />)}
      </ol>
    </section>
  );
}
