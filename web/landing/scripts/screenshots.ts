/**
 * Full-page screenshots of every palette at desktop and phone size, from a running server
 * (default http://localhost:3000; set BASE_URL). Saved to screenshots/ (gitignored).
 *
 *   npm run build && npm start   # in one terminal
 *   npm run screenshots          # in another
 */
import { mkdir } from "node:fs/promises";

import { chromium } from "@playwright/test";

import { PALETTES } from "../src/theme/palettes";

const BASE = process.env.BASE_URL ?? "http://localhost:3000";
const SIZES = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "mobile", width: 390, height: 844 },
] as const;

async function main() {
  await mkdir("screenshots", { recursive: true });
  const browser = await chromium.launch({ channel: "chrome" });
  for (const palette of PALETTES) {
    for (const size of SIZES) {
      const page = await browser.newPage({
        viewport: { width: size.width, height: size.height },
        deviceScaleFactor: size.name === "mobile" ? 2 : 1,
        reducedMotion: "reduce",
      });
      await page.goto(`${BASE}/?theme=${palette}`, { waitUntil: "networkidle" });
      // Show the Letter X-ray with its notes, as a visitor would after one tap.
      await page.getByRole("button", { name: "Show what matters" }).click();
      await page.evaluate(() => document.fonts.ready);
      // A full-page capture would draw the sticky header partway down the page; at the
      // top, where a visitor first sees it, static and sticky look the same.
      await page.addStyleTag({ content: "header.sticky { position: relative !important; }" });
      const file = `screenshots/${palette}-${size.name}.png`;
      await page.screenshot({ path: file, fullPage: true });
      console.log(file);
      await page.close();
    }
  }
  await browser.close();
}

void main();
