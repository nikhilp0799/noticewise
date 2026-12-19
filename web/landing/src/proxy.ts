/** Palette assignment, the `?theme=` override, visit counts and /admin auth: see
 * lib/proxy-handler.ts. */
import type { NextFetchEvent, NextRequest, NextResponse } from "next/server";

import { handle } from "@/lib/proxy-handler";

export function proxy(request: NextRequest, event: NextFetchEvent): Promise<NextResponse> {
  return handle(request, event);
}

export const config = {
  matcher: ["/", "/p/:path*", "/admin/:path*"],
};
