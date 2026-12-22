/**
 * The site's base URL, so link previews get absolute image URLs. Vercel sets these
 * variables itself: the production domain (the custom domain once one is added), or the
 * preview's branch URL. Anywhere else it is the local server.
 */
export function siteUrl(env: Record<string, string | undefined> = process.env): URL {
  const host =
    env.VERCEL_ENV === "production"
      ? env.VERCEL_PROJECT_PRODUCTION_URL
      : (env.VERCEL_BRANCH_URL ?? env.VERCEL_URL);
  return new URL(host ? `https://${host}` : "http://localhost:3000");
}
