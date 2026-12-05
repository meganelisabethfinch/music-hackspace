import { INSTRUMENTS, type JamState } from "../lib/jam";
import { Chip } from "./Chip";

export function InstrumentPicker({ state, onPick }: { state: JamState; onPick: (name: string) => void }) {
  return (
    <div role="group" aria-label="What do you play?" className="flex flex-wrap items-center gap-2 pb-3">
      <span className="mr-2 text-base font-semibold">I play</span>
      {Object.keys(INSTRUMENTS).map(name => (
        <Chip key={name} label={name} armed={state.instrument === name} onClick={() => onPick(name)} />
      ))}
    </div>
  );
}
