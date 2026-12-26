import { HERO, SURVEY_HREF } from "@/content/copy";
import { HeroSurvey } from "./HeroSurvey";
import { Icon } from "./Icon";
import { buttonClass, linkClass } from "./ui";

/**
 * The headline and the survey card. On a phone the card comes right after the headline
 * and subtext, before the buttons; on a wide screen it sits in the right-hand column. The
 * source order is the reading order in both.
 */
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
      <div className="relative mx-auto grid max-w-6xl gap-x-12 gap-y-8 px-4 pt-12 pb-16 sm:px-6 sm:pt-20 lg:grid-cols-[1.15fr_1fr]">
        <div className="lg:col-start-1 lg:row-start-1 lg:self-end">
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
        </div>
        <div className="min-w-0 lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:self-center">
          <HeroSurvey />
        </div>
        <div className="lg:col-start-1 lg:row-start-2 lg:self-start">
          <div className="flex flex-wrap items-center gap-x-6 gap-y-4">
            <a href={SURVEY_HREF} className={buttonClass}>
              {HERO.cta}
            </a>
            <a href="#xray" className={linkClass}>
              {HERO.secondary}
            </a>
          </div>
          <ul aria-label="Privacy in short" className="mt-5 grid gap-2 font-semibold sm:text-lg">
            {HERO.trust.map((line) => (
              <li key={line} className="flex items-start gap-2">
                <Icon name="check" className="mt-0.5 h-5 w-5 shrink-0 text-brand-strong sm:mt-1" />
                {line}
              </li>
            ))}
          </ul>
          <p className="mt-6 max-w-xl rounded-2xl border border-border/40 bg-surface p-4 text-muted">
            {HERO.status}
          </p>
        </div>
      </div>
    </section>
  );
}
