import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { ADMIN_SECRET } from "../../playwright.config";
import { PALETTES } from "../../src/theme/palettes";

const BROWSER_UA =
  "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15";

async function axe(page: Page) {
  // Measure the settled page, not a note halfway through fading in. A transition cut short
  // (a hover left mid-way) rejects its promise, and has stopped too.
  await page.evaluate(() =>
    Promise.all(document.getAnimations().map((a) => a.finished.catch(() => undefined))),
  );
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  return result.violations.map(
    (v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`,
  );
}

test.describe.configure({ mode: "serial" });

for (const palette of PALETTES) {
  test(`${palette}: no accessibility violations, X-ray off and on`, async ({ page }) => {
    await page.goto(`/?theme=${palette}`);
    await expect(page.locator(`[data-palette="${palette}"]`)).toBeVisible();
    expect(await axe(page)).toEqual([]);
    await page.getByRole("button", { name: "Show what matters" }).click();
    await page.getByRole("button", { name: /within 30 days/ }).click();
    // The reminder and the planned price open their early-access boxes.
    await page.getByRole("button", { name: "Remind me 5 days before April 2" }).click();
    await page
      .locator("#pricing")
      .getByRole("button", { name: /^Choose / })
      .click();
    await page.locator("#offer-box").getByRole("button", { name: "Join early access" }).click();
    await expect(page.locator("#offer-box").getByText("Please give your email.")).toBeVisible();
    await page.locator("details#talk-to-us summary").click();
    await page.getByRole("button", { name: "Send my answers" }).click(); // error states too
    await expect(
      page.locator("#survey").getByText("Please choose yes, maybe or no."),
    ).toBeVisible();
    expect(await axe(page)).toEqual([]);
    // The hero card on a later step, with its own error showing.
    const card = page.locator("#hero-survey");
    for (let i = 0; i < 3; i++) await card.getByRole("button", { name: "Next" }).click();
    await expect(card.getByText("Please choose yes, maybe or no.")).toBeVisible();
    expect(await axe(page)).toEqual([]);
  });
}

test("a new visitor gets a palette and a planned price that stick; reviews change neither", async ({
  browser,
}) => {
  const context = await browser.newContext({ userAgent: BROWSER_UA });
  const page = await context.newPage();
  await page.goto("/");
  const jar = async () => Object.fromEntries((await context.cookies()).map((c) => [c.name, c]));
  const { nw_palette: cookie, nw_offer: offer } = await jar();
  expect(PALETTES).toContain(cookie?.value);
  expect(cookie).toMatchObject({ httpOnly: true, sameSite: "Lax" });
  expect(["case_pass", "pack_3"]).toContain(offer?.value);
  expect(offer).toMatchObject({ httpOnly: true, sameSite: "Lax" });
  expect(Object.keys(await jar()).sort()).toEqual(["nw_offer", "nw_palette"]); // the only two
  await page.reload();
  await expect(page.locator(`div[data-palette="${cookie?.value}"]`)).toBeVisible();
  await expect(page.locator(`div[data-offer="${offer?.value}"]`)).toBeVisible();
  // Only the assigned price is on the page.
  const name = offer?.value === "case_pass" ? "Case pass" : "3-letter pack";
  const otherName = offer?.value === "case_pass" ? "3-letter pack" : "Case pass";
  await expect(page.locator("#pricing")).toContainText(name);
  await expect(page.locator("body")).not.toContainText(otherName);

  const other = PALETTES.find((p) => p !== cookie?.value) ?? PALETTES[0];
  const otherOffer = offer?.value === "case_pass" ? "pack_3" : "case_pass";
  await page.goto(`/?theme=${other}&offer=${otherOffer}`);
  await expect(page.locator(`div[data-palette="${other}"]`)).toBeVisible();
  await expect(page.locator(`div[data-offer="${otherOffer}"]`)).toBeVisible();
  const after = await jar();
  expect([after.nw_palette?.value, after.nw_offer?.value]).toEqual([cookie?.value, offer?.value]);
  await context.close();
});

test("Remind me and a planned price: counted, honest, and on the results page", async ({
  browser,
}) => {
  const context = await browser.newContext({ userAgent: BROWSER_UA });
  const page = await context.newPage();
  await page.goto("/?utm_source=e2e_price");
  const offer = await page.locator("div[data-offer]").getAttribute("data-offer");
  const label = offer === "case_pass" ? "Case pass, about $5" : "3-letter pack, about $9";

  // The deadline, step by step, then the reminder.
  await page.getByRole("button", { name: "Show what matters" }).click();
  const note = page.locator("#note-deadline");
  await expect(note.getByRole("list", { name: "The deadline, step by step" })).toHaveText(
    /Notice dated March 3\s*\+ 30 days = April 2\s*If it reached you March 9, you have 24 days\./,
  );
  const clicked = page.waitForResponse("**/api/click");
  await note.getByRole("button", { name: "Remind me 5 days before April 2" }).click();
  expect((await clicked).status()).toBe(200);
  await expect(page.locator(":focus")).toHaveText("Reminders come with early access");
  await page.waitForTimeout(3100);
  await note.getByLabel("Email for early access").fill("e2e-reminder@example.org");
  await note.getByRole("button", { name: "Join early access" }).click();
  await expect(note.getByRole("status")).toContainText("You're on the list.");

  // The price: the truth, and the box knows the email is in.
  const priceClick = page.waitForResponse("**/api/click");
  await page
    .locator("#pricing")
    .getByRole("button", { name: /^Choose / })
    .click();
  expect((await priceClick).status()).toBe(200);
  await expect(page.locator("#offer-box")).toContainText("Payment isn't live yet");
  await expect(page.locator("#offer-box").getByRole("status")).toHaveText(
    "You're on the list already.",
  );
  await context.close();

  const admin = await browser.newContext({
    httpCredentials: { username: "owner", password: ADMIN_SECRET },
  });
  const results = await admin.newPage();
  await results.goto("/admin/results");
  const table = results.getByRole("table", { name: "Planned price and Remind me" });
  const cells = async (name: string | RegExp) =>
    (await table.getByRole("row", { name }).locator("td").allTextContents()).map(Number);
  const [shown, clicks] = await cells(label);
  expect(shown).toBeGreaterThanOrEqual(1);
  expect(clicks).toBe(1);
  expect((await cells(/Remind me/))[1]).toBe(1);
  expect(await axe(results)).toEqual([]);
  await admin.close();
});

test("loads nothing from other sites and sends a strict content security policy", async ({
  page,
}) => {
  const origins = new Set<string>();
  page.on("request", (r) => origins.add(new URL(r.url()).origin));
  const res = await page.goto("/");
  expect(res?.headers()["content-security-policy"]).toContain("script-src 'self'");
  await page.getByRole("button", { name: "Show what matters" }).click();
  expect([...origins]).toEqual([new URL(page.url()).origin]);
});

test("Letter X-ray by keyboard, and without motion when asked", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/?theme=harbor_sage");
  const toggle = page.getByRole("button", { name: "Show what matters" });
  await toggle.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Hide the notes" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await page.keyboard.press("Tab");
  await expect(page.locator(":focus")).toHaveText(/^we need a few more items/);
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(page.locator(":focus")).toHaveAttribute("id", "note-missing");
  await page.keyboard.press("Escape");
  await expect(page.locator(":focus")).toHaveText(/^the enclosed Form HC-210/);
  const duration = await page
    .locator("mark")
    .first()
    .evaluate((el) => getComputedStyle(el).transitionDuration);
  expect(parseFloat(duration)).toBeLessThan(0.01);
});

test("the survey from the hero card: one step at a time, stored with its placement", async ({
  browser,
}) => {
  const context = await browser.newContext({ userAgent: BROWSER_UA, reducedMotion: "reduce" });
  const page = await context.newPage();
  await page.goto("/?utm_source=e2e_flyer&utm_medium=print");
  const palette = await page.locator("div[data-palette]").getAttribute("data-palette");
  const card = page.locator("#hero-survey");
  const chip = (text: string) => card.locator("label").filter({ hasText: text });
  const heights: number[] = [];
  const measure = async () => heights.push((await card.boundingBox())?.height ?? 0);
  const focused = () => page.evaluate(() => document.activeElement?.id);

  // Step 1: a tap ticks the chip where it is; nothing scrolls.
  const before = await page.evaluate(() => window.scrollY);
  await measure();
  await chip("Tax forms").click();
  await expect(card.getByRole("checkbox", { name: /Tax forms/ })).toBeChecked();
  expect(await page.evaluate(() => window.scrollY)).toBe(before);
  await expect(card.getByText("1 of 6", { exact: true })).toBeVisible();
  await card.getByRole("button", { name: "Next" }).click();

  // Step 2, then two one-tap questions that move on by themselves.
  await expect.poll(focused).toBe("hero-happened-question");
  await expect(card.getByText("2 of 6", { exact: true })).toBeVisible();
  await measure();
  await chip("Spent hours on it").click();
  await card.getByRole("button", { name: "Next" }).click();
  await expect.poll(focused).toBe("hero-use-question");
  await measure();
  await chip("Yes").click();
  await expect.poll(focused).toBe("hero-pay-question");
  await measure();
  await chip("About $3 a month").click();

  // The optional steps, with Back to check an answer on the way.
  await expect.poll(focused).toBe("hero-worst-question");
  await measure();
  await card.getByRole("button", { name: "Back" }).click();
  await expect(card.getByRole("radio", { name: "About $3 a month" })).toBeChecked();
  await card.getByRole("button", { name: "Next" }).click();
  await card.getByLabel(/The worst one/).fill("Notice for case 123456789 arrived late");
  await card.getByRole("button", { name: "Next" }).click();
  await expect.poll(focused).toBe("hero-email-question");
  await expect(card.getByText("6 of 6", { exact: true })).toBeVisible();
  await measure();
  // The card keeps its height from step to step, so the page never jumps.
  expect(Math.max(...heights) - Math.min(...heights)).toBeLessThanOrEqual(1);

  // The progress bar does not animate when the visitor asks for less motion.
  const bar = card.locator('[aria-hidden="true"] > div').first();
  expect(
    parseFloat(await bar.evaluate((el) => getComputedStyle(el).transitionDuration)),
  ).toBeLessThan(0.01);

  await page.waitForTimeout(3100); // the minimum fill time
  await card.getByRole("button", { name: "Send my answers" }).click();
  const thanks = card.getByRole("status");
  await expect(thanks).toContainText("Thank you!");
  await expect(thanks).toBeFocused();
  await expect(card.getByRole("link", { name: "See it read a letter" })).toHaveAttribute(
    "href",
    "#xray",
  );
  expect((await card.boundingBox())?.height).toBeCloseTo(heights[0] ?? 0, 0);
  // The bottom section knows: it thanks instead of asking again.
  await expect(page.locator("#survey")).toContainText("Thanks, you've already answered.");
  await expect(page.locator("#survey-form")).toHaveCount(0);
  await context.close();

  const admin = await browser.newContext({
    httpCredentials: { username: "owner", password: ADMIN_SECRET },
  });
  const results = await admin.newPage();
  await results.goto("/admin/results");
  const summary = results.locator("#summary");
  await expect(summary.getByRole("table", { name: /Per channel/ })).toContainText("e2e_flyer");
  await expect(summary.getByRole("table", { name: "Per palette" })).toContainText(String(palette));
  await expect(
    summary.getByRole("table", { name: "Where people answered" }).getByRole("row", {
      name: /Hero card/,
    }),
  ).toContainText("1");
  await expect(results.locator("#free-text")).toContainText(
    "Notice for case [removed] arrived late",
  );
  await admin.close();
});

test("the bottom survey still works, and the hero card then says it's done", async ({
  browser,
}) => {
  const context = await browser.newContext({ userAgent: BROWSER_UA });
  const page = await context.newPage();
  await page.goto("/?theme=harbor_sage");
  const form = page.locator("#survey-form");
  const chip = (text: string) => form.locator("label").filter({ hasText: text });
  await chip("Maybe").click();
  await chip("Pay per use").click();
  await page.waitForTimeout(3100);
  await form.getByRole("button", { name: "Send my answers" }).click();
  await expect(page.locator("#survey").getByRole("status")).toContainText("Thank you!");
  await expect(page.locator("#hero-survey")).toContainText("Thanks, you've already answered.");
  await expect(page.locator("#hero-survey").getByRole("button", { name: "Next" })).toHaveCount(0);
  await context.close();

  const admin = await browser.newContext({
    httpCredentials: { username: "owner", password: ADMIN_SECRET },
  });
  const results = await admin.newPage();
  await results.goto("/admin/results?overrides=1");
  await expect(
    results.getByRole("table", { name: "Where people answered" }).getByRole("row", {
      name: /Bottom section/,
    }),
  ).toContainText("1");
  await admin.close();
});

test("Join early access and the pricing link go to the hero survey card", async ({ page }) => {
  await page.goto("/?theme=periwinkle_sand");
  const card = page.locator("#hero-survey");
  await page.locator("#pricing").scrollIntoViewIfNeeded();
  await page.getByRole("link", { name: "Tell us what feels fair in the survey" }).click();
  await expect(page).toHaveURL(/#hero-survey$/);
  await expect(card).toBeInViewport();
  await page.locator("#faq").scrollIntoViewIfNeeded();
  await expect(card).not.toBeInViewport();
  await page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: "Join early access" })
    .click();
  await expect(card).toBeInViewport();
  for (const link of await page.getByRole("link", { name: "Join early access" }).all()) {
    expect(await link.getAttribute("href")).toBe("#hero-survey");
  }
});

test("Talk to us from the navigation, then listed for the owner", async ({ page, browser }) => {
  await page.goto("/?theme=slate_teal");
  await page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: "Talk to us" })
    .click();
  await expect(page.locator("details#talk-to-us")).toHaveAttribute("open", "");
  await page.getByLabel("Who are you?").selectOption("navigator");
  await page
    .getByLabel("Your first question or message")
    .fill("Could our clinic try it with clients?");
  await page.getByLabel("Name", { exact: true }).fill("Riley Navigator");
  await page.getByLabel("Email", { exact: true }).fill("riley@clinic.example");
  await page.waitForTimeout(3100);
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByRole("status")).toContainText("We'll reply");

  const admin = await browser.newContext({
    httpCredentials: { username: "owner", password: ADMIN_SECRET },
  });
  const results = await admin.newPage();
  await results.goto("/admin/results");
  const first = results.locator("#messages li").first();
  await expect(first).toContainText("Benefits navigator or legal aid");
  await expect(first).toContainText("riley@clinic.example");
  await expect(results.locator("#summary")).not.toContainText("@");
  expect(await axe(results)).toEqual([]);

  // A deletion request is handled from the same page.
  await results.locator("#erase").getByLabel("Email").fill("riley@clinic.example");
  await results.getByRole("button", { name: "Delete", exact: true }).click();
  await expect(results.getByRole("status")).toContainText("Deleted 1 message(s)");
  await expect(results.locator("#messages")).not.toContainText("riley@clinic.example");
  await admin.close();
});

test("the results page needs the secret", async ({ request }) => {
  const res = await request.get("/admin/results");
  expect(res.status()).toBe(401);
  expect(res.headers()["www-authenticate"]).toMatch(/^Basic/);
  const wrong = await request.get("/admin/results", {
    headers: { authorization: `Basic ${Buffer.from("owner:wrong").toString("base64")}` },
  });
  expect(wrong.status()).toBe(401);
});

test("link previews: a large-image card and a 1200 x 630 PNG for Open Graph and X", async ({
  page,
  request,
}) => {
  await page.goto("/?theme=periwinkle_sand");
  const meta = (attr: string, key: string) =>
    page.locator(`head meta[${attr}="${key}"]`).getAttribute("content");
  expect(await meta("name", "twitter:card")).toBe("summary_large_image");
  for (const [attr, key] of [
    ["property", "og:image"],
    ["name", "twitter:image"],
  ] as const) {
    const url = new URL((await meta(attr, key))!);
    const res = await request.get(url.pathname + url.search);
    expect(res.status()).toBe(200);
    expect(res.headers()["content-type"]).toBe("image/png");
    const png = await res.body();
    expect([png.readUInt32BE(16), png.readUInt32BE(20)]).toEqual([1200, 630]);
  }
  expect(await meta("property", "og:image:alt")).toContain(
    "Catch mistakes before you send a form.",
  );
});
