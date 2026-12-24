import { PRICING, SURVEY_HREF } from "@/content/copy";
import { Section, linkClass } from "./ui";

export function Pricing() {
  return (
    <Section id="pricing" eyebrow={PRICING.eyebrow} title={PRICING.title}>
      <div className="max-w-xl rounded-3xl border-2 border-dashed border-border bg-surface p-8 shadow-soft">
        <p className="inline-block rounded-full bg-accent px-3 py-1 text-sm font-bold">
          {PRICING.label}
        </p>
        <p className="mt-5 text-3xl font-bold">{PRICING.headline}</p>
        <p className="mt-1 text-xl text-muted">{PRICING.detail}</p>
        <p className="mt-6">
          <a href={SURVEY_HREF} className={linkClass}>
            {PRICING.ask}
          </a>
        </p>
      </div>
    </Section>
  );
}
