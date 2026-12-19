import { describe, expect, it, vi } from "vitest";

vi.mock("next/font/local", () => ({
  default: () => ({ variable: "font-var", className: "font" }),
}));
vi.mock("@vercel/analytics/next", () => ({ Analytics: () => null }));

describe("root layout", () => {
  it("inlines the palette variables, sets the language and adds analytics only on Vercel", async () => {
    vi.resetModules();
    vi.stubEnv("VERCEL", "");
    const { default: RootLayout, metadata } = await import("@/app/layout");
    const html = RootLayout({ children: "page" });
    expect(html.props.lang).toBe("en");
    const [head, body] = html.props.children;
    expect(head.props.children.props.children).toContain('[data-palette="harbor_sage"]');
    expect(body.props.children[1]).toBeNull();
    expect(String(metadata.title)).toContain("in development");

    vi.resetModules();
    vi.stubEnv("VERCEL", "1");
    const onVercel = (await import("@/app/layout")).default({ children: "page" });
    expect(onVercel.props.children[1].props.children[1]).not.toBeNull();
    vi.unstubAllEnvs();
  });
});

describe("proxy file", () => {
  it("matches the page, the variants and /admin only", async () => {
    const { config } = await import("@/proxy");
    expect(config.matcher).toEqual(["/", "/p/:path*", "/admin/:path*"]);
  });
});
