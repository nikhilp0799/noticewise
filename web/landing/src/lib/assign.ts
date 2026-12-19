/**
 * Palette assignment for the A/B test. A new visitor gets a palette at random, kept in one
 * first-party cookie that holds only the palette name. `?theme=<name>` shows a palette for
 * review without touching the cookie, and such visits are neither assigned nor counted.
 */
import { PALETTES, isPalette, type Palette } from "@/theme/palettes";

export const PALETTE_COOKIE = "nw_palette";
export const PALETTE_COOKIE_MAX_AGE = 60 * 60 * 24 * 90; // 90 days
export const THEME_PARAM = "theme";

/** A uniform random palette, from the platform's cryptographic random source. */
export function randomPalette(random: () => number = cryptoRandom): Palette {
  const i = Math.min(PALETTES.length - 1, Math.floor(random() * PALETTES.length));
  return PALETTES[i] as Palette;
}

function cryptoRandom(): number {
  const buf = new Uint32Array(1);
  crypto.getRandomValues(buf);
  return (buf[0] as number) / 2 ** 32;
}

export type Resolution = {
  palette: Palette;
  /** Shown because of `?theme=`: surveys are tagged and left out of the comparison. */
  override: boolean;
  /** A new assignment: set the cookie and count a visit. */
  assigned: boolean;
};

export function resolvePalette(
  cookie: string | undefined,
  themeParam: string | null,
  random?: () => number,
): Resolution {
  if (isPalette(themeParam)) return { palette: themeParam, override: true, assigned: false };
  if (isPalette(cookie)) return { palette: cookie, override: false, assigned: false };
  return { palette: randomPalette(random), override: false, assigned: true };
}

/** Whether the page was opened with a valid `?theme=` for this palette (browser side). */
export function isOverride(search: string, palette: Palette): boolean {
  return new URLSearchParams(search).get(THEME_PARAM) === palette;
}
