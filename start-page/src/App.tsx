import { useReducer, useState, type ReactNode } from "react";
import { MotionConfig } from "motion/react";
import { INSTRUMENTS, formatLength, initialState, plan, reducer, sessionParams, type Action } from "./lib/jam";
import { Row, Word } from "./start/Row";
import { ArtistPanel } from "./start/ArtistPanel";
import { GenrePanel } from "./start/GenrePanel";
import { SettingsPanel } from "./start/SettingsPanel";
import { ModePanel } from "./start/ModePanel";
import { BandColumn } from "./start/BandColumn";
import "./start/start.css";

type RowId = "instrument" | "artists" | "genre" | "settings" | "mode";

// Shown before "more": the instruments most people play. The rest appear on demand (a chosen one always stays shown).
const MAIN_INSTRUMENTS = ["Guitar", "Piano", "Bass", "Drums", "Voice"];

const Muted = ({ children }: { children: ReactNode }) => <span className="ro-muted">{children}</span>;

export default function App() {
  const [state, dispatch] = useReducer(reducer, initialState);
  const [open, setOpen] = useState<RowId | null>("instrument");
  const [moreInstruments, setMoreInstruments] = useState(false);
  const toggle = (id: RowId) => setOpen(o => (o === id ? null : id));

  // Picking what you play moves straight on to the artists, the next thing that needs choosing.
  const act = (a: Action) => {
    dispatch(a);
    if (a.type === "instrument" && state.instrument !== a.name && !state.artists.length) setOpen("artists");
  };

  // START hands the session to the Flask /session page through the query string.
  const start = () => { window.location.href = `/session?${sessionParams(state)}`; };

  const p = plan(state);
  const artists = state.artists.length > 2
    ? <>{state.artists.slice(0, 2).join(" + ")} <Muted>+ {state.artists.length - 2} more</Muted></>
    : state.artists.map((a, i) => <span key={a}>{i > 0 && <Muted> + </Muted>}{a}</span>);
  const allAuto = state.genres.length > 0 && state.genres.every(g => state.autoGenres[g]);

  return (
    <MotionConfig reducedMotion="user">
      <div className="ro-page">
        <main className="ro-main">
          <h1 className="sr-only">Start a jam session</h1>
          <p className="ro-lede">Set up a jam: choose what you play and who you want to sound like, and we build a backing band around you.</p>
          <Row n="01" id="instrument" label="I play" open={open === "instrument"} onToggle={() => toggle("instrument")}
            empty={!state.instrument} value={state.instrument ?? "Choose an instrument"}>
            <div role="group" aria-label="What do you play?" className="ro-words">
              {[...MAIN_INSTRUMENTS, ...Object.keys(INSTRUMENTS).filter(n => !MAIN_INSTRUMENTS.includes(n))]
                .filter(name => moreInstruments || MAIN_INSTRUMENTS.includes(name) || state.instrument === name)
                .map(name => (
                  <Word key={name} size="lg" label={name} on={state.instrument === name} onClick={() => act({ type: "instrument", name })} />
                ))}
              <button type="button" className="ro-more" aria-expanded={moreInstruments} onClick={() => setMoreInstruments(m => !m)}>
                {moreInstruments ? "Fewer" : `${Object.keys(INSTRUMENTS).length - MAIN_INSTRUMENTS.length} more`}
              </button>
            </div>
            <p className="ro-note">Your instrument is left out of the band, so the part is yours to play.</p>
          </Row>

          <Row n="02" id="artists" label="In the style of" open={open === "artists"} onToggle={() => toggle("artists")}
            empty={!state.artists.length} value={state.artists.length ? artists : "Choose artists"}>
            <ArtistPanel state={state} dispatch={act} />
          </Row>

          <Row n="03" id="genre" label="Genre" open={open === "genre"} onToggle={() => toggle("genre")}
            empty={!state.genres.length}
            value={state.genres.length ? <>{state.genres.join(" + ")}{allAuto && <Muted> from your artists</Muted>}</> : "Choose a genre"}>
            <GenrePanel state={state} dispatch={act} />
          </Row>

          <Row n="04" id="settings" label="Key, tempo, length" open={open === "settings"} onToggle={() => toggle("settings")}
            empty={false}
            value={<>{state.root ? `${state.root} ${state.mode}` : <Muted>Any key</Muted>}<Muted> / </Muted>{p.anyTempo ? <Muted>Auto tempo</Muted> : `${p.tempo} BPM`}<Muted> / </Muted>{formatLength(p.seconds)}</>}>
            <SettingsPanel state={state} dispatch={act} />
          </Row>

          <Row n="05" id="mode" label="Mode" open={open === "mode"} onToggle={() => toggle("mode")}
            empty={false}
            value={state.sessionMode === "call"
              ? <>Call and response<Muted> / {state.bars} bar{state.bars > 1 ? "s" : ""}</Muted></>
              : "Play along"}>
            <ModePanel state={state} dispatch={act} />
          </Row>

          <p className="ro-credits">
            <a href="/static/start/credits.html" target="_blank" rel="noopener">Photo credits</a>
          </p>
        </main>
        <BandColumn state={state} onStart={start} />
      </div>
    </MotionConfig>
  );
}
