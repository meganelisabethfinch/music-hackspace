import { useEffect, useMemo, useRef, useState } from "react";
import { LitButton } from "../../components/LitButton";
import { formatTime } from "../data";
import type { Playback } from "../analyse";

const PX = 90;     // pixels per second of the take
const ROW = 6;     // pixels per semitone
const STRIP = 36;  // chord names and beat numbers above the notes
const MIC_PLAYBACK_GAIN = 3;

/** The backing as it was heard: a generated loop's mix (backing + calls), else the file itself. */
export const heardBacking = (file: string | null | undefined) =>
  file ? `/media/${file.replace(/\/backing\.wav$/, "/mix.wav")}` : null;

export type Listen = "recording" | "notes";
const LISTEN: { id: Listen; label: string }[] = [
  { id: "recording", label: "Your recording" },
  { id: "notes", label: "Transcription" },
];

/** Volumes of what you hear of your playing (the recording or the synth) and of the backing for the mixer's position
 * (0 = you only, 1 = backing only): both full in the middle, each fading out towards the other end. */
export const mixVolumes = (m: number) => ({ recording: Math.min(1, 2 * (1 - m)), backing: Math.min(1, 2 * m) });

const hz = (pitch: number) => 440 * 2 ** ((pitch - 69) / 12);

// The transcription, played by a small synth: each note a triangle wave with a short attack and release, scheduled
// on an AudioContext against the take's clock (the take keeps playing, muted, so the playhead and seeking work the
// same in every mode).
class NoteSynth {
  private ctx: AudioContext | null = null;
  private out: GainNode | null = null;
  private voices: OscillatorNode[] = [];
  private volume = 1;

  level(v: number) { this.volume = v; if (this.out) this.out.gain.value = 0.5 * v; }

  start(notes: Playback["notes"], from: number) {
    this.stop();
    if (!this.ctx) {
      this.ctx = new AudioContext();
      const limiter = this.ctx.createDynamicsCompressor();  // chords add up: keep them from clipping
      this.out = this.ctx.createGain();
      this.out.gain.value = 0.5 * this.volume;
      this.out.connect(limiter).connect(this.ctx.destination);
    }
    const ctx = this.ctx, zero = ctx.currentTime + 0.03 - from;  // context time of take time 0
    void ctx.resume();
    for (const [s, e, pitch] of notes) {
      if (e <= from) continue;
      const on = Math.max(ctx.currentTime + 0.03, zero + s), off = Math.max(on + 0.05, zero + e);
      const osc = ctx.createOscillator(), env = ctx.createGain();
      osc.type = "triangle";
      osc.frequency.value = hz(pitch);
      env.gain.setValueAtTime(0, on);
      env.gain.linearRampToValueAtTime(0.25, on + 0.005);
      env.gain.exponentialRampToValueAtTime(0.12, on + 0.15);
      env.gain.setValueAtTime(0.12, off);
      env.gain.exponentialRampToValueAtTime(0.0001, off + 0.12);
      osc.connect(env).connect(this.out!);
      osc.start(on);
      osc.stop(off + 0.15);
      this.voices.push(osc);
    }
  }

  stop() {
    for (const v of this.voices) { try { v.stop(); } catch { /* already stopped */ } }
    this.voices = [];
  }

  close() { this.stop(); void this.ctx?.close(); this.ctx = null; }
}

// The take as recorded, or the transcribed notes on a synth; either one with the backing looped under it in sync (the
// take started with the backing, session.js), with a mixer between the two. Below, the transcription as a piano
// roll: notes on the chord's scale in the accent, the others hollow, and the chords along the top.
// Click the roll to move the playhead.
const NO_NOTES: Playback["notes"] = [];

type ChordMark = { start: number; end: number; label: string };
type BeatMark = { time: number; beat: number };

