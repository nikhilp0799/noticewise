import { CATCHES } from "@/content/copy";
import { Icon, type IconName } from "./Icon";
import { Section } from "./ui";

const ICONS: IconName[] = [
  "clock",
  "alert",
  "coins",
  "mute",
  "scale",
  "hourglass",
  "puzzle",
  "shield",
];

export function Catches() {
  return (
    <Section id="catches" eyebrow={CATCHES.eyebrow} title={CATCHES.title}>
      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {CATCHES.items.map(([title, body], i) => (
          <li key={title} className="rounded-2xl border border-border/40 bg-surface p-5">
            <span className="text-brand-strong">
              <Icon name={ICONS[i] ?? "doc"} />
            </span>
            <h3 className="mt-3 font-bold">{title}</h3>
            <p className="mt-1 text-sm text-muted">{body}</p>
          </li>
        ))}
      </ul>
    </Section>
  );
}
