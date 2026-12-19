/**
 * Rate limiting without storing an IP address.
 *
 * The limiter keys each sender by an HMAC of their IP address made with a random key that
 * exists only in this process's memory. The IP itself is never kept, and the key is never
 * written anywhere, so a stored HMAC could not be reversed or matched later. Entries
 * expire with their window.
 *
 * The honest limit: on Vercel each server instance has its own memory, so this does not
 * hold across instances. The hourly cap in the database (lib/intake.ts) is the backstop.
 */
import { createHmac, randomBytes } from "node:crypto";

const PROCESS_KEY = randomBytes(32);
const MAX_KEYS = 10_000;

/** This is the only module that reads the sender's address, and it never stores it. */
export function senderKey(headers: Headers): string {
  const forwarded = headers.get("x-forwarded-for")?.split(",")[0]?.trim();
  const ip = forwarded || headers.get("x-real-ip")?.trim() || "unknown";
  return createHmac("sha256", PROCESS_KEY).update(ip).digest("base64url");
}

export class RateLimiter {
  private readonly hits = new Map<string, number[]>();

  constructor(
    readonly limit: number,
    readonly windowMs: number,
    private readonly now: () => number = Date.now,
  ) {}

  /** Records a send and says whether it is within the limit. */
  allow(key: string): boolean {
    const t = this.now();
    const recent = (this.hits.get(key) ?? []).filter((h) => t - h < this.windowMs);
    if (recent.length >= this.limit) {
      this.hits.set(key, recent);
      return false;
    }
    recent.push(t);
    this.hits.delete(key); // re-insert so the map stays in least-recently-used order
    this.hits.set(key, recent);
    this.trim();
    return true;
  }

  get size(): number {
    return this.hits.size;
  }

  private trim(): void {
    while (this.hits.size > MAX_KEYS) {
      const oldest = this.hits.keys().next().value;
      if (oldest === undefined) break;
      this.hits.delete(oldest);
    }
  }
}
