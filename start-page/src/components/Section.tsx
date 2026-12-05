import type { ReactNode } from "react";

export function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="border-t border-line py-3">
      <h2 id={id} className="mb-2.5 text-base font-semibold">{title}</h2>
      {children}
    </section>
  );
}
