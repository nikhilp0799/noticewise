/**
 * The shared path of the forms (survey, "Talk to us", early access): size limit, honeypot,
 * rate limit, validation, minimum fill time, the cap across everyone, then save. Nothing from the request headers is stored or logged;
 * only rate-limit.ts reads the sender's address, and it keeps an HMAC in memory only.
 */
import type { z } from "zod";

import { fieldErrors } from "./forms";
import { senderKey, type RateLimiter } from "./rate-limit";
import { getStore, type CapKind, type PgStore } from "./store";

export const MAX_BODY_CHARS = 16_000;
export const MIN_FILL_MS = 3_000;

export type Reply = { ok: true } | { ok: false; message: string; fields?: Record<string, string> };

export const MESSAGES = {
  tooLarge: "That was more than we can take in one go. Please shorten it and send again.",
  badRequest: "Something went wrong sending that. Please try again.",
  invalid: "Please check the highlighted answers.",
  tooFast: "That was quick! Please check your answers, then send again.",
  rateLimited: "You've sent a few of these already. Please try again in a few minutes.",
  busy: "We're getting a lot of answers right now. Please try again in an hour.",
  offline: "We can't save answers right now. Please try again later.",
  failed: "Something went wrong on our side. Please try again in a moment.",
} as const;

function reply(status: number, body: Reply): Response {
  return Response.json(body, { status, headers: { "Cache-Control": "no-store" } });
}

type Spam = { website: string; elapsedMs: number };

export type IntakeOptions<S extends z.ZodType<Spam>> = {
  kind: Exclude<CapKind, "click">;
  schema: S;
  limiter: RateLimiter;
  /** The most rows `store.recent(kind)` may already count: per hour, or per day for
   * early access. */
  cap: number;
  save: (store: PgStore, data: z.output<S>) => Promise<void>;
  store?: () => Promise<PgStore | null>;
};

export async function intake<S extends z.ZodType<Spam>>(
  request: Request,
  options: IntakeOptions<S>,
): Promise<Response> {
  const text = await request.text();
  if (text.length > MAX_BODY_CHARS) return reply(413, { ok: false, message: MESSAGES.tooLarge });

  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return reply(400, { ok: false, message: MESSAGES.badRequest });
  }
  if (typeof raw !== "object" || raw === null) {
    return reply(400, { ok: false, message: MESSAGES.badRequest });
  }

  // Honeypot: people never see this field. A bot that fills it is told it worked.
  const website = (raw as Record<string, unknown>).website;
  if (typeof website === "string" && website.trim() !== "") return reply(200, { ok: true });

  if (!options.limiter.allow(senderKey(request.headers))) {
    return reply(429, { ok: false, message: MESSAGES.rateLimited });
  }

  const parsed = options.schema.safeParse(raw);
  if (!parsed.success) {
    return reply(400, { ok: false, message: MESSAGES.invalid, fields: fieldErrors(parsed.error) });
  }
  if (parsed.data.elapsedMs < MIN_FILL_MS) {
    return reply(400, { ok: false, message: MESSAGES.tooFast });
  }

  try {
    const store = await (options.store ?? getStore)();
    if (!store) return reply(503, { ok: false, message: MESSAGES.offline });
    if ((await store.recent(options.kind)) >= options.cap) {
      return reply(503, { ok: false, message: MESSAGES.busy });
    }
    await options.save(store, parsed.data);
  } catch (error) {
    // The error only: never the request, its headers or its body.
    console.error(`noticewise ${options.kind}: save failed:`, (error as Error).message);
    return reply(500, { ok: false, message: MESSAGES.failed });
  }
  return reply(200, { ok: true });
}
