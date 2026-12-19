/**
 * /admin is protected by HTTP Basic auth: any user name, the password is ADMIN_SECRET. No
 * cookie is set; the browser resends the header itself. The check runs in the proxy and
 * again inside every admin server action.
 */

export const MIN_SECRET_LENGTH = 16;
export type AdminCheck = "ok" | "unauthorised" | "not_configured";

async function digest(text: string): Promise<Uint8Array> {
  return new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)));
}

/** Compares two strings in constant time (both are hashed to the same length first). */
export async function safeEqual(a: string, b: string): Promise<boolean> {
  const [x, y] = await Promise.all([digest(a), digest(b)]);
  let diff = 0;
  for (let i = 0; i < x.length; i++) diff |= (x[i] as number) ^ (y[i] as number);
  return diff === 0;
}

function password(header: string | null): string | null {
  if (!header?.startsWith("Basic ")) return null;
  try {
    const decoded = atob(header.slice(6).trim());
    const colon = decoded.indexOf(":");
    return colon < 0 ? null : decoded.slice(colon + 1);
  } catch {
    return null;
  }
}

export async function checkAdmin(
  authorization: string | null,
  secret: string | undefined = process.env.ADMIN_SECRET,
): Promise<AdminCheck> {
  if (!secret || secret.length < MIN_SECRET_LENGTH) return "not_configured";
  const given = password(authorization);
  if (given === null) return "unauthorised";
  return (await safeEqual(given, secret)) ? "ok" : "unauthorised";
}
