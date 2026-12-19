import { FOOTER, NAV, TALK, TALK_HREF } from "@/content/copy";
import { Logo } from "./Logo";

export function Footer() {
  return (
    <footer className="border-t border-border/30 bg-surface-alt" aria-labelledby="privacy-notice">
      <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <Logo />
          <nav aria-label="Footer">
            <ul className="flex flex-wrap gap-x-5 gap-y-2">
              {NAV.map((item) => (
                <li key={item.href}>
                  <a href={item.href} className="font-semibold text-muted hover:text-text">
                    {item.label}
                  </a>
                </li>
              ))}
              <li>
                <a
                  href={TALK_HREF}
                  className="font-semibold text-brand-strong underline underline-offset-4"
                >
                  {TALK.cta}
                </a>
              </li>
            </ul>
          </nav>
        </div>
        <h2 id="privacy-notice" className="mt-10 text-xl font-bold">
          {FOOTER.title}
        </h2>
        <dl className="mt-4 grid gap-x-8 gap-y-4 text-sm sm:grid-cols-2">
          {FOOTER.items.map(([term, text]) => (
            <div key={term}>
              <dt className="font-bold">{term}</dt>
              <dd className="mt-1 text-muted">{text}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-10 text-sm text-muted">{FOOTER.bottom}</p>
      </div>
    </footer>
  );
}
