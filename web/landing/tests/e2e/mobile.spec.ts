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
    // Tap targets for the poll are at least 44 px high.
    const box = await page.getByRole("button", { name: "Tax forms" }).boundingBox();
    expect(box?.height).toBeGreaterThanOrEqual(44);
  });
}
