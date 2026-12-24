import type { ChangeEvent, KeyboardEvent, MouseEvent } from "react";

const chipCore =
  "inline-flex cursor-pointer items-center gap-2 border-2 border-border bg-surface font-semibold text-brand-strong transition select-none peer-checked:border-brand-strong peer-checked:bg-brand-strong peer-checked:text-on-brand peer-focus-visible:outline-3 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-focus hover:border-brand-strong";

export const chipClass = `${chipCore} min-h-11 rounded-full px-4 py-2`;

/**
 * The hero card's chips, sized for thumbs. On a phone, `wide` ones fill the row (one choice
 * per line) and `tile` ones fill a cell of a two-column grid, wrapping a long label onto two
 * lines; from the small breakpoint up, both are pills like the rest.
 */
const SIZES = {
  base: chipClass,
  large: `${chipCore} min-h-12 rounded-full px-5 py-2.5 text-lg`,
  wide: `${chipCore} min-h-12 w-full rounded-full px-5 py-2.5 text-lg sm:w-auto`,
  tile: `${chipCore} min-h-14 w-full rounded-2xl px-3 py-2 leading-snug sm:min-h-12 sm:w-auto sm:rounded-full sm:px-5 sm:py-2.5 sm:text-lg`,
} as const;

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
  onClick,
  onKeyDown,
  onKeyUp,
  invalid,
  describedBy,
  required,
  size = "base",
}: {
  id?: string;
  type: "checkbox" | "radio";
  name: string;
  value: string;
  label: string;
  checked: boolean;
  onChange: (e: ChangeEvent<HTMLInputElement>) => void;
  onClick?: (e: MouseEvent<HTMLInputElement>) => void;
  onKeyDown?: (e: KeyboardEvent<HTMLInputElement>) => void;
  onKeyUp?: (e: KeyboardEvent<HTMLInputElement>) => void;
  invalid?: boolean;
  describedBy?: string;
  required?: boolean;
  size?: keyof typeof SIZES;
}) {
  const fill = size === "wide" || size === "tile";
  return (
    <label
      className={fill ? "relative flex w-full sm:inline-flex sm:w-auto" : "relative inline-flex"}
    >
      <input
        id={id}
        type={type}
        name={name}
        value={value}
        checked={checked}
        required={required}
        onChange={onChange}
        onClick={onClick}
        onKeyDown={onKeyDown}
        onKeyUp={onKeyUp}
        aria-invalid={invalid || undefined}
        aria-describedby={describedBy}
        className="peer sr-only"
      />
      <span className={SIZES[size]}>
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
