/**
 * Click counts for "Remind me" and the planned prices. A click adds one to a daily count
 * per button; nothing else about it is kept. Like the forms, it is size-limited, rate
 * limited (the sender's address only as an in-memory HMAC) and capped across everyone. A
 * refused or failed count never shows the visitor an error: the button still opens.
 */
import { clickSchema } from "./forms";
import { CLICK_DAILY_CAP, CLICK_LIMITER } from "./limits";
import { senderKey, type RateLimiter } from "./rate-limit";
import { getStore, type PgStore } from "./store";

const MAX_BODY_CHARS = 200;

function reply(status: number, counted: boolean): Response {
  return Response.json(
    { ok: status < 300, counted },
    {
      status,
      headers: { "Cache-Control": "no-store" },
    },
  );
}

export async function counted(
  request: Request,
  limiter: RateLimiter = CLICK_LIMITER,
  store: () => Promise<PgStore | null> = getStore,
): Promise<Response> {
  const text = await request.text();
  if (text.length > MAX_BODY_CHARS) return reply(413, false);
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return reply(400, false);
  }
  const parsed = clickSchema.safeParse(raw);
  if (!parsed.success) return reply(400, false);
  if (!limiter.allow(senderKey(request.headers))) return reply(429, false);
  try {
    const db = await store();
    if (!db) return reply(503, false);
    if ((await db.recent("click")) >= CLICK_DAILY_CAP) return reply(503, false);
    await db.countClick(parsed.data.target, parsed.data.review);
  } catch (error) {
    // The error only: never the request, its headers or its body.
    console.error("noticewise click: count failed:", (error as Error).message);
    return reply(500, false);
  }
  return reply(200, true);
}
