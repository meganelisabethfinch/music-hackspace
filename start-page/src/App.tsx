import { useReducer } from "react";
import { MotionConfig } from "motion/react";
import { initialState, reducer, sessionParams } from "./lib/jam";
import { ModePicker } from "./components/ModePicker";
import { InstrumentPicker } from "./components/InstrumentPicker";
import { ArtistPicker } from "./components/ArtistPicker";
import { GenrePicker } from "./components/GenrePicker";
import { Settings } from "./components/Settings";
import { SessionSheet } from "./components/SessionSheet";

export default function App() {
  const [state, dispatch] = useReducer(reducer, initialState);

  // START hands the session to the Flask /session page through the query string.
  const start = () => { window.location.href = `/session?${sessionParams(state)}`; };

  return (
    <MotionConfig reducedMotion="user">
      <div className="mx-auto max-w-[1320px] px-8 pb-8 pt-5">
        <div className="grid grid-cols-[minmax(0,1fr)_400px] items-start gap-8">
          <main>
            <header className="mb-4">
              <h1 className="m-0 text-3xl font-semibold tracking-tight">Start a jam session</h1>
              <p className="mt-1.5 text-[15px] text-muted">Pick who and what you want to play like, and we build a backing band around you. Exact parameters may change.</p>
            </header>
            <ModePicker state={state} dispatch={dispatch} />
            <InstrumentPicker state={state} onPick={name => dispatch({ type: "instrument", name })} />
            <ArtistPicker
              state={state}
              onToggle={name => dispatch({ type: "artist", name })}
              onPickSearched={(name, tags) => dispatch({ type: "searchedArtist", name, tags })}
            />
            <GenrePicker
              state={state}
              onToggle={name => dispatch({ type: "genre", name })}
              onMore={() => dispatch({ type: "genresExpanded" })}
            />
            <Settings state={state} dispatch={dispatch} />
            <p className="mt-4 text-sm text-muted">
              <a href="/static/start/credits.html" target="_blank" rel="noopener" className="underline underline-offset-2 hover:text-ink">Photo credits</a>
            </p>
          </main>
          <SessionSheet state={state} onStart={start} />
        </div>
      </div>
    </MotionConfig>
  );
}
