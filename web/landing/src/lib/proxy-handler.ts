/**
 * Runs before the page and /admin:
 * - `/`: picks the palette (cookie, `?theme=` override or a new random assignment) and
 *   rewrites to that palette's statically prerendered page. A new assignment sets the one
 *   cookie and counts a visit after the response is sent (bots are not counted).
 * - `/p/...`: the prerendered variants are reached only through `/`, so that every visit
 *   is assigned and counted the same way.
 * - `/admin/...`: HTTP Basic auth (the actions check again themselves).
 */
import { NextResponse, type NextFetchEvent, type NextRequest } from "next/server";

import { checkAdmin } from "./admin-auth";
import { PALETTE_COOKIE, PALETTE_COOKIE_MAX_AGE, THEME_PARAM, resolvePalette } from "./assign";
import { isBot } from "./bots";
import { getStore } from "./store";
import { readUtm } from "./utm";
import type { Palette } from "@/theme/palettes";

export type CountVisit = (palette: Palette, source: string | null) => Promise<void>;

const countVisit: CountVisit = async (palette, source) => {
  const store = await getStore();
  await store?.countVisit(palette, source);
};

export async function handle(
  request: NextRequest,
  event: Pick<NextFetchEvent, "waitUntil">,
  count: CountVisit = countVisit,
): Promise<NextResponse> {
  const { pathname, searchParams } = request.nextUrl;

  if (pathname.startsWith("/admin")) {
    const check = await checkAdmin(request.headers.get("authorization"));
    if (check === "ok") return NextResponse.next();
    if (check === "not_configured") {
      return new NextResponse("Admin is not configured (set ADMIN_SECRET).", { status: 503 });
    }
    return new NextResponse("Authentication required.", {
      status: 401,
      headers: { "WWW-Authenticate": 'Basic realm="noticewise admin", charset="UTF-8"' },
    });
  }

  if (pathname.startsWith("/p/")) {
    const home = request.nextUrl.clone();
    home.pathname = "/";
    return NextResponse.redirect(home, 308);
  }

  const { palette, assigned } = resolvePalette(
    request.cookies.get(PALETTE_COOKIE)?.value,
    searchParams.get(THEME_PARAM),
  );
  const target = request.nextUrl.clone();
  target.pathname = `/p/${palette}`;
  const response = NextResponse.rewrite(target);

  if (assigned) {
    response.cookies.set(PALETTE_COOKIE, palette, {
      maxAge: PALETTE_COOKIE_MAX_AGE,
      sameSite: "lax",
      secure: request.nextUrl.protocol === "https:",
      httpOnly: true,
      path: "/",
    });
    if (!isBot(request.headers.get("user-agent"))) {
      const source = readUtm(searchParams).source;
      event.waitUntil(
        count(palette, source).catch((error: unknown) => {
          console.error("noticewise visit count failed:", (error as Error).message);
        }),
      );
    }
  }
  return response;
}
