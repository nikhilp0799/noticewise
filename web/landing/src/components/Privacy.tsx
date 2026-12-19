import { PRIVACY } from "@/content/copy";
import { Icon, type IconName } from "./Icon";
import { Section } from "./ui";

const ICONS: IconName[] = ["lock", "eyeoff", "ban", "hand"];

export function Privacy() {
  return (
    <Section
      id="privacy"
      eyebrow={PRIVACY.eyebrow}
      title={PRIVACY.title}
      lead={PRIVACY.lead}
      tone="band"
    >
      <ul className="grid gap-5 sm:grid-cols-2">
        {PRIVACY.items.map((item, i) => (
          <li key={item.title} className="flex gap-4 rounded-3xl bg-surface p-6 shadow-soft">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-accent">
              <Icon name={ICONS[i] ?? "shield"} />
            </span>
            <div>
              <h3 className="text-lg font-bold">{item.title}</h3>
              <p className="mt-1 text-muted">{item.body}</p>
            </div>
          </li>
        ))}
      </ul>
      <p className="mt-6 max-w-3xl text-muted">{PRIVACY.honest}</p>
    </Section>
  );
}
