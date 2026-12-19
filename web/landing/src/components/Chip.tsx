import type { ChangeEvent } from "react";

export const chipClass =
  "inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-full border-2 border-border bg-surface px-4 py-2 font-semibold text-brand-strong transition select-none peer-checked:border-brand-strong peer-checked:bg-brand-strong peer-checked:text-on-brand peer-focus-visible:outline-3 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-focus hover:border-brand-strong";

/** A checkbox or radio styled as a chip: the native input stays in the page for keyboards
 * and screen readers, only visually hidden. */
export function Chip({
  id,
  type,
  name,
  value,
  label,
  checked,
  onChange,
  invalid,
  describedBy,
  required,
}: {
  id?: string;
  type: "checkbox" | "radio";
  name: string;
  value: string;
  label: string;
  checked: boolean;
  onChange: (e: ChangeEvent<HTMLInputElement>) => void;
  invalid?: boolean;
  describedBy?: string;
  required?: boolean;
}) {
  return (
    <label className="relative inline-flex">
      <input
        id={id}
        type={type}
        name={name}
        value={value}
        checked={checked}
        required={required}
        onChange={onChange}
        aria-invalid={invalid || undefined}
        aria-describedby={describedBy}
        className="peer sr-only"
      />
      <span className={chipClass}>
        {type === "checkbox" ? (
          <span aria-hidden="true" className="text-sm">
            {checked ? "✓" : "+"}
          </span>
        ) : null}
        {label}
      </span>
    </label>
  );
}
