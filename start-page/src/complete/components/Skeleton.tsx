import type { CSSProperties } from "react";

// An empty, pulsing block standing in for content that is still loading (the .skeleton style in index.css). Size and
// shape come from className (and style); screen readers skip it (the panel's "Analysing…" status says what is
// happening).
export function Skeleton({ className = "", style }: { className?: string; style?: CSSProperties }) {
  return <span aria-hidden className={`skeleton ${className}`} style={style} />;
}
