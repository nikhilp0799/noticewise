import { HOW } from "@/content/copy";
import { Icon } from "./Icon";
import { Section } from "./ui";

export function HowItWorks() {
  return (
    <Section id="how" eyebrow={HOW.eyebrow} title={HOW.title} tone="band">
      <ol className="grid gap-5 md:grid-cols-3">
        {HOW.steps.map((step, i) => (
          <li key={step.title} className="relative rounded-3xl bg-surface p-6 shadow-soft">
            <div className="flex items-center gap-3">
              <span className="grid h-12 w-12 place-items-center rounded-2xl bg-brand-strong text-on-brand">
                <Icon name={step.icon} />
              </span>
              <span className="text-sm font-bold text-muted">Step {i + 1}</span>
            </div>
            <h3 className="mt-4 text-xl font-bold">{step.title}</h3>
            <p className="mt-2 text-muted">{step.body}</p>
          </li>
        ))}
      </ol>
    </Section>
  );
}
