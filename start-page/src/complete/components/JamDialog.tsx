import { useEffect, useRef, useState } from "react";
import type { Matches, Persona } from "../data";
import type { Analysis } from "../analyse";

// Jam requests are simulated for the demo: nothing leaves the page. The other player answers after a moment.
export const SLOTS = ["Tonight", "Thu evening", "Sat afternoon", "Next week"];
export type Message = { from: "me" | "them" | "typing"; text: string };
export type Jam = { state: "sent" | "booked"; slot: string; thread: Message[] };
export type Jams = Record<string, Jam>;

export const KIND_LABEL: Record<keyof Matches, string> = { mirror: "Plays like you", stretch: "Stretches you", foil: "Challenges you" };

export type Target = {
  persona: Persona; artist: string; where: string; styles: string[]; mood?: string;
  inst: string; key: string; tempo: number;
};

/** Who a request goes to ("match:mirror" or "step:2") and what the player would like to learn from them. */
export function target(a: Analysis, people: Record<string, Persona>, jamKey: string, instrument: string): Target {
  const [kind, id] = jamKey.split(":");
  const base = {
    inst: instrument && instrument !== "other" ? instrument : "music",
    key: `${a.settings.key} ${a.settings.scale.replace("_", " ")}`,
    tempo: Math.round(a.settings.tempo),
  };
  if (kind === "match") {
    const m = a.matches[id as keyof Matches];
    return { ...base, persona: people[m.name], artist: m.name, where: KIND_LABEL[id as keyof Matches].toLowerCase(), styles: m.tags.slice(0, 2) };
  }
  const s = a.journey!.steps[+id];
  return {
    ...base, persona: people[s.name], artist: s.name, where: `stop ${+id + 1} on your path to ${a.journey!.hero}`,
    styles: s.learn.filter(l => l.kind !== "mood").map(l => l.tag), mood: s.learn.find(l => l.kind === "mood")?.tag,
  };
}

export function draft(t: Target) {
  const want = t.styles.length ? `I'd love to pick up some ${t.styles.join(" and ")}${t.mood ? ` and that ${t.mood} feel` : ""} from you.`
    : t.mood ? `I'd love to get that ${t.mood} feel from you.` : "I think we'd sound good together.";
  return `Hi ${t.persona.name}! I play ${t.inst}, lately in ${t.key} around ${t.tempo} bpm. ${want} Up for a jam?`;
}

/** The other player's reply, once they have "listened" to the take. */
export const reply = (t: Target, slot: string) =>
  `Hey! Just listened to your take, nice phrasing. ${slot} works for me. Bring your ${t.inst}` +
  `${t.styles[0] ? `, I'll show you some ${t.styles[0]} ideas` : ""}. Shall we start in ${t.key.split(" ")[0]} at ${t.tempo}?`;

export function JamButton({ jamKey, jams, onJam, small = false }: { jamKey: string; jams: Jams; onJam: (k: string) => void; small?: boolean }) {
  const j = jams[jamKey];
  const look = j?.state === "booked" ? "border-[#23573f] bg-[#163a2b] text-[#9ff0c8]"
    : j ? "border-line-strong bg-raised text-muted"
    : "border-accent text-accent hover:bg-accent hover:text-accent-ink";
  return (
    <button type="button" onClick={() => onJam(jamKey)}
            className={`whitespace-nowrap rounded-control border font-semibold transition-colors ${small ? "mt-auto h-8 px-2 text-xs" : "h-9 px-3.5 text-sm"} ${look}`}>
      {j?.state === "booked" ? `✓ Booked · ${j.slot}` : j ? "Request sent…" : "Jam"}
    </button>
  );
}

export function JamDialog({ who, jam, onSend, onClose }: {
  who: Target; jam: Jam | undefined; onSend: (text: string, slot: string) => void; onClose: () => void;
}) {
  const [text, setText] = useState(() => draft(who));
  const [slot, setSlot] = useState(SLOTS[2]);
  const [share, setShare] = useState(true);
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    box.current?.focus();
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);

  const ghost = "h-9 rounded-control border border-line bg-panel-2 px-3.5 text-sm font-medium text-ink hover:border-line-strong";
  return (
    <div role="dialog" aria-modal="true" aria-labelledby="jam-title" onClick={e => { if (e.target === e.currentTarget) onClose(); }}
         className="fixed inset-0 z-20 flex items-center justify-center bg-[rgba(5,6,8,0.7)]">
      <div className="w-[min(480px,92vw)] rounded-[14px] border border-line-strong bg-panel p-5 shadow-[0_20px_60px_rgba(0,0,0,0.5)]">
        <h3 id="jam-title" className="m-0 text-lg font-semibold">Jam with {who.persona.name}</h3>
        <p className="mb-3 mt-0.5 text-[13px] text-muted">{who.persona.instrument} · {who.persona.distance} · plays like {who.artist} · {who.where}</p>
        {jam ? (
          <>
            <div className="flex flex-col gap-2">
              {jam.thread.map((m, i) => (
                <div key={i} className={`max-w-[85%] whitespace-pre-wrap rounded-xl px-3 py-2 text-[13px] leading-snug ${
                  m.from === "me" ? "self-end rounded-br bg-accent text-accent-ink" : `self-start rounded-bl bg-raised ${m.from === "typing" ? "italic text-muted" : ""}`}`}>
                  {m.text}
                </div>
              ))}
            </div>
            <div className="mt-3.5 flex justify-end"><button type="button" className={ghost} onClick={onClose}>Close</button></div>
          </>
        ) : (
          <>
            <textarea ref={box} value={text} onChange={e => setText(e.target.value)} aria-label="Your message"
                      className="min-h-[120px] w-full resize-y rounded-control border border-line bg-panel-2 p-2.5 text-sm text-ink" />
            <div className="my-2.5 flex flex-wrap gap-1.5">
              {SLOTS.map(s => (
                <button key={s} type="button" onClick={() => setSlot(s)}
                        className={`rounded-full border px-2.5 py-1 text-xs ${s === slot ? "border-accent bg-accent text-accent-ink" : "border-line bg-panel-2 text-ink"}`}>
                  {s}
                </button>
              ))}
            </div>
            <label className="flex items-center gap-1.5 text-[13px] text-muted">
              <input type="checkbox" checked={share} onChange={e => setShare(e.target.checked)} /> Share my take and style (not my contact details)
            </label>
            <div className="mt-3.5 flex justify-between gap-2">
              <button type="button" className={ghost} onClick={onClose}>Cancel</button>
              <button type="button" onClick={() => onSend(`${text.trim()}\n\nWhen: ${slot}${share ? "\n🎧 my take and style attached" : ""}`, slot)}
                      className="h-9 rounded-control border border-accent bg-accent px-3.5 text-sm font-semibold text-accent-ink">
                Send jam request
              </button>
            </div>
          </>
        )}
        <p className="mb-0 mt-3 text-[11px] text-muted">Simulated for the demo: no message is sent. Contact details are shared only once both players accept.</p>
      </div>
    </div>
  );
}
