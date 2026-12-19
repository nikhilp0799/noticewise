import { HERO, SURVEY_HREF } from "@/content/copy";
import { Poll } from "./Poll";
import { buttonClass, linkClass } from "./ui";

export function Hero() {
  return (
    <section id="top" aria-labelledby="hero-title" className="relative overflow-hidden">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -top-32 -right-24 h-80 w-80 rounded-full bg-brand opacity-20 blur-3xl"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute top-40 -left-32 h-72 w-72 rounded-full bg-accent opacity-50 blur-3xl"
      />
      <div className="relative mx-auto grid max-w-6xl gap-12 px-4 pt-12 pb-16 sm:px-6 sm:pt-20 lg:grid-cols-[1.15fr_1fr] lg:items-center">
        <div>
          <p className="inline-flex items-center gap-2 rounded-full bg-accent px-3 py-1 text-sm font-bold">
            <span aria-hidden="true" className="h-2 w-2 rounded-full bg-brand-strong" />
            {HERO.badge}
          </p>
          <h1
            id="hero-title"
            className="mt-5 text-4xl leading-[1.1] font-bold tracking-tight sm:text-5xl lg:text-6xl"
          >
            {HERO.headline.map((line) => (
              <span key={line} className="block">
                {line}
              </span>
            ))}
          </h1>
          <p className="mt-6 max-w-xl text-lg text-muted sm:text-xl">{HERO.subhead}</p>
          <div className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-4">
            <a href={SURVEY_HREF} className={buttonClass}>
              {HERO.cta}
            </a>
            <a href="#xray" className={linkClass}>
              {HERO.secondary}
            </a>
          </div>
          <p className="mt-6 max-w-xl rounded-2xl border border-border/40 bg-surface p-4 text-muted">
            {HERO.status}
          </p>
        </div>
        <Poll />
      </div>
    </section>
  );
}
