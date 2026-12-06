import { useCallback, useEffect, useMemo, useState } from "react";
import { MotionConfig } from "motion/react";
import type { Matches, PageData, Persona } from "./data";
import { PLACEHOLDER_MATCHES, PLACEHOLDER_PERSONAS, PLACEHOLDER_SOUNDS_LIKE, PLACEHOLDER_SUMMARY } from "./placeholder";
import { analyseSession, liveId, peopleFor, playedSummary, takeUrl, type Analysis } from "./analyse";
import { SummaryPanel } from "./components/SummaryPanel";
import { heardBacking, TakePlayer } from "./components/TakePlayer";
import { SoundsLike } from "./components/SoundsLike";
import { PlayersLikeYou } from "./components/PlayersLikeYou";
import { PathToHero, PathSkeleton } from "./components/PathToHero";
import { JamDialog, reply, target, type Jams } from "./components/JamDialog";

type Status = { state: "none" } | { state: "listening" } | { state: "done"; analysis: Analysis };

// /complete: the session summary across the top, then who you sounded like (left) and players like you (right),
// then the path to your hero. When /session hands over its recording (?recording=, see analyse.ts), it goes to
// POST /api/analyse: every panel shows empty, pulsing skeletons while it runs, then the real results (how you played,
// from the take's measurements; who you sound like; who to jam with; the path). Without a recording, or if the
// analysis fails, the page shows the sample data in placeholder.ts.
export default function CompleteApp({ data }: { data: PageData }) {
  const [status, setStatus] = useState<Status>(() => (takeUrl(window.location.search) ? { state: "listening" } : { state: "none" }));
  const [jams, setJams] = useState<Jams>({});
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    const url = takeUrl(window.location.search);
    if (!url) return;
    let live = true;
    analyseSession(url, data.session, liveId(window.location.search))
      .then(analysis => live && setStatus({ state: "done", analysis }))
      .catch((e: Error) => {  // the page quietly keeps its sample data
        console.warn("Couldn't analyse the session:", e.message);
        if (live) setStatus({ state: "none" });
      });
    return () => { live = false; };
  }, [data.session]);

  const analysis = status.state === "done" ? status.analysis : null;
  const recording = takeUrl(window.location.search);
  const panel = analysis ? "real" : status.state === "listening" ? "analysing" : "sample";
  const people = useMemo(() => (analysis ? peopleFor(analysis, data.session.instrument) : {}), [analysis, data.session.instrument]);
  const personas = analysis
    ? Object.fromEntries((["mirror", "stretch", "foil"] as const).map(k => [k, people[analysis.matches[k].name]])) as Record<keyof Matches, Persona>
    : PLACEHOLDER_PERSONAS;

  const close = useCallback(() => setOpen(null), []);
  const who = analysis && open ? target(analysis, people, open, data.session.instrument) : null;
  const send = (text: string, slot: string) => {
    const key = open!, t = who!;
    setJams(j => ({ ...j, [key]: { state: "sent", slot, thread: [{ from: "me", text }, { from: "typing", text: `${t.persona.name} is listening to your take…` }] } }));
    setTimeout(() => setJams(j => ({
      ...j, [key]: { state: "booked", slot, thread: [j[key].thread[0], { from: "them", text: reply(t, slot) }] },
    })), 2200);
  };

  return (
    <MotionConfig reducedMotion="user">
      <main className="mx-auto flex max-w-[1320px] flex-col gap-6 px-8 pb-8 pt-5">
        <SummaryPanel data={data} state={panel}
                      summary={analysis ? playedSummary(analysis, data.metrics) : PLACEHOLDER_SUMMARY}
                      metrics={data.metrics}
                      played={data.transcription !== false && !(analysis && !analysis.metrics)}
                      player={recording && (
                        <TakePlayer take={recording} backing={data.backingUrl ?? heardBacking(data.session.file)} playback={analysis?.playback ?? null}
                                    harmonyUrl={data.harmonyUrl} beatsUrl={data.beatsUrl}
                                    seconds={analysis?.takeSeconds ?? null} tempo={data.session.tempo} />
                      )} />
        <div className="grid grid-cols-2 items-start gap-6 max-[900px]:grid-cols-1">
          <SoundsLike artists={analysis?.you_sound_like ?? PLACEHOLDER_SOUNDS_LIKE} state={panel} />
          <PlayersLikeYou matches={analysis?.matches ?? PLACEHOLDER_MATCHES} personas={personas} state={panel}
                          jams={jams} onJam={analysis ? setOpen : undefined} />
        </div>
        {panel === "analysing" && data.session.artists.length > 0 && <PathSkeleton hero={data.session.artists[0]} />}
        {analysis?.journey && <PathToHero analysis={analysis} people={people} jams={jams} onJam={setOpen} />}
      </main>
      {who && <JamDialog key={open} who={who} jam={jams[open!]} onSend={send} onClose={close} />}
    </MotionConfig>
  );
}
