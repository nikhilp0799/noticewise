import type { PairKind } from "./contrast";

/**
 * The three palettes of the A/B test, as design tokens. Each keeps its two given brand
 * colours for large areas (`brand`, `accent`) and adds darker shades wherever text sits
 * on a colour, because the given colours fail WCAG AA as text: white on Periwinkle
 * #6C7BD9 is 3.84:1, and Sand, Sage and Soft Teal are background colours only.
 *
 * Components use these tokens only (Tailwind's own colours are switched off), and every
 * pairing a component uses is listed in PAIRS, which the contrast test checks.
 */

export const PALETTES = ["periwinkle_sand", "harbor_sage", "slate_teal"] as const;
export type Palette = (typeof PALETTES)[number];
export const DEFAULT_PALETTE: Palette = "periwinkle_sand";

export function isPalette(value: unknown): value is Palette {
  return typeof value === "string" && (PALETTES as readonly string[]).includes(value);
}

export const TOKENS = [
  "bg", // page background
  "surface", // cards, the sample letter, inputs
  "surfaceAlt", // alternate section bands, footer
  "text",
  "muted", // secondary text
  "border", // the outline that identifies inputs and chips (UI, 3:1)
  "brand", // the given brand colour: large decorative areas only, never text
  "brandStrong", // buttons, selected chips, links
  "onBrand", // text on brandStrong
  "accent", // the given second colour: badges and decorative areas, with dark text
  "focus", // focus ring
  "markAct", // Letter X-ray highlights, with `text` on them
  "markTime",
  "markRisk",
  "markMissing",
  "error",
  "success",
] as const;
export type Token = (typeof TOKENS)[number];

export const PALETTE_TOKENS: Record<Palette, Record<Token, string>> = {
  // Periwinkle #6C7BD9 + Warm Sand #E9DCC3: approachable, confident.
  periwinkle_sand: {
    bg: "#FBF8F2",
    surface: "#FFFFFF",
    surfaceAlt: "#F3ECDF",
    text: "#1C2040",
    muted: "#4B5070",
    border: "#7D84A6",
    brand: "#6C7BD9",
    brandStrong: "#4452B8",
    onBrand: "#FFFFFF",
    accent: "#E9DCC3",
    focus: "#3341A6",
    markAct: "#DCE0F8",
    markTime: "#F6E3B4",
    markRisk: "#F8D9D3",
    markMissing: "#E4E7EC",
    error: "#A1262C",
    success: "#2E6B3A",
  },
  // Harbor Navy #1F3A5F + Warm Sage #A8B79E: grounded, reassuring.
  harbor_sage: {
    bg: "#F6F7F2",
    surface: "#FFFFFF",
    surfaceAlt: "#E8EDE3",
    text: "#15253A",
    muted: "#465464",
    border: "#7A8794",
    brand: "#1F3A5F",
    brandStrong: "#1F3A5F",
    onBrand: "#FFFFFF",
    accent: "#A8B79E",
    focus: "#1F3A5F",
    markAct: "#DCE5F0",
    markTime: "#F3E5BD",
    markRisk: "#F5D8D2",
    markMissing: "#E4E7EC",
    error: "#A1262C",
    success: "#2E6B3A",
  },
  // Crisp Slate #3E4C59 + Soft Teal #6FB7AE: calm, modern trust.
  slate_teal: {
    bg: "#F5F8F8",
    surface: "#FFFFFF",
    surfaceAlt: "#E3F1EF",
    text: "#1D2731",
    muted: "#475663",
    border: "#7B8A96",
    brand: "#3E4C59",
    brandStrong: "#1F6B62",
    onBrand: "#FFFFFF",
    accent: "#6FB7AE",
    focus: "#1D5F57",
    markAct: "#D3ECE8",
    markTime: "#F3E6BF",
    markRisk: "#F6DAD4",
    markMissing: "#E4E7EC",
    error: "#A1262C",
    success: "#2E6B3A",
  },
};

/** Every foreground/background pairing the page uses, with the AA level it needs. */
export const PAIRS: ReadonlyArray<{ fg: Token; bg: Token; kind: PairKind; where: string }> = [
  { fg: "text", bg: "bg", kind: "text", where: "body text" },
  { fg: "text", bg: "surface", kind: "text", where: "cards, letter, inputs" },
  { fg: "text", bg: "surfaceAlt", kind: "text", where: "section bands, footer" },
  { fg: "muted", bg: "bg", kind: "text", where: "secondary text" },
  { fg: "muted", bg: "surface", kind: "text", where: "secondary text on cards" },
  { fg: "muted", bg: "surfaceAlt", kind: "text", where: "secondary text on bands" },
  { fg: "brandStrong", bg: "bg", kind: "text", where: "links, eyebrows" },
  { fg: "brandStrong", bg: "surface", kind: "text", where: "links on cards, unselected chip" },
  { fg: "brandStrong", bg: "surfaceAlt", kind: "text", where: "links on bands" },
  { fg: "onBrand", bg: "brandStrong", kind: "text", where: "buttons, selected chips" },
  { fg: "text", bg: "accent", kind: "text", where: "badges" },
  { fg: "text", bg: "markAct", kind: "text", where: "X-ray highlight" },
  { fg: "text", bg: "markTime", kind: "text", where: "X-ray highlight" },
  { fg: "text", bg: "markRisk", kind: "text", where: "X-ray highlight" },
  { fg: "text", bg: "markMissing", kind: "text", where: "X-ray highlight" },
  { fg: "muted", bg: "markMissing", kind: "text", where: "X-ray card label" },
  { fg: "error", bg: "surface", kind: "text", where: "form errors" },
  { fg: "error", bg: "bg", kind: "text", where: "form errors" },
  { fg: "success", bg: "surface", kind: "text", where: "form confirmation" },
  { fg: "border", bg: "surface", kind: "ui", where: "input and chip outlines" },
  { fg: "border", bg: "bg", kind: "ui", where: "input and chip outlines" },
  { fg: "border", bg: "surfaceAlt", kind: "ui", where: "input and chip outlines" },
  { fg: "brandStrong", bg: "bg", kind: "ui", where: "button shape" },
  { fg: "brandStrong", bg: "surface", kind: "ui", where: "button shape, selected chip" },
  { fg: "focus", bg: "bg", kind: "ui", where: "focus ring" },
  { fg: "focus", bg: "surface", kind: "ui", where: "focus ring" },
  { fg: "focus", bg: "surfaceAlt", kind: "ui", where: "focus ring" },
];

function cssName(token: Token): string {
  return `--nw-${token.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`)}`;
}

/** The CSS variables of every palette. `:root` carries the default (used by /admin). */
export function paletteCss(): string {
  const block = (p: Palette) =>
    TOKENS.map((t) => `${cssName(t)}:${PALETTE_TOKENS[p][t]}`).join(";");
  const rules = PALETTES.map(
    (p) => `:root:has([data-palette="${p}"]),[data-palette="${p}"]{${block(p)}}`,
  );
  return [`:root{${block(DEFAULT_PALETTE)}}`, ...rules].join("\n");
}

export const CSS_VARIABLES: Record<Token, string> = Object.fromEntries(
  TOKENS.map((t) => [t, cssName(t)]),
) as Record<Token, string>;
