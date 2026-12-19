/** Conversion rates with a 95 % Wilson interval, so small samples are not read as wins. */

export type Rate = { rate: number | null; low: number | null; high: number | null };

const Z95 = 1.959964;

export function wilson(successes: number, trials: number, z = Z95): Rate {
  if (trials <= 0) return { rate: null, low: null, high: null };
  const k = Math.min(successes, trials);
  const p = k / trials;
  const z2 = z * z;
  const denom = 1 + z2 / trials;
  const centre = (p + z2 / (2 * trials)) / denom;
  const half = (z * Math.sqrt((p * (1 - p)) / trials + z2 / (4 * trials * trials))) / denom;
  return { rate: p, low: Math.max(0, centre - half), high: Math.min(1, centre + half) };
}

export function percent(x: number | null, digits = 1): string {
  return x === null ? "–" : `${(x * 100).toFixed(digits)} %`;
}
