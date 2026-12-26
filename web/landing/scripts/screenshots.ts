/**
 * Full-page screenshots of every palette at desktop and phone size, from a running server
 * (default http://localhost:3000; set BASE_URL). Saved to screenshots/ (gitignored).
 * Then each step of the hero survey card, at both sizes, in screenshots/hero-survey/; that
 * run sends one survey, so point it at a local server with the in-memory database. Then
 * the 2026-12-25 additions (trust lines, the deadline note and its reminder, each planned
 * price), in screenshots/additions/. Those clicks are made under ?theme=, so they are
 * counted as reviews.
 *
 *   npm run build && npm start   # in one terminal
 *   npm run screenshots          # in another
 */
import { mkdir } from "node:fs/promises";

import { chromium, type Browser } from "@playwright/test";

import { OFFERS } from "../src/content/questions";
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
  await heroSteps(browser);
  await additions(browser);
  await browser.close();
}

/** The trust lines, the "By when" note with its reminder open, and each planned price. */
async function additions(browser: Browser) {
  await mkdir("screenshots/additions", { recursive: true });
  for (const size of SIZES) {
    const mobile = size.name === "mobile";
    for (const offer of OFFERS.values) {
      const page = await browser.newPage({
        viewport: { width: size.width, height: size.height },
        deviceScaleFactor: mobile ? 2 : 1,
        reducedMotion: "reduce",
      });
      await page.goto(`${BASE}/?theme=harbor_sage&offer=${offer}`, { waitUntil: "networkidle" });
      await page.evaluate(() => document.fonts.ready);
      await page.addStyleTag({ content: "header.sticky { position: relative !important; }" });
      const shot = async (name: string, selector: string) => {
        await page.mouse.move(0, 0);
        await page.waitForTimeout(300);
        const file = `screenshots/additions/${size.name}-${name}.png`;
        await page.locator(selector).screenshot({ path: file });
        console.log(file);
      };
      if (offer === OFFERS.values[0]) {
        await shot("hero-trust-lines", "#top");
        await page.getByRole("button", { name: "Show what matters" }).click();
        await page.getByRole("button", { name: /^within 30 days/ }).click();
        await shot("deadline-note", "#note-deadline");
        await page.getByRole("button", { name: /^Remind me/ }).click();
        await shot("reminder-open", "#note-deadline");
      }
      await shot(`pricing-${offer}`, "#pricing");
      await page
        .locator("#pricing")
        .getByRole("button", { name: /^Choose / })
        .click();
      await shot(`pricing-${offer}-open`, "#pricing");
      await page.close();
    }
  }
}

/** The hero card at every step, as a visitor goes through it, then its thank-you. */
async function heroSteps(browser: Browser) {
  await mkdir("screenshots/hero-survey", { recursive: true });
  for (const size of SIZES) {
    const mobile = size.name === "mobile";
    const page = await browser.newPage({
      viewport: { width: size.width, height: size.height },
      deviceScaleFactor: mobile ? 2 : 1,
      hasTouch: mobile,
      isMobile: mobile,
      reducedMotion: "reduce",
    });
    await page.goto(`${BASE}/?theme=periwinkle_sand`, { waitUntil: "networkidle" });
    await page.evaluate(() => document.fonts.ready);
    const card = page.locator("#hero-survey");
    const chip = (text: string) => card.locator("label").filter({ hasText: text });
    let n = 0;
    const shot = async (name: string) => {
      // On a phone, centre the card as a visitor would while answering it.
      if (mobile && n > 0) {
        await card.evaluate((el) => el.scrollIntoView({ block: "center" }));
      }
      await page.mouse.move(0, 0); // no hover outline on the last chip tapped
      await page.waitForTimeout(300); // let the last tap paint
      const file = `screenshots/hero-survey/${size.name}-${++n}-${name}.png`;
      await page.screenshot({ path: file });
      console.log(file);
    };
    if (mobile) await shot("first-view"); // what a phone shows before any scrolling
    await chip("Insurance letters").click();
    await chip("Medical bills").click();
    await shot("documents");
    await card.getByRole("button", { name: "Next" }).click();
    await chip("Spent hours on it").click();
    await shot("what-happened");
    await card.getByRole("button", { name: "Next" }).click();
    await shot("would-you-use-it");
    await chip("Maybe").click();
    await card.getByText("4 of 6", { exact: true }).waitFor();
    await shot("fair-price");
    await chip("About $3 a month").click();
    await card.getByText("5 of 6", { exact: true }).waitFor();
    await card
      .getByLabel(/The worst one/)
      .fill("The insurer's letter gave two different deadlines.");
    await shot("worst-one");
    await card.getByRole("button", { name: "Next" }).click();
    await shot("email");
    await page.waitForTimeout(3100); // the minimum fill time
    await card.getByRole("button", { name: "Send my answers" }).click();
    await card.getByRole("status").waitFor();
    await shot("thanks");
    await page.close();
  }
}

void main();
