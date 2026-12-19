import { FAQ } from "@/content/copy";
import { Section, linkClass } from "./ui";

export function Faq() {
  return (
    <Section id="faq" title={FAQ.title} tone="band">
      <div className="grid max-w-3xl gap-3">
        {FAQ.items.map((item) => (
          <details key={item.q} className="group rounded-2xl bg-surface p-5 shadow-soft">
            <summary className="flex cursor-pointer list-none items-center justify-between gap-4 text-lg font-bold [&::-webkit-details-marker]:hidden">
              {item.q}
              <span
                aria-hidden="true"
                className="grid h-8 w-8 shrink-0 place-items-center rounded-full border border-border text-xl transition group-open:rotate-45"
              >
                +
              </span>
            </summary>
            <p className="mt-3 text-muted">{item.a}</p>
            {"link" in item && item.link ? (
              <p className="mt-3">
                <a href={item.link.href} className={linkClass} rel="noopener noreferrer">
                  {item.link.text}
                </a>
              </p>
            ) : null}
          </details>
        ))}
      </div>
    </Section>
  );
}
