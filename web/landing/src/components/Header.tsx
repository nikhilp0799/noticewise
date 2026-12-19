import { HERO, NAV, SURVEY_HREF, TALK, TALK_HREF } from "@/content/copy";
import { Logo } from "./Logo";

export function Header() {
  return (
    <header className="sticky top-0 z-30 border-b border-border/30 bg-bg/90 backdrop-blur">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:rounded-lg focus:bg-surface focus:px-4 focus:py-2"
      >
        Skip to content
      </a>
      <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
        <a href="#top" aria-label="noticewise, back to top">
          <Logo />
        </a>
        <nav aria-label="Main" className="flex items-center gap-1 sm:gap-2">
          <ul className="hidden items-center gap-1 md:flex">
            {NAV.map((item) => (
              <li key={item.href}>
                <a
                  href={item.href}
                  className="rounded-full px-3 py-2 font-semibold text-muted hover:text-text"
                >
                  {item.label}
                </a>
              </li>
            ))}
          </ul>
          <a
            href={TALK_HREF}
            className="rounded-full px-3 py-2 font-semibold text-brand-strong hover:underline"
          >
            {TALK.cta}
          </a>
          <a
            href={SURVEY_HREF}
            className="hidden rounded-full bg-brand-strong px-4 py-2 font-semibold text-on-brand sm:inline-flex"
          >
            {HERO.cta}
          </a>
        </nav>
      </div>
    </header>
  );
}
