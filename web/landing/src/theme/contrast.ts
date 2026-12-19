/** WCAG 2.2 relative luminance and contrast ratio for #RRGGBB colours. */

const HEX = /^#[0-9a-fA-F]{6}$/;

export function isHex(colour: string): boolean {
  return HEX.test(colour);
}

function channel(byte: number): number {
  const c = byte / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

export function luminance(colour: string): number {
  if (!isHex(colour)) throw new Error(`not a #RRGGBB colour: ${colour}`);
  const [r, g, b] = [1, 3, 5].map((i) => channel(parseInt(colour.slice(i, i + 2), 16))) as [
    number,
    number,
    number,
  ];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

/** AA minimums: body text 4.5, large text (24px, or 18.66px bold) 3, UI and focus 3. */
export const AA = { text: 4.5, large: 3, ui: 3 } as const;
export type PairKind = keyof typeof AA;
