import { readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { AA, contrast, isHex, luminance } from "@/theme/contrast";
import {
  CSS_VARIABLES,
  PAIRS,
  PALETTES,
  PALETTE_TOKENS,
  TOKENS,
  isPalette,
  paletteCss,
} from "@/theme/palettes";

describe("contrast maths", () => {
  it("matches the WCAG reference values", () => {
    expect(contrast("#000000", "#FFFFFF")).toBeCloseTo(21, 5);
    expect(contrast("#FFFFFF", "#FFFFFF")).toBeCloseTo(1, 5);
    expect(contrast("#777777", "#FFFFFF")).toBeCloseTo(4.48, 2);
    expect(luminance("#FFFFFF")).toBeCloseTo(1, 5);
  });

  it("is symmetric and rejects malformed colours", () => {
    expect(contrast("#6C7BD9", "#FFFFFF")).toBeCloseTo(contrast("#FFFFFF", "#6C7BD9"), 10);
    expect(() => luminance("#FFF")).toThrow(/not a #RRGGBB/);
    expect(isHex("#12abEF")).toBe(true);
    expect(isHex("red")).toBe(false);
  });

  it("explains why the given brand colours needed darker text shades", () => {
    // White on Periwinkle fails AA for body text; Sand, Sage and Soft Teal fail even for UI.
    expect(contrast("#FFFFFF", "#6C7BD9")).toBeLessThan(AA.text);
    for (const c of ["#E9DCC3", "#A8B79E", "#6FB7AE"]) {
      expect(contrast("#FFFFFF", c)).toBeLessThan(AA.ui);
    }
  });
});

describe("palettes", () => {
  it("define every token as #RRGGBB", () => {
    for (const p of PALETTES) {
      for (const t of TOKENS) expect(isHex(PALETTE_TOKENS[p][t]), `${p}.${t}`).toBe(true);
    }
  });

  it("keep the given brand colours", () => {
    expect(PALETTE_TOKENS.periwinkle_sand).toMatchObject({ brand: "#6C7BD9", accent: "#E9DCC3" });
    expect(PALETTE_TOKENS.harbor_sage).toMatchObject({ brand: "#1F3A5F", accent: "#A8B79E" });
    expect(PALETTE_TOKENS.slate_teal).toMatchObject({ brand: "#3E4C59", accent: "#6FB7AE" });
  });

  const cases = PALETTES.flatMap((p) => PAIRS.map((pair) => [p, pair] as const));
  it.each(cases)("%s: %o meets WCAG AA", (palette, { fg, bg, kind }) => {
    const ratio = contrast(PALETTE_TOKENS[palette][fg], PALETTE_TOKENS[palette][bg]);
    expect(ratio).toBeGreaterThanOrEqual(AA[kind]);
  });

  it("render as CSS variables, with the default on :root", () => {
    const css = paletteCss();
    expect(css.startsWith(":root{--nw-bg:#FBF8F2")).toBe(true);
    for (const p of PALETTES) expect(css).toContain(`[data-palette="${p}"]{`);
    expect(CSS_VARIABLES.surfaceAlt).toBe("--nw-surface-alt");
    expect(isPalette("slate_teal")).toBe(true);
    expect(isPalette("neon_pink")).toBe(false);
    expect(isPalette(undefined)).toBe(false);
  });

  it("are wired into Tailwind, one colour per token, with Tailwind's own colours off", () => {
    const css = readFileSync(path.join(process.cwd(), "src/app/globals.css"), "utf8");
    expect(css).toContain("--color-*: initial;");
    for (const t of TOKENS) {
      const v = CSS_VARIABLES[t];
      expect(css).toContain(`: var(${v});`);
    }
  });
});

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    return statSync(full).isDirectory() ? sourceFiles(full) : /\.tsx?$/.test(name) ? [full] : [];
  });
}

describe("components use checked colours only", () => {
  const files = sourceFiles(path.join(process.cwd(), "src")).filter(
    (f) => !f.endsWith(path.join("theme", "palettes.ts")),
  );

  it("never write a raw colour", () => {
    const raw = /#[0-9a-fA-F]{3,8}\b|\b(?:rgb|hsl|oklch)a?\(|-\[#/;
    const bad = files.filter((f) =>
      raw.test(readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "")),
    );
    expect(bad).toEqual([]);
  });

  it("only put text in the text tokens", () => {
    // brand, accent, border, the backgrounds and the highlights are not text colours.
    const wrong =
      /\btext-(?:bg|surface|surface-alt|border|brand|accent|focus|mark-[a-z]+)(?![\w-])/;
    const bad = files.filter((f) => wrong.test(readFileSync(f, "utf8")));
    expect(bad).toEqual([]);
  });
});
