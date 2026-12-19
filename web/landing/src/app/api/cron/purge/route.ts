import { safeEqual } from "@/lib/admin-auth";
import { getStore } from "@/lib/store";

/**
 * Daily retention job (vercel.json): deletes "Talk to us" messages and early-access emails
 * 12 months after they arrived. Vercel Cron sends "Authorization: Bearer <CRON_SECRET>".
 */
export async function GET(request: Request): Promise<Response> {
  const secret = process.env.CRON_SECRET;
  const given = request.headers.get("authorization") ?? "";
  if (!secret || !(await safeEqual(given, `Bearer ${secret}`))) {
    return Response.json({ ok: false }, { status: 401 });
  }
  const store = await getStore();
  if (!store) return Response.json({ ok: false, message: "no database" }, { status: 503 });
  const deleted = await store.purgeExpired();
  return Response.json({ ok: true, deleted });
}
