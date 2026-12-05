import { LitButton } from "./LitButton";
import { PHOTO_SIZE } from "../lib/photos";

const BASE =
  "group flex aspect-square items-end rounded-panel border p-2.5 text-left font-medium leading-tight " +
  "shadow-[inset_0_1px_0_rgba(255,255,255,0.05),0_2px_0_rgba(0,0,0,0.4)]";

// Photo layers: the image, a dimming layer (lifts on hover, gone when armed) and a bottom scrim that keeps the label
// readable over any photo, light ones included.
export function PhotoBackdrop({ src, armed, eager }: { src: string; armed: boolean; eager: boolean }) {
  return (
    <>
      <img
        src={src}
        alt=""
        width={PHOTO_SIZE}
        height={PHOTO_SIZE}
        loading={eager ? "eager" : "lazy"}
        decoding="async"
        draggable={false}
        className="absolute inset-0 h-full w-full object-cover"
      />
      <span
        aria-hidden
        className={`pointer-events-none absolute inset-0 bg-bg transition-opacity duration-150 ${armed ? "opacity-0" : "opacity-25 group-hover:opacity-10"}`}
      />
      <span
        aria-hidden
        className="pointer-events-none absolute inset-0 bg-[linear-gradient(to_top,rgba(0,0,0,0.92)_0%,rgba(0,0,0,0.78)_40%,rgba(0,0,0,0)_85%)]"
      />
    </>
  );
}

export function Pad({ label, armed, onClick, size = "lg", photo, eager = false }: {
  label: string; armed: boolean; onClick: () => void; size?: "lg" | "sm"; photo?: string | null; eager?: boolean;
}) {
  const text = size === "lg" ? "text-[15px]" : "text-sm";
  if (photo) {
    return (
      <LitButton
        lit={armed}
        litStyle="ring"
        pressed={armed}
        onClick={onClick}
        backdrop={<PhotoBackdrop src={photo} armed={armed} eager={eager} />}
        className={`${BASE} ${text} border-line bg-panel-2 text-ink`}
      >
        <span className="[text-shadow:0_1px_2px_rgba(0,0,0,0.7)]">{label}</span>
      </LitButton>
    );
  }
  return (
    <LitButton
      lit={armed}
      pressed={armed}
      onClick={onClick}
      className={`${BASE} ${text} ${armed ? "border-accent" : "border-line bg-panel-2 text-ink hover:border-line-strong"}`}
    >
      {label}
    </LitButton>
  );
}

// The "+ More ..." pad: dashed, never armed, reports expansion instead of a pressed state.
export function MorePad({ label, expanded, onClick, size = "lg" }: { label: string; expanded: boolean; onClick: () => void; size?: "lg" | "sm" }) {
  return (
    <LitButton
      lit={false}
      aria-expanded={expanded}
      onClick={onClick}
      className={`${BASE} ${size === "lg" ? "text-[15px]" : "text-sm"} border-dashed border-line-strong bg-transparent text-muted hover:text-ink`}
    >
      {label}
    </LitButton>
  );
}
