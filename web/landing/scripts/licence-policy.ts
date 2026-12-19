/**
 * The same licence policy as tests/test_licences.py for the Python locks: no GPL-family
 * licence (GPL, AGPL; LGPL is fine) unless every alternative of an OR is GPL-family.
 */
const GPL = /\bA?GPL|GNU (AFFERO )?(GENERAL PUBLIC|GPL)|GPLV\d/i;
const LESSER = /LGPL|LESSER|LIBRARY GENERAL/i;
const COMMERCIAL = /COMMERCIAL/i;

export function isGpl(licence: string): boolean {
  const alternatives = licence
    .replace(/[()]/g, " ")
    .split(/\s+OR\s+|\s+or\s+|\//)
    .map((a) => a.trim())
    .filter(Boolean);
  const free = alternatives.filter((a) => !COMMERCIAL.test(a));
  return free.length > 0 && free.every((a) => GPL.test(a) && !LESSER.test(a));
}

export type LockPackage = { name: string; version: string; licence: string | null };

/** Every installed package in a package-lock.json (v3), with its declared licence. */
export function lockPackages(lock: {
  packages?: Record<string, { version?: string; license?: unknown }>;
}): LockPackage[] {
  return Object.entries(lock.packages ?? {})
    .filter(([path]) => path.startsWith("node_modules/"))
    .map(([path, p]) => ({
      name: path.slice(path.lastIndexOf("node_modules/") + "node_modules/".length),
      version: String(p.version ?? ""),
      licence: typeof p.license === "string" ? p.license : null,
    }));
}

export function review(packages: LockPackage[]): { gpl: LockPackage[]; unknown: LockPackage[] } {
  return {
    gpl: packages.filter((p) => p.licence !== null && isGpl(p.licence)),
    unknown: packages.filter((p) => p.licence === null),
  };
}
