/** UTM capture: utm_source, utm_medium and utm_campaign, normalised or dropped. */

export type Utm = { source: string | null; medium: string | null; campaign: string | null };

export const EMPTY_UTM: Utm = { source: null, medium: null, campaign: null };
const VALUE = /^[a-z0-9._-]{1,64}$/;
const STORAGE_KEY = "nw_utm";

/** Lower-cased, spaces and plus signs as underscores; anything else invalid is dropped. */
export function normaliseUtm(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const v = value
    .trim()
    .toLowerCase()
    .replace(/[\s+]+/g, "_");
  return VALUE.test(v) ? v : null;
}

export function readUtm(search: string | URLSearchParams): Utm {
  const params = typeof search === "string" ? new URLSearchParams(search) : search;
  return {
    source: normaliseUtm(params.get("utm_source")),
    medium: normaliseUtm(params.get("utm_medium")),
    campaign: normaliseUtm(params.get("utm_campaign")),
  };
}

export function hasUtm(utm: Utm): boolean {
  return utm.source !== null || utm.medium !== null || utm.campaign !== null;
}

export function sanitiseUtm(value: unknown): Utm {
  if (typeof value !== "object" || value === null) return EMPTY_UTM;
  const v = value as Record<string, unknown>;
  return {
    source: normaliseUtm(v.source),
    medium: normaliseUtm(v.medium),
    campaign: normaliseUtm(v.campaign),
  };
}

type SessionStore = Pick<Storage, "getItem" | "setItem">;

/**
 * The tab's UTM tags. A landing URL with tags replaces what the tab kept; without tags the
 * kept ones are used. Kept in sessionStorage for this tab only, never in a cookie.
 */
export function sessionUtm(search: string, storage: SessionStore | null): Utm {
  const fromUrl = readUtm(search);
  try {
    if (hasUtm(fromUrl)) {
      storage?.setItem(STORAGE_KEY, JSON.stringify(fromUrl));
      return fromUrl;
    }
    const kept = storage?.getItem(STORAGE_KEY);
    return kept ? sanitiseUtm(JSON.parse(kept)) : EMPTY_UTM;
  } catch {
    // Storage blocked (private mode, settings) or a corrupt value: use the URL only.
    return fromUrl;
  }
}

export function browserUtm(): Utm {
  let storage: SessionStore | null = null;
  try {
    storage = window.sessionStorage;
  } catch {
    storage = null;
  }
  return sessionUtm(window.location.search, storage);
}
