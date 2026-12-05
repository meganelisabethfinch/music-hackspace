import { MotionConfig } from "motion/react";
import type { PageData } from "./data";
import { PLACEHOLDER_MATCHES, PLACEHOLDER_PERSONAS, PLACEHOLDER_SOUNDS_LIKE, PLACEHOLDER_SUMMARY } from "./placeholder";
import { SummaryPanel } from "./components/SummaryPanel";
import { SoundsLike } from "./components/SoundsLike";
import { PlayersLikeYou } from "./components/PlayersLikeYou";

// /complete: the session summary across the top, then who you sounded like (left) and players like you (right).
// The settings and buttons are real; every result comes from placeholder.ts and is marked "Sample data".
export default function CompleteApp({ data }: { data: PageData }) {
  return (
    <MotionConfig reducedMotion="user">
      <main className="mx-auto flex max-w-[1320px] flex-col gap-6 px-8 pb-8 pt-5">
        <SummaryPanel data={data} summary={PLACEHOLDER_SUMMARY} />
        <div className="grid grid-cols-2 items-start gap-6 max-[900px]:grid-cols-1">
          <SoundsLike artists={PLACEHOLDER_SOUNDS_LIKE} />
          <PlayersLikeYou matches={PLACEHOLDER_MATCHES} personas={PLACEHOLDER_PERSONAS} />
        </div>
      </main>
    </MotionConfig>
  );
}
