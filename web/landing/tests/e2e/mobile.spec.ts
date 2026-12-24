import { expect, test } from "@playwright/test";

import { PALETTES } from "../../src/theme/palettes";

for (const palette of PALETTES) {
  test(`${palette}: fits a phone screen with no sideways scrolling`, async ({ page }) => {
    await page.goto(`/?theme=${palette}`);
    await page.getByRole("button", { name: "Show what matters" }).click();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    await expect(page.getByRole("link", { name: "Talk to us" }).first()).toBeVisible();
    // The hero card's chips are at least 48 px high.
    const box = await page
      .locator("#hero-survey label")
      .filter({ hasText: "Tax forms" })
      .boundingBox();
    expect(box?.height).toBeGreaterThanOrEqual(48);
  });
}

test("the survey from the hero card on a phone, by thumb", async ({ page }) => {
  await page.goto("/?theme=slate_teal");
  const card = page.locator("#hero-survey");
  const box = async (selector: string) => (await page.locator(selector).boundingBox())!;

  // The card comes right after the headline and subtext, before the buttons.
  const subhead = await page.locator("#top p.text-muted").first().boundingBox();
  const cardBox = await card.boundingBox();
  const cta = await page
    .locator("#top")
    .getByRole("link", { name: "Join early access" })
    .boundingBox();
  expect(cardBox!.y).toBeGreaterThan(subhead!.y + subhead!.height);
  expect(cardBox!.y).toBeLessThan(cta!.y);

  const next = card.getByRole("button", { name: "Next" });
  const chip = (text: string) => card.locator("label").filter({ hasText: text });
  const thumbSized = async (text: string) => {
    const b = await chip(text).boundingBox();
    expect(b!.height, text).toBeGreaterThanOrEqual(48);
    return b!;
  };
  const primary = async () => {
    // The main button is wide and sits at the bottom of the card, where a thumb rests.
    const b = (await card.getByRole("button", { name: /^(Next|Send my answers)$/ }).boundingBox())!;
    const c = (await card.boundingBox())!;
    expect(b.height).toBeGreaterThanOrEqual(48);
    expect(b.width).toBeGreaterThan(c.width * 0.5);
    expect(c.y + c.height - (b.y + b.height)).toBeLessThan(100);
  };

  await thumbSized("Rental or lease forms");
  await chip("Rental or lease forms").tap();
  await expect(card.getByRole("checkbox", { name: /Rental/ })).toBeChecked();
  await primary();
  await next.tap();
  await thumbSized("Ignored it");
  await chip("Ignored it").tap();
  await next.tap();
  const yes = await thumbSized("Yes");
  expect(yes.width).toBeGreaterThan((await box("#hero-survey")).width * 0.6); // one per row
  await chip("Yes").tap();
  await expect(card.getByText("4 of 6", { exact: true })).toBeVisible();
  await thumbSized("Only if it's free");
  await chip("Only if it's free").tap();
  await expect(card.getByText("5 of 6", { exact: true })).toBeVisible();
  await card.getByRole("button", { name: "Skip" }).tap();
  await expect(card.getByText("6 of 6", { exact: true })).toBeVisible();
  await primary();
  await page.waitForTimeout(3100);
  await card.getByRole("button", { name: "Send my answers" }).tap();
  await expect(card.getByRole("status")).toContainText("Thank you!");
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});
