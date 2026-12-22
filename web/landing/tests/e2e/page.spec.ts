import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { ADMIN_SECRET } from "../../playwright.config";
import { PALETTES } from "../../src/theme/palettes";

const BROWSER_UA =
  "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15";

async function axe(page: Page) {
  // Measure the settled page, not a note halfway through fading in.
  await page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished)));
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
    await page.locator("details#talk-to-us summary").click();
    await page.getByRole("button", { name: "Send my answers" }).click(); // error states too
    await expect(page.getByText("Please choose yes, maybe or no.")).toBeVisible();
    expect(await axe(page)).toEqual([]);
  });
}

test("a new visitor is assigned a palette that sticks; ?theme= does not change it", async ({
  browser,
}) => {
  const context = await browser.newContext({ userAgent: BROWSER_UA });
  const page = await context.newPage();
  await page.goto("/");
  const cookie = (await context.cookies()).find((c) => c.name === "nw_palette");
  expect(PALETTES).toContain(cookie?.value);
  expect(cookie).toMatchObject({ httpOnly: true, sameSite: "Lax" });
  expect((await context.cookies()).map((c) => c.name)).toEqual(["nw_palette"]); // the only cookie
  await page.reload();
  await expect(page.locator(`div[data-palette="${cookie?.value}"]`)).toBeVisible();

  const other = PALETTES.find((p) => p !== cookie?.value) ?? PALETTES[0];
  await page.goto(`/?theme=${other}`);
  await expect(page.locator(`div[data-palette="${other}"]`)).toBeVisible();
  expect((await context.cookies()).find((c) => c.name === "nw_palette")?.value).toBe(cookie?.value);
  await context.close();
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

test("hero poll → survey → stored, and the results page counts it", async ({ browser }) => {
  const context = await browser.newContext({ userAgent: BROWSER_UA });
  const page = await context.newPage();
  await page.goto("/?utm_source=e2e_flyer&utm_medium=print");
  const palette = await page.locator("div[data-palette]").getAttribute("data-palette");

  await page
    .getByRole("list", { name: /stressed you this year/ })
    .getByRole("button", { name: "Tax forms" })
    .click();
  const tax = page.getByRole("checkbox", { name: /Tax forms/ });
  await expect(tax).toBeChecked();
  await expect(tax).toBeFocused();
  await expect(page.getByLabel(/The worst one/)).toBeVisible();
  await page.getByLabel(/The worst one/).fill("Notice for case 123456789 arrived late");
  // Chips are tapped on their visible label; the native input is visually hidden.
  const chip = (text: string) => page.locator("label").filter({ hasText: text });
  await chip("Spent hours on it").click();
  await chip("Yes").click();
  await chip("About $3 a month").click();
  await expect(page.getByRole("checkbox", { name: /Spent hours/ })).toBeChecked();
  await expect(page.getByRole("radio", { name: "Yes" })).toBeChecked();
  await page.waitForTimeout(3100); // the minimum fill time
  await page.getByRole("button", { name: "Send my answers" }).click();
  await expect(page.getByRole("status")).toContainText("Thank you!");
  await context.close();

  const admin = await browser.newContext({
    httpCredentials: { username: "owner", password: ADMIN_SECRET },
  });
  const results = await admin.newPage();
  await results.goto("/admin/results");
  const summary = results.locator("#summary");
  await expect(summary.getByRole("table", { name: /Per channel/ })).toContainText("e2e_flyer");
  await expect(summary.getByRole("table", { name: "Per palette" })).toContainText(String(palette));
  await expect(results.locator("#free-text")).toContainText(
    "Notice for case [removed] arrived late",
  );
  await admin.close();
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
