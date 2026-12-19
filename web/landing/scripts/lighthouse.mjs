/**
 * Lighthouse (mobile and desktop presets) for each palette, against a running production
 * build (default http://localhost:3000; set BASE_URL). Reports are saved to lighthouse/.
 * Plain JavaScript on purpose: Lighthouse runs some of its functions inside the page, and a
 * TypeScript loader's helpers would not exist there.
 *
 *   npm run build && LANDING_LOCAL_DB=1 npm start   # in one terminal
 *   npm run lighthouse                              # in another
 */
import { mkdir, readFile, writeFile } from "node:fs/promises";

import { launch } from "chrome-launcher";
import lighthouse from "lighthouse";
import desktopConfig from "lighthouse/core/config/desktop-config.js";

const BASE = process.env.BASE_URL ?? "http://localhost:3000";
const CATEGORIES = ["performance", "accessibility", "best-practices", "seo"];

// The palette names, read from the one place they are defined.
const source = await readFile("src/theme/palettes.ts", "utf8");
const PALETTES = [
  ...(source.match(/PALETTES = \[([^\]]+)\]/)?.[1] ?? "").matchAll(/"([a-z_]+)"/g),
].map((m) => m[1]);

await mkdir("lighthouse", { recursive: true });
const chrome = await launch({ chromeFlags: ["--headless=new"] });
const rows = [];
try {
  for (const palette of PALETTES) {
    for (const preset of ["mobile", "desktop"]) {
      const result = await lighthouse(
        `${BASE}/?theme=${palette}`,
        { port: chrome.port, output: "html", onlyCategories: CATEGORIES, logLevel: "error" },
        preset === "desktop" ? desktopConfig : undefined,
      );
      if (!result) throw new Error("no Lighthouse result");
      const scores = CATEGORIES.map((c) =>
        Math.round((result.lhr.categories[c]?.score ?? 0) * 100),
      );
      const audit = (id) => result.lhr.audits[id]?.displayValue ?? "";
      await writeFile(`lighthouse/${palette}-${preset}.html`, String(result.report));
      rows.push(
        `| ${palette} | ${preset} | ${scores.join(" | ")} | ${audit("largest-contentful-paint")} | ${audit("total-blocking-time")} | ${audit("cumulative-layout-shift")} |`,
      );
      console.log(rows.at(-1));
    }
  }
} finally {
  chrome.kill();
}
console.log(
  [
    "",
    "| Palette | Preset | Performance | Accessibility | Best practices | SEO | LCP | TBT | CLS |",
    "|---|---|---|---|---|---|---|---|---|",
    ...rows,
  ].join("\n"),
);
