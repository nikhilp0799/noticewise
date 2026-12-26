/**
 * Assignment for the two tests: the palette (A/B/C) and the planned price shown in the
 * pricing section (2026-12-25). A new visitor gets each at random, independently, kept in
 * two first-party cookies that hold only the name. `?theme=<palette>` and `?offer=<price>`
 * show one for review: a review assigns nothing and is not counted.
 */
import { OFFERS, isOffer, type Offer } from "@/content/questions";
import { PALETTES, isPalette, type Palette } from "@/theme/palettes";

export const PALETTE_COOKIE = "nw_palette";
export const OFFER_COOKIE = "nw_offer";
export const PALETTE_COOKIE_MAX_AGE = 60 * 60 * 24 * 90; // 90 days, for both cookies
export const THEME_PARAM = "theme";
export const OFFER_PARAM = "offer";

function pick<T>(items: readonly T[], random: () => number): T {
  return items[Math.min(items.length - 1, Math.floor(random() * items.length))] as T;
}

/** A uniform random palette, from the platform's cryptographic random source. */
export function randomPalette(random: () => number = cryptoRandom): Palette {
  return pick(PALETTES, random);
}

export function randomOffer(random: () => number = cryptoRandom): Offer {
  return pick(OFFERS.values, random);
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

/**
 * `review` is true when the page is opened to review the other test (`?offer=`): a new
 * visitor then sees the first palette without being assigned or counted.
 */
export function resolvePalette(
  cookie: string | undefined,
  themeParam: string | null,
  random?: () => number,
  review = false,
): Resolution {
  if (isPalette(themeParam)) return { palette: themeParam, override: true, assigned: false };
  if (isPalette(cookie)) return { palette: cookie, override: false, assigned: false };
  if (review) return { palette: PALETTES[0], override: true, assigned: false };
  return { palette: randomPalette(random), override: false, assigned: true };
}

export type OfferResolution = { offer: Offer; override: boolean; assigned: boolean };

/** The planned price, the same way: `?offer=`, the cookie, or (unless reviewing) at random. */
export function resolveOffer(
  cookie: string | undefined,
  offerParam: string | null,
  random?: () => number,
  review = false,
): OfferResolution {
  if (isOffer(offerParam)) return { offer: offerParam, override: true, assigned: false };
  if (isOffer(cookie)) return { offer: cookie, override: false, assigned: false };
  if (review) return { offer: OFFERS.values[0], override: true, assigned: false };
  return { offer: randomOffer(random), override: false, assigned: true };
}

/** Whether the URL asks to review a palette or a price (server side, before assignment). */
export function isReviewUrl(params: URLSearchParams): boolean {
  return isPalette(params.get(THEME_PARAM)) || isOffer(params.get(OFFER_PARAM));
}

/**
 * Whether this page was opened to review what it shows (browser side): `?theme=` naming its
 * palette, or `?offer=` naming its price. Surveys and clicks made then are tagged, and left
 * out of the comparisons.
 */
export function isOverride(search: string, palette: Palette, offer?: Offer): boolean {
  const params = new URLSearchParams(search);
  return (
    params.get(THEME_PARAM) === palette ||
    (offer !== undefined && params.get(OFFER_PARAM) === offer)
  );
}
