/**
 * Obvious bots are not counted as visits. The user agent is checked in memory here and
 * never stored. Crawlers that pretend to be browsers are still counted: the per-palette
 * comparison is affected equally, since palettes are assigned at random.
 */
const BOT =
  /bot|crawl|spider|slurp|preview|fetch|monitor|lighthouse|headless|curl|wget|python|go-http|axios|node-fetch|facebookexternalhit|embedly|whatsapp|telegram|discord|slack/i;

export function isBot(userAgent: string | null): boolean {
  return !userAgent || BOT.test(userAgent);
}
