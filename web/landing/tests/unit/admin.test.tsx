// @vitest-environment jsdom
import { render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ResultsView, looksLikeDeletionRequest } from "@/components/admin/ResultsView";
import type { ContactMessage, Results } from "@/lib/store";

const headerStore = { authorization: null as string | null };
vi.mock("next/headers", () => ({
  headers: async () =>
    new Headers(headerStore.authorization ? { authorization: headerStore.authorization } : {}),
}));
vi.mock("next/navigation", () => ({
  redirect: (url: string) => {
    throw new Error(`REDIRECT ${url}`);
  },
  notFound: () => {
    throw new Error("NOT_FOUND");
  },
}));

const results: Results = {
  responses: 4,
  overridesExcluded: 2,
  questions: {
    q1: { tax: 3, benefits: 1 },
    q2: { spent_hours: 2 },
    q3: { yes: 3, no: 1 },
    q4: { about_3: 4 },
  },
  placements: { hero: 3, "": 1 },
  palettes: [
    { key: "periwinkle_sand", visits: 40, responses: 2 },
    { key: "harbor_sage", visits: 0, responses: 0 },
    { key: "slate_teal", visits: 38, responses: 2 },
  ],
  channels: [
    { key: "linkedin", visits: 50, responses: 3 },
    { key: "", visits: 28, responses: 1 },
  ],
  earlyAccess: 3,
  worst: [{ createdAt: new Date("2027-01-02T10:00:00Z"), text: "The [removed] letter" }],
  visits: 78,
  offers: [
    { key: "case_pass", visits: 40, clicks: 6 },
    { key: "pack_3", visits: 0, clicks: 0 },
  ],
  reminderClicks: 9,
  reviewClicksExcluded: 4,
};

const contacts: ContactMessage[] = [
  {
    id: "1",
    createdAt: new Date("2027-01-03T09:30:00Z"),
    kind: "potential_user",
    message: "Please delete my data",
    name: "Kim",
    email: "kim@example.org",
    organization: null,
  },
  {
    id: "2",
    createdAt: new Date("2027-01-01T09:30:00Z"),
    kind: "investor",
    message: "Timeline?",
    name: "Pat",
    email: "pat@fund.example",
    organization: "Fund",
  },
];

const noop = async () => undefined;

describe("results view", () => {
  it("leaves out the not-recorded row when every response has a placement", () => {
    render(
      <ResultsView
        results={{ ...results, responses: 0, placements: {} }}
        contacts={[]}
        includeOverrides={false}
        notice={null}
        deleteContact={noop}
        deleteEmail={noop}
      />,
    );
    const where = screen.getByRole("table", { name: "Where people answered" });
    expect(within(where).getAllByRole("row")).toHaveLength(3);
    expect(where.textContent).toContain("–");
  });

  it("shows counts, palettes with intervals and channels, without emails in the summary", () => {
    render(
      <ResultsView
        results={results}
        contacts={contacts}
        includeOverrides={false}
        notice={null}
        deleteContact={noop}
        deleteEmail={noop}
      />,
    );
    const summary = document.getElementById("summary") as HTMLElement;
    expect(summary.textContent).not.toContain("@");
    const where = within(summary).getByRole("table", { name: "Where people answered" });
    const rows = within(where)
      .getAllByRole("row")
      .slice(1)
      .map((r) => r.textContent);
    expect(rows).toEqual([
      "Hero card375 %",
      "Bottom section00 %",
      "Not recorded (sent before 2026-12-24)125 %",
    ]);
    const palettes = within(summary).getByRole("table", { name: "Per palette" });
    expect(palettes.textContent).toContain("periwinkle_sand4025.0 %");
    expect(palettes.textContent).toMatch(/1\.\d %\sto\s1\d\.\d %/);
    expect(within(summary).getByRole("table", { name: /Per channel/ }).textContent).toContain(
      "(no tag)",
    );
    expect(summary.textContent).toContain("Tax forms3 (75 %)");
    expect(screen.getByText(/2 response\(s\) sent while reviewing/)).toBeTruthy();

    const offers = within(summary).getByRole("table", { name: "Planned price and Remind me" });
    const offerRows = within(offers)
      .getAllByRole("row")
      .slice(1)
      .map((r) => [...r.children].map((c) => c.textContent));
    expect(offerRows[0]?.slice(0, 4)).toEqual(["Case pass, about $5", "40", "6", "15.0 %"]);
    expect(offerRows[0]?.[4]).toMatch(/^\d+\.\d % to \d+\.\d %$/);
    expect(offerRows[1]).toEqual(["3-letter pack, about $9", "0", "0", "–", "–"]);
    expect(offerRows[2]?.slice(0, 4)).toEqual(["Remind me (X-ray, everyone)", "78", "9", "11.5 %"]);
    expect(summary.textContent).toContain("4 click(s) made while reviewing left out.");
    expect(screen.getByRole("link", { name: "Include them" }).getAttribute("href")).toBe(
      "/admin/results?overrides=1",
    );
  });

  it("lists messages newest first with who they are, and flags deletion requests", () => {
    render(
      <ResultsView
        results={results}
        contacts={contacts}
        includeOverrides
        notice="Deleted 1 message(s)."
        deleteContact={noop}
        deleteEmail={noop}
      />,
    );
    const items = within(document.getElementById("messages") as HTMLElement).getAllByRole(
      "listitem",
    );
    expect(items[0]?.textContent).toMatch(/Potential user.*Deletion request\?.*Kim/);
    expect(items[1]?.textContent).toMatch(/Investor.*Pat.*Fund/);
    expect(items[1]?.textContent).not.toContain("Deletion request");
    expect(screen.getByRole("status").textContent).toBe("Deleted 1 message(s).");
    expect(screen.getByRole("link", { name: "Leave them out" })).toBeTruthy();
    expect(looksLikeDeletionRequest("Por favor, borrar mis datos")).toBe(true);
    expect(looksLikeDeletionRequest("Deleted scenes")).toBe(false);
  });
});

