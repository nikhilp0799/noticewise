import { readFile } from "node:fs/promises";
import path from "node:path";

import { ImageResponse } from "next/og";

import { OG_ALT, OG_FONT, OG_SIZE, OgCard } from "@/components/OgCard";

// Rendered once at build time into a static PNG; Next adds the og:image tags for every page.
export const alt = OG_ALT;
export const size = OG_SIZE;
export const contentType = "image/png";

// Satori reads WOFF but not WOFF2, so the preview uses the static Atkinson package (same
// release and licence as the page font). Paths are spelled out so the bundler traces them.
async function font(weight: 400 | 700 | 800) {
  const data = await readFile(
    path.join(
      process.cwd(),
      "node_modules",
      "@fontsource",
      "atkinson-hyperlegible-next",
      "files",
      `atkinson-hyperlegible-next-latin-${weight}-normal.woff`,
    ),
  );
  return { name: OG_FONT, data, weight, style: "normal" as const };
}

export default async function Image() {
  return new ImageResponse(<OgCard />, {
    ...OG_SIZE,
    fonts: await Promise.all([font(400), font(700), font(800)]),
  });
}
