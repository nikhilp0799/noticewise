import type { ReactNode } from "react";

export const buttonClass =
  "inline-flex min-h-12 items-center justify-center gap-2 rounded-full bg-brand-strong px-6 py-3 text-base font-semibold text-on-brand shadow-soft transition hover:-translate-y-0.5 hover:shadow-lift active:translate-y-0 disabled:cursor-not-allowed disabled:opacity-80";

export const linkClass =
  "font-semibold text-brand-strong underline decoration-2 underline-offset-4 hover:decoration-4";

export function Section({
  id,
  eyebrow,
  title,
  lead,
  tone = "plain",
  children,
}: {
  id: string;
  eyebrow?: string;
  title: string;
  lead?: string;
  tone?: "plain" | "band";
  children: ReactNode;
}) {
  return (
    <section
      id={id}
      aria-labelledby={`${id}-title`}
      className={tone === "band" ? "bg-surface-alt" : undefined}
    >
      <div className="mx-auto max-w-6xl px-4 py-16 sm:px-6 sm:py-24">
        <header className="max-w-2xl">
          {eyebrow ? (
            <p className="text-sm font-bold tracking-wide text-brand-strong uppercase">{eyebrow}</p>
          ) : null}
          <h2
            id={`${id}-title`}
            tabIndex={-1}
            className="mt-2 text-3xl leading-tight font-bold sm:text-4xl"
          >
            {title}
          </h2>
          {lead ? <p className="mt-4 text-lg text-muted">{lead}</p> : null}
        </header>
        <div className="mt-10">{children}</div>
      </div>
    </section>
  );
}
