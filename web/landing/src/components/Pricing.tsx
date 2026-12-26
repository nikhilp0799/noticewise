import { PRICING, SURVEY_HREF } from "@/content/copy";
import { offerTarget, type Offer } from "@/content/questions";
import { EarlyAccessBox } from "./EarlyAccessBox";
import { Section, linkClass } from "./ui";

/**
 * The planned pricing: checking is free, and one paid option, picked at random per visitor
 * (the planned-price test). Choosing it is counted, and opens the truth: payment isn't
 * live, with early access instead. Nothing can be bought.
 */
export function Pricing({ offer }: { offer: Offer }) {
  const option = PRICING.offers[offer];
  return (
    <Section id="pricing" eyebrow={PRICING.eyebrow} title={PRICING.title}>
      <div className="max-w-xl rounded-3xl border-2 border-dashed border-border bg-surface p-8 shadow-soft">
        <p className="inline-block rounded-full bg-accent px-3 py-1 text-sm font-bold">
          {PRICING.label}
        </p>
        <p className="mt-5 text-3xl font-bold">{PRICING.headline}</p>
        <p className="mt-1 text-xl text-muted">{PRICING.detail}</p>

        <div className="mt-6 rounded-2xl border-2 border-border p-5">
          <p className="text-sm font-bold tracking-wide text-brand-strong uppercase">
            {PRICING.option}
          </p>
          <p className="mt-2 flex flex-wrap items-baseline justify-between gap-x-4">
            <span className="text-2xl font-bold">{option.name}</span>
            <span className="text-xl font-bold">{option.price}</span>
          </p>
          <p className="mt-1 text-muted">{option.what}</p>
          <div className="mt-4">
            <EarlyAccessBox
              id="offer-box"
              target={offerTarget(offer)}
              trigger={PRICING.choose(option.name)}
              triggerClass="inline-flex min-h-12 items-center justify-center rounded-full bg-brand-strong px-6 py-3 font-semibold text-on-brand shadow-soft"
              title={PRICING.notLive.title}
              body={PRICING.notLive.body}
            />
          </div>
        </div>

        <p className="mt-6">
          <a href={SURVEY_HREF} className={linkClass}>
            {PRICING.ask}
          </a>
        </p>
      </div>
    </Section>
  );
}