export function TakePlayer({ take, backing, playback, seconds, tempo, harmonyUrl, beatsUrl }: {
  take: string; backing: string | null; playback: Playback | null; seconds: number | null; tempo: number | null;
  harmonyUrl?: string | null; beatsUrl?: string | null;
}) {
  const takeEl = useRef<HTMLAudioElement>(null), backEl = useRef<HTMLAudioElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const synth = useRef(new NoteSynth());
  const micContext = useRef<AudioContext | null>(null);
  const [t, setT] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [listen, setListen] = useState<Listen>("recording");
  const [withBacking, setWithBacking] = useState(Boolean(backing));
  const [mix, setMix] = useState(0.5);
  const [duration, setDuration] = useState(seconds ?? 0);
  const [backingDuration, setBackingDuration] = useState(0);
  const [chordMarks, setChordMarks] = useState<ChordMark[]>([]);
  const [beatMarks, setBeatMarks] = useState<BeatMark[]>([]);

  useEffect(() => {
    const controller = new AbortController();
    const load = async (url: string) => {
      const response = await fetch(url, { signal: controller.signal });
      return response.ok ? response.json() : null;
    };
    if (harmonyUrl) void load(harmonyUrl).then(data => setChordMarks(data?.chords ?? [])).catch(() => {});
    if (beatsUrl) void load(beatsUrl).then(data => setBeatMarks(data?.beats ?? [])).catch(() => {});
    return () => controller.abort();
  }, [harmonyUrl, beatsUrl]);

  const notes = playback?.notes ?? NO_NOTES;
  const [lo, hi] = useMemo(() => {
    const ps = notes.map(n => n[2]);
    return ps.length ? [Math.min(...ps) - 2, Math.max(...ps) + 2] : [55, 79];
  }, [notes]);
  const width = Math.max(duration, 1) * PX, height = STRIP + (hi - lo + 1) * ROW;
  const y = (pitch: number) => STRIP + (hi - pitch) * ROW;

  const loopLength = backingDuration || playback?.length;
  const passes = loopLength ? Math.ceil(duration / loopLength) : 0;
  // Repeat the backing annotations in recording time.
  const chords = useMemo(() => {
    const out: { x0: number; x1: number; name: string }[] = [];
    if (!loopLength) return out;
    const marks: Playback["chords"] = chordMarks.length
      ? chordMarks.filter(c => c.label !== "N").map(c => [c.start, c.end, c.label])
      : playback?.chords ?? [];
    for (let k = 0; k < passes; k++)
      for (const [s, e, name] of marks)
        if (s < loopLength && k * loopLength + s < duration)
          out.push({ x0: (k * loopLength + s) * PX, x1: Math.min(k * loopLength + Math.min(e, loopLength), duration) * PX, name });
    return out;
  }, [chordMarks, playback, duration, loopLength, passes]);
  const beats = useMemo(() => {
    if (!loopLength) return [];
    return Array.from({ length: passes }, (_, k) => beatMarks
      .filter(mark => mark.time < loopLength && k * loopLength + mark.time < duration)
      .map(mark => ({ time: k * loopLength + mark.time, beat: mark.beat }))).flat();
  }, [beatMarks, duration, loopLength, passes]);
  const bar = tempo ? (4 * 60) / tempo : null;

  const sync = () => {
    const a = takeEl.current, b = backEl.current;
    if (!a || !b || !b.duration) return;
    const want = a.currentTime % b.duration, off = Math.abs(b.currentTime - want);
    if (off > 0.06 && off < b.duration - 0.06) b.currentTime = want;
  };

  // What each source plays. The take always runs (it is the clock), muted for the transcription.
  const mixing = withBacking && Boolean(backing);
  useEffect(() => {
    const a = takeEl.current, b = backEl.current, v = mixVolumes(mixing ? mix : 0);
    if (a) { a.muted = listen === "notes"; a.volume = v.recording; }
    if (b) { b.muted = !mixing; b.volume = v.backing; }
    synth.current.level(v.recording);
  }, [listen, mix, mixing]);

  // The synth follows the mode and the playhead: (re)scheduled from where the take is.
  useEffect(() => {
    if (playing && listen === "notes") synth.current.start(notes, takeEl.current!.currentTime);
    else synth.current.stop();
  }, [playing, listen, notes]);
  useEffect(() => () => synth.current.close(), []);
  useEffect(() => () => { void micContext.current?.close(); }, []);

  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    const tick = () => {
      const a = takeEl.current!;
      setT(a.currentTime);
      sync();
      const s = scroller.current, x = a.currentTime * PX;  // keep the playhead in view
      if (s && (x < s.scrollLeft || x > s.scrollLeft + s.clientWidth * 0.85)) s.scrollLeft = x - s.clientWidth * 0.15;
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing]);

  const toggle = async () => {
    const a = takeEl.current!, b = backEl.current;
    if (playing) { a.pause(); b?.pause(); setPlaying(false); return; }
    sync();
    try {
      if (!micContext.current && typeof AudioContext !== "undefined") {
        const ctx = new AudioContext();
        const gain = ctx.createGain();
        gain.gain.value = MIC_PLAYBACK_GAIN;
        const compressor = ctx.createDynamicsCompressor();
        compressor.threshold.value = -6;
        compressor.ratio.value = 12;
        ctx.createMediaElementSource(a).connect(gain).connect(compressor).connect(ctx.destination);
        micContext.current = ctx;
      }
      await Promise.all([a.play(), b?.play(), micContext.current?.resume()]);
      setPlaying(true);
    } catch { a.pause(); b?.pause(); }
  };

  const seek = (e: React.MouseEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const to = Math.max(0, Math.min(duration, ((e.clientX - box.left) / box.width) * duration));
    takeEl.current!.currentTime = to;
    setT(to);
    sync();
    if (playing && listen === "notes") synth.current.start(notes, to);
  };

  const ended = () => {
    backEl.current?.pause();
    setPlaying(false);
    takeEl.current!.currentTime = 0;
    setT(0);
    scroller.current?.scrollTo({ left: 0 });
  };

  const fits = notes.filter(n => n[3] === true).length, judged = notes.filter(n => n[3] !== null).length;
  return (
    <div className="mt-4 rounded-panel border border-line bg-panel-2 p-3.5">
      <audio ref={takeEl} src={take} preload="auto" onEnded={ended}
             onLoadedMetadata={e => Number.isFinite(e.currentTarget.duration) && setDuration(e.currentTarget.duration)} />
      {backing && <audio ref={backEl} src={backing} preload="auto" loop
                         onLoadedMetadata={e => Number.isFinite(e.currentTarget.duration) && setBackingDuration(e.currentTarget.duration)} />}
      <div className="flex flex-wrap items-center gap-3">
        <LitButton lit onClick={toggle} aria-label={playing ? "Pause" : "Play your take"}
                   className="h-9 rounded-control px-4 text-sm font-semibold text-accent-ink">
          {playing ? "Pause" : "Play"}
        </LitButton>
        <span className="font-mono text-sm text-muted">{formatTime(t)} / {formatTime(duration)}</span>
        {notes.length > 0 && <div role="radiogroup" aria-label="Listen to" className="flex overflow-hidden rounded-control border border-line">
          {LISTEN.map(l => (
            <button key={l.id} type="button" role="radio" aria-checked={listen === l.id} onClick={() => setListen(l.id)}
                    className={`h-9 px-3 text-sm ${listen === l.id ? "bg-raised text-ink" : "text-muted hover:text-ink"}`}>
              {l.label}
            </button>
          ))}
        </div>}
        {backing && (
          <button type="button" aria-pressed={withBacking} onClick={() => setWithBacking(w => !w)}
                  className={`h-9 rounded-control border px-3 text-sm ${withBacking ? "border-ink bg-raised text-ink" : "border-line text-muted hover:text-ink"}`}>
            {withBacking ? "Backing on" : "Backing off"}
          </button>
        )}
        {mixing && (
          <label className="flex items-center gap-2 text-xs text-muted">
            You
            <input type="range" min={0} max={1} step={0.01} value={mix} aria-label="Mix: your playing to the backing"
                   onChange={e => setMix(+e.target.value)} className="w-28"
                   style={{ ["--fill" as string]: `${mix * 100}%` }} />
            Backing
          </label>
        )}
        {chords.length > 0 && <span className="ml-auto flex items-center gap-3 text-xs text-muted">
          <span className="flex items-center gap-1.5"><span className="inline-block h-2 w-3.5 rounded-[2px] bg-accent" />fits the chord</span>
          <span className="flex items-center gap-1.5"><span className="inline-block h-2 w-3.5 rounded-[2px] border border-ink" />outside it</span>
        </span>}
      </div>
      {(playback || chords.length > 0 || beats.length > 0) && <div ref={scroller} className="mt-3 overflow-x-auto rounded-sm bg-bg">
        <svg width={width} height={height} onClick={seek} className="block cursor-pointer" role="img"
             aria-label={`Playback timeline with ${notes.length} player notes, ${chords.length} backing chord regions and ${beats.length} detected beats${judged ? `, ${fits} notes on the chord's scale` : ""}`}>
          {beats.map(({ time, beat }) => (
            <g key={time}>
              <line x1={time * PX} x2={time * PX} y1={STRIP - 17} y2={height} className={beat === 1 ? "stroke-line-strong" : "stroke-line"} />
              <text x={time * PX + 3} y={STRIP - 5} className="fill-muted font-mono text-[10px]">{beat}</text>
            </g>
          ))}
          {!beats.length && bar && Array.from({ length: Math.ceil(duration / bar) }, (_, i) => (
            <line key={i} x1={i * bar * PX} x2={i * bar * PX} y1={STRIP} y2={height} className="stroke-line" />
          ))}
          {chords.map((c, i) => (
            <g key={i}>
              <line x1={c.x0} x2={c.x0} y1={0} y2={height} className="stroke-line-strong" strokeDasharray="2 3" />
              {c.x1 - c.x0 > 24 && <text x={c.x0 + 4} y={14} className="fill-muted font-mono text-[11px]">{c.name}</text>}
            </g>
          ))}
          {notes.map(([s, e, p, fit], i) => {
            const on = s <= t && t < e;
            return (
              <rect key={i} x={s * PX} y={y(p) + 0.5} width={Math.max(2, (e - s) * PX)} height={ROW - 1} rx={1.5}
                    className={fit === false ? "fill-transparent stroke-ink" : fit ? "fill-accent" : "fill-muted"}
                    opacity={on ? 1 : 0.7} strokeWidth={fit === false ? 1 : 0}>
                <title>{`${formatTime(s)}`}</title>
              </rect>
            );
          })}
          <line x1={t * PX} x2={t * PX} y1={0} y2={height} className="stroke-ink" strokeWidth={1.5} />
        </svg>
      </div>}
    </div>
  );
}