describe("admin page and actions", () => {
  beforeEach(async () => {
    vi.stubEnv("ADMIN_SECRET", "admin-secret-for-tests");
    headerStore.authorization = `Basic ${btoa("me:admin-secret-for-tests")}`;
    const { freshStore } = await import("./db");
    const store = await freshStore();
    await store.saveContact({
      kind: "press",
      message: "Hi",
      name: "Jo",
      email: "jo@x.example",
      organization: null,
    });
  });
  afterEach(async () => {
    vi.unstubAllEnvs();
    const { setStore } = await import("@/lib/store");
    setStore(undefined);
  });

  it("renders the results for the owner", async () => {
    const { default: AdminResults } = await import("@/app/admin/results/page");
    render(await AdminResults({ searchParams: Promise.resolve({ deleted: "1" }) }));
    expect(screen.getByRole("heading", { name: "Results" })).toBeTruthy();
    expect(screen.getByText("Deleted 1 message(s).")).toBeTruthy();
    expect(screen.getByText(/jo@x.example/)).toBeTruthy();
  });

  it("reports an erase and the include-reviews view", async () => {
    const { default: AdminResults } = await import("@/app/admin/results/page");
    render(
      await AdminResults({ searchParams: Promise.resolve({ erased: "2-1", overrides: "1" }) }),
    );
    expect(screen.getByText("Deleted 2 message(s) and 1 early-access email(s).")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Leave them out" })).toBeTruthy();
  });

  it("says when no database is configured", async () => {
    const { setStore } = await import("@/lib/store");
    setStore(null);
    const { default: AdminResults } = await import("@/app/admin/results/page");
    render(await AdminResults({ searchParams: Promise.resolve({}) }));
    expect(screen.getByText(/No database is configured/)).toBeTruthy();
  });

  it("refuses the page and the actions without the secret, even past the proxy", async () => {
    headerStore.authorization = null;
    const { default: AdminResults } = await import("@/app/admin/results/page");
    const actions = await import("@/app/admin/results/actions");
    await expect(AdminResults({ searchParams: Promise.resolve({}) })).rejects.toThrow(
      "unauthorised",
    );
    await expect(actions.deleteContactAction(new FormData())).rejects.toThrow("unauthorised");
    await expect(actions.deleteEmailAction(new FormData())).rejects.toThrow("unauthorised");
  });

  it("deletes a message, and everything for an email", async () => {
    const actions = await import("@/app/admin/results/actions");
    const { getStore } = await import("@/lib/store");
    const store = await getStore();
    const [msg] = (await store?.contacts()) ?? [];
    const one = new FormData();
    one.set("id", msg?.id ?? "");
    await expect(actions.deleteContactAction(one)).rejects.toThrow(
      "REDIRECT /admin/results?deleted=1#messages",
    );
    await store?.saveContact({
      kind: "other",
      message: "delete me",
      name: "Jo",
      email: "JO@x.example",
      organization: null,
    });
    const byEmail = new FormData();
    byEmail.set("email", "jo@x.example");
    await expect(actions.deleteEmailAction(byEmail)).rejects.toThrow(
      "REDIRECT /admin/results?erased=1-0#erase",
    );
    await expect(actions.deleteContactAction(new FormData())).rejects.toThrow("deleted=0");
  });

  it("does nothing harmful without a database", async () => {
    const { setStore } = await import("@/lib/store");
    setStore(null);
    const actions = await import("@/app/admin/results/actions");
    await expect(actions.deleteContactAction(new FormData())).rejects.toThrow("deleted=0");
    await expect(actions.deleteEmailAction(new FormData())).rejects.toThrow("erased=0-0");
  });
});

describe("layout and pages", () => {
  it("prerenders one page per palette and nothing else", async () => {
    const page = await import("@/app/p/[palette]/[offer]/page");
    expect(page.generateStaticParams()).toEqual([
      { palette: "periwinkle_sand", offer: "case_pass" },
      { palette: "periwinkle_sand", offer: "pack_3" },
      { palette: "harbor_sage", offer: "case_pass" },
      { palette: "harbor_sage", offer: "pack_3" },
      { palette: "slate_teal", offer: "case_pass" },
      { palette: "slate_teal", offer: "pack_3" },
    ]);
    expect(page.dynamicParams).toBe(false);
    const el = await page.default({
      params: Promise.resolve({ palette: "harbor_sage", offer: "pack_3" }),
    });
    expect(el.props).toEqual({ palette: "harbor_sage", offer: "pack_3" });
    await expect(
      page.default({ params: Promise.resolve({ palette: "neon", offer: "pack_3" }) }),
    ).rejects.toThrow("NOT_FOUND");
    await expect(
      page.default({ params: Promise.resolve({ palette: "harbor_sage", offer: "free" }) }),
    ).rejects.toThrow("NOT_FOUND");
  });
});
