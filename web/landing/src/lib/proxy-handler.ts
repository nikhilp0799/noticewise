/**
 * Runs before the page and /admin:
 * - `/`: picks the palette and the planned price (cookie, `?theme=` or `?offer=` review, or
 *   a new random assignment, each on its own) and rewrites to that pair's statically
 *   prerendered page. A new assignment sets its cookie and is counted after the response
 *   is sent (bots are not counted). A review assigns and counts nothing.
 * - `/p/...`: the prerendered variants are reached only through `/`, so that every visit
 *   is assigned and counted the same way.
 * - `/admin/...`: HTTP Basic auth (the actions check again themselves).
 */
import { NextResponse, type NextFetchEvent, type NextRequest } from "next/server";

import { checkAdmin } from "./admin-auth";
import {
  OFFER_COOKIE,
  OFFER_PARAM,
  PALETTE_COOKIE,
  PALETTE_COOKIE_MAX_AGE,
  THEME_PARAM,
  isReviewUrl,
  resolveOffer,
  resolvePalette,
} from "./assign";
import { isBot } from "./bots";
import { getStore } from "./store";
import { readUtm } from "./utm";
import type { Offer } from "@/content/questions";
import type { Palette } from "@/theme/palettes";

export type CountVisit = (palette: Palette, source: string | null) => Promise<void>;
export type CountOffer = (offer: Offer) => Promise<void>;

const countVisit: CountVisit = async (palette, source) => {
  const store = await getStore();
  await store?.countVisit(palette, source);
};

const countOffer: CountOffer = async (offer) => {
  const store = await getStore();
  await store?.countOfferVisit(offer);
};

export async function handle(
  request: NextRequest,
  event: Pick<NextFetchEvent, "waitUntil">,
  count: CountVisit = countVisit,
  countOfferVisit: CountOffer = countOffer,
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

  const review = isReviewUrl(searchParams);
  const { palette, assigned } = resolvePalette(
    request.cookies.get(PALETTE_COOKIE)?.value,
    searchParams.get(THEME_PARAM),
    undefined,
    review,
  );
  const shown = resolveOffer(
    request.cookies.get(OFFER_COOKIE)?.value,
    searchParams.get(OFFER_PARAM),
    undefined,
    review,
  );
  const target = request.nextUrl.clone();
  target.pathname = `/p/${palette}/${shown.offer}`;
  const response = NextResponse.rewrite(target);

  const cookie = {
    maxAge: PALETTE_COOKIE_MAX_AGE,
    sameSite: "lax",
    secure: request.nextUrl.protocol === "https:",
    httpOnly: true,
    path: "/",
  } as const;
  const human = !isBot(request.headers.get("user-agent"));
  const later = (what: string, work: Promise<void>) =>
    event.waitUntil(
      work.catch((error: unknown) => {
        console.error(`noticewise ${what} count failed:`, (error as Error).message);
      }),
    );
  if (assigned) {
    response.cookies.set(PALETTE_COOKIE, palette, cookie);
    if (human) later("visit", count(palette, readUtm(searchParams).source));
  }
  if (shown.assigned) {
    response.cookies.set(OFFER_COOKIE, shown.offer, cookie);
    if (human) later("offer", countOfferVisit(shown.offer));
  }
  return response;
}
