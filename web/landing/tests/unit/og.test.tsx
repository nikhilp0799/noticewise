import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { OG_MARKS, OG_NOTES, OG_SAMPLE, OG_SIZE, OgCard, ogMark } from "@/components/OgCard";
import { HERO } from "@/content/copy";
import { CARDS, letterText, marksInOrder } from "@/content/sample-letter";
import { siteUrl } from "@/lib/site";
import { DEFAULT_PALETTE, PALETTE_TOKENS } from "@/theme/palettes";

describe("link preview card", () => {
  const html = renderToStaticMarkup(<OgCard />);

  it("shows the headline, the status and that the letter is a sample", () => {
    for (const line of HERO.headline) expect(html).toContain(line);
    expect(html).toContain(HERO.badge);
    expect(html).toContain(OG_SAMPLE);
  });

  it("quotes highlights word for word, numbered as on the page", () => {
    for (const id of OG_MARKS) {
      const mark = ogMark(id);
      expect(letterText()).toContain(mark.text);
      expect(html).toContain(mark.text);
      expect(marksInOrder()[mark.n - 1]?.card).toBe(id);
    }
  });

  it("shows notes only for highlights it shows, with their page wording", () => {
    for (const id of OG_NOTES) {
      expect(OG_MARKS).toContain(id);
      const card = CARDS.find((c) => c.id === id)!;
      expect(html).toContain(card.label);
      expect(html).toContain(card.title);
    }
  });

  it("uses the default palette's tokens", () => {
    const t = PALETTE_TOKENS[DEFAULT_PALETTE];
    expect(html).toContain(`background:${t.bg}`);
    expect(html).toContain(`background:${t.brandStrong}`);
  });

  it("refuses a highlight the letter does not have", () => {
    expect(() => ogMark("nope" as never)).toThrow("no highlight for nope");
  });
});

describe("preview image route", () => {
  it("renders a 1200 x 630 PNG in the page font", async () => {
    const route = await import("@/app/opengraph-image");
    expect(route.size).toEqual(OG_SIZE);
    expect(route.contentType).toBe("image/png");
    expect(route.alt).toContain(HERO.headline.join(" "));
    const res = await route.default();
    expect(res.headers.get("content-type")).toBe("image/png");
    const png = Buffer.from(await res.arrayBuffer());
    expect(png.subarray(1, 4).toString("ascii")).toBe("PNG");
    expect([png.readUInt32BE(16), png.readUInt32BE(20)]).toEqual([1200, 630]);
  });

  it("is the same picture for X (Twitter)", async () => {
    const og = await import("@/app/opengraph-image");
    const tw = await import("@/app/twitter-image");
    expect(tw.default).toBe(og.default);
    expect([tw.alt, tw.size, tw.contentType]).toEqual([og.alt, og.size, og.contentType]);
  });
});

describe("site URL for absolute preview links", () => {
  it("uses the production domain in production", () => {
    const env = {
      VERCEL_ENV: "production",
      VERCEL_PROJECT_PRODUCTION_URL: "noticewise.example",
      VERCEL_URL: "x-123.vercel.app",
    };
    expect(siteUrl(env).href).toBe("https://noticewise.example/");
  });

  it("uses the branch URL, then the deployment URL, on previews", () => {
    expect(
      siteUrl({ VERCEL_ENV: "preview", VERCEL_BRANCH_URL: "b.vercel.app", VERCEL_URL: "d.app" })
        .href,
    ).toBe("https://b.vercel.app/");
    expect(siteUrl({ VERCEL_ENV: "preview", VERCEL_URL: "d.vercel.app" }).href).toBe(
      "https://d.vercel.app/",
    );
  });

  it("falls back to the local server off Vercel", () => {
    expect(siteUrl({}).href).toBe("http://localhost:3000/");
    expect(siteUrl().protocol).toMatch(/^https?:$/);
  });
});

describe("root metadata", () => {
  it("asks for the large-image card on X and a base URL for the image", async () => {
    vi.doMock("next/font/local", () => ({ default: () => ({ variable: "v", className: "c" }) }));
    vi.doMock("@vercel/analytics/next", () => ({ Analytics: () => null }));
    const { metadata } = await import("@/app/layout");
    expect(metadata.twitter).toMatchObject({ card: "summary_large_image" });
    expect(metadata.metadataBase).toBeInstanceOf(URL);
  });
});
