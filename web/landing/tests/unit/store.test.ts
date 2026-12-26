import { beforeEach, describe, expect, it } from "vitest";

import { surveySchema } from "@/lib/forms";
import { migrate } from "@/lib/migrate";
import {
  RETENTION_MONTHS,
  getStore,
  localDatabaseAllowed,
  setStore,
  type PgStore,
} from "@/lib/store";
import { everything, freshStore } from "./db";

const survey = (over: Record<string, unknown> = {}) =>
  surveySchema.parse({
    q1: ["tax", "rental"],
    q2: ["spent_hours"],
    q3: "maybe",
    q4: "about_5",
    worst: "Landlord letter, call me on 617-555-0199",
    email: "",
    palette: "slate_teal",
    themeOverride: false,
    utm: { source: "reddit" },
    website: "",
    elapsedMs: 9000,
    ...over,
  });

const contact = {
  kind: "navigator" as const,
  message: "We help 200 families a month. Can we pilot?",
  name: "Ana Ruiz",
  email: "ana@legalaid.example",
  organization: "Example Legal Aid",
};

let store: PgStore;
beforeEach(async () => {
  store = await freshStore();
});

describe("the schema", () => {
  it("has no column that could hold an IP address, user agent or device id", async () => {
    const cols = await store.sql(
      `SELECT table_name, column_name FROM information_schema.columns
       WHERE table_schema = 'public' AND table_name <> 'schema_migrations'`,
    );
    const names = cols.map((c) => String(c.column_name));
    expect(names.length).toBeGreaterThan(20);
    const banned =
      /(^|_)(ip|ip_address|addr|user_agent|ua|agent|fingerprint|referr?er|device_id|visitor_id|session_id)($|_)/;
    expect(names.filter((n) => banned.test(n))).toEqual([]);
  });

  it("applies each migration once", async () => {
    expect(await migrate(store.sql)).toEqual([]);
    const done = await store.sql("SELECT name FROM schema_migrations");
    expect(done.map((r) => r.name).sort()).toEqual([
      "001_init.sql",
      "002_survey_placement.sql",
      "003_offer_test.sql",
    ]);
  });
});

describe("saving", () => {
  it("stores the answers, redacting the free text, and the email apart", async () => {
    await store.saveSurvey(survey({ email: "Dana@Example.com", placement: "hero" }));
    const [row] = await store.sql("SELECT * FROM survey_responses");
    expect(row).toMatchObject({
      palette: "slate_teal",
      theme_override: false,
      q1: ["tax", "rental"],
      q3: "maybe",
      worst: "Landlord letter, call me on [removed]",
      utm_source: "reddit",
      utm_medium: null,
      schema_version: 2,
      placement: "hero",
    });
    expect(JSON.stringify(row)).not.toContain("Example.com");
    const early = await store.sql("SELECT * FROM early_access");
    expect(early).toHaveLength(1);
    expect(Object.keys(early[0] ?? {}).sort()).toEqual(["created_on", "email", "id"]);
  });

  it("keeps one early-access entry per address, whatever its case", async () => {
    await store.saveSurvey(survey({ email: "dana@example.com" }));
    await store.saveSurvey(survey({ email: "DANA@example.com" }));
    expect((await store.results()).earlyAccess).toBe(1);
  });

  it("counts visits per day, palette and channel", async () => {
    await store.countVisit("harbor_sage", "linkedin");
    await store.countVisit("harbor_sage", "linkedin");
    await store.countVisit("slate_teal", null);
    const rows = await store.sql("SELECT palette, utm_source, count FROM visits ORDER BY palette");
    expect(rows).toEqual([
      { palette: "harbor_sage", utm_source: "linkedin", count: 2 },
      { palette: "slate_teal", utm_source: "", count: 1 },
    ]);
  });

  it("counts the last hour for the hourly cap", async () => {
    await store.saveSurvey(survey());
    await store.saveContact(contact);
    await store.sql("UPDATE contact_messages SET created_at = now() - interval '2 hours'");
    expect(await store.recent("survey")).toBe(1);
    expect(await store.recent("contact")).toBe(0);
  });
});

describe("the planned-price test, clicks and early access on its own", () => {
  it("counts offer assignments and clicks per day, and keeps reviews apart", async () => {
    await store.countVisit("harbor_sage", null);
    await store.countVisit("slate_teal", "reddit");
    await store.countOfferVisit("case_pass");
    await store.countOfferVisit("case_pass");
    await store.countOfferVisit("pack_3");
    await store.countClick("offer_case_pass", false);
    await store.countClick("reminder", false);
    await store.countClick("reminder", false);
    await store.countClick("reminder", true);
    expect(await store.sql("SELECT offer, count FROM offer_visits ORDER BY offer")).toEqual([
      { offer: "case_pass", count: 2 },
      { offer: "pack_3", count: 1 },
    ]);
    const r = await store.results();
    expect(r.visits).toBe(2);
    expect(r.offers).toEqual([
      { key: "case_pass", visits: 2, clicks: 1 },
      { key: "pack_3", visits: 1, clicks: 0 },
    ]);
    expect(r.reminderClicks).toBe(2);
    expect(r.reviewClicksExcluded).toBe(1);
    const all = await store.results(true);
    expect(all.reminderClicks).toBe(3);
    expect(all.reviewClicksExcluded).toBe(0);
    expect(await store.recent("click")).toBe(4);
  });

  it("refuses an unknown button or price", async () => {
    await expect(store.countClick("buy_now" as never, false)).rejects.toThrow(/check/i);
    await expect(store.countOfferVisit("free" as never)).rejects.toThrow(/check/i);
  });

  it("stores an early-access email alone, once, and counts today's for the cap", async () => {
    await store.saveEarlyAccess("dana@example.com");
    await store.saveEarlyAccess("DANA@example.com");
    await store.saveEarlyAccess("kim@example.com");
    await store.sql(
      "UPDATE early_access SET created_on = current_date - 1 WHERE email LIKE 'kim%'",
    );
    expect((await store.results()).earlyAccess).toBe(2);
    expect(await store.recent("early_access")).toBe(1);
    const cols = await store.sql(
      "SELECT column_name FROM information_schema.columns WHERE table_name = 'early_access'",
    );
    expect(cols.map((c) => c.column_name).sort()).toEqual(["created_on", "email", "id"]);
  });

  it("stores the survey as version 2, with the per-case price", async () => {
    await store.saveSurvey(survey({ q4: "per_case" }));
    expect(await store.sql("SELECT schema_version, q4 FROM survey_responses")).toEqual([
      { schema_version: 2, q4: "per_case" },
    ]);
    expect((await store.results()).questions.q4).toEqual({ per_case: 1 });
  });
});

describe("the placement column", () => {
  it("is new and nullable: rows from before it keep every field they had", async () => {
    const cols = await store.sql(
      `SELECT column_name, is_nullable FROM information_schema.columns
       WHERE table_name = 'survey_responses' ORDER BY ordinal_position`,
    );
    expect(cols.map((c) => c.column_name)).toEqual([
      "id",
      "created_at",
      "schema_version",
      "palette",
      "theme_override",
      "q1",
      "q2",
      "q3",
      "q4",
      "worst",
      "utm_source",
      "utm_medium",
      "utm_campaign",
      "placement",
    ]);
    expect(cols.at(-1)?.is_nullable).toBe("YES");
    await expect(
      store.sql(
        "INSERT INTO survey_responses (schema_version, palette, q3, q4, placement) VALUES (1, 'harbor_sage', 'yes', 'about_3', 'footer')",
      ),
    ).rejects.toThrow(/check constraint/);
  });
});

describe("results", () => {
  it("counts answers, palettes and channels, leaving out reviews by default", async () => {
    await store.countVisit("slate_teal", "reddit");
    await store.countVisit("slate_teal", "reddit");
    await store.countVisit("harbor_sage", null);
    await store.saveSurvey(survey({ placement: "hero" }));
    await store.saveSurvey(survey({ q1: ["tax"], q3: "yes", utm: {}, palette: "harbor_sage" }));
    await store.saveSurvey(survey({ themeOverride: true, palette: "periwinkle_sand" }));

    const r = await store.results();
    expect(r.responses).toBe(2);
    expect(r.overridesExcluded).toBe(1);
    expect(r.questions.q1).toEqual({ tax: 2, rental: 1 });
    expect(r.questions.q3).toEqual({ maybe: 1, yes: 1 });
    expect(r.placements).toEqual({ hero: 1, "": 1 }); // "" = sent before it was recorded
    expect(r.palettes).toEqual([
      { key: "periwinkle_sand", visits: 0, responses: 0 },
      { key: "harbor_sage", visits: 1, responses: 1 },
      { key: "slate_teal", visits: 2, responses: 1 },
    ]);
    expect(r.channels).toEqual([
      { key: "reddit", visits: 2, responses: 1 },
      { key: "", visits: 1, responses: 1 },
    ]);
    expect(r.worst.map((w) => w.text)).toEqual([
      "Landlord letter, call me on [removed]",
      "Landlord letter, call me on [removed]",
    ]);

    const all = await store.results(true);
    expect(all.responses).toBe(3);
    expect(all.placements).toEqual({ hero: 1, "": 2 });
    expect(all.overridesExcluded).toBe(0);
  });
});

describe("messages and deletion", () => {
  it("lists messages newest first", async () => {
    await store.saveContact({ ...contact, name: "First" });
    await store.sql("UPDATE contact_messages SET created_at = now() - interval '1 day'");
    await store.saveContact({ ...contact, name: "Second", organization: null });
    const list = await store.contacts();
    expect(list.map((c) => c.name)).toEqual(["Second", "First"]);
    expect(list[0]?.organization).toBeNull();
    expect(list[1]?.createdAt).toBeInstanceOf(Date);
  });

  it("deletes one message, and refuses ids that are not ids", async () => {
    await store.saveContact(contact);
    const [c] = await store.contacts();
    expect(await store.deleteContact("1; DROP TABLE x")).toBe(0);
    expect(await store.deleteContact(c?.id ?? "")).toBe(1);
    expect(await store.contacts()).toEqual([]);
  });

  it("deletes everything for an email on request", async () => {
    await store.saveContact(contact);
    await store.saveContact({ ...contact, email: "other@example.org" });
    await store.saveSurvey(survey({ email: "ANA@legalaid.example" }));
    expect(await store.deleteByEmail(" ana@LegalAid.example ")).toEqual({
      contacts: 1,
      earlyAccess: 1,
    });
    expect(await store.deleteByEmail("  ")).toEqual({ contacts: 0, earlyAccess: 0 });
    expect(await everything(store)).not.toContain("ana@");
    expect((await store.results()).responses).toBe(1); // the anonymous answers stay
  });

  it(`deletes messages and emails ${RETENTION_MONTHS} months after they arrive`, async () => {
    await store.saveContact({ ...contact, name: "Old" });
    await store.saveContact({ ...contact, name: "New" });
    await store.saveSurvey(survey({ email: "old@example.org" }));
    await store.saveSurvey(survey({ email: "new@example.org" }));
    await store.sql(
      "UPDATE contact_messages SET created_at = now() - interval '12 months 1 day' WHERE name = 'Old'",
    );
    await store.sql(
      "UPDATE early_access SET created_on = current_date - interval '12 months 1 day' WHERE email = 'old@example.org'",
    );
    expect(await store.purgeExpired()).toEqual({ contacts: 1, earlyAccess: 1 });
    expect((await store.contacts()).map((c) => c.name)).toEqual(["New"]);
    expect((await store.results()).earlyAccess).toBe(1);
  });
});

describe("choosing the database", () => {
  it("uses the local database outside production, or when asked", () => {
    expect(localDatabaseAllowed({ NODE_ENV: "test" } as NodeJS.ProcessEnv)).toBe(true);
    expect(localDatabaseAllowed({ NODE_ENV: "production" } as NodeJS.ProcessEnv)).toBe(false);
    expect(
      localDatabaseAllowed({ NODE_ENV: "production", LANDING_LOCAL_DB: "1" } as NodeJS.ProcessEnv),
    ).toBe(true);
  });

  it("shares one store", async () => {
    expect(await getStore()).toBe(store);
    setStore(undefined);
    const created = await getStore();
    expect(created).not.toBe(store);
    expect(await getStore()).toBe(created);
  });

  it("gives no store in production without DATABASE_URL", async () => {
    const env = { ...process.env };
    try {
      delete process.env.DATABASE_URL;
      process.env.LANDING_LOCAL_DB = "";
      (process.env as Record<string, string>).NODE_ENV = "production";
      setStore(undefined);
      expect(await getStore()).toBeNull();
    } finally {
      process.env = env;
      setStore(undefined);
    }
  });

  it("connects to Neon when DATABASE_URL is set", async () => {
    const env = { ...process.env };
    const { neonConfig } = await import("@neondatabase/serverless");
    const seen: string[] = [];
    neonConfig.fetchFunction = async (url: string) => {
      seen.push(String(url));
      throw new Error("offline in tests");
    };
    try {
      process.env.DATABASE_URL = "postgresql://user:pw@ep-example.neon.tech/db";
      setStore(undefined);
      const neon = await getStore();
      expect(neon).not.toBeNull();
      // The query goes to Neon's HTTP endpoint (a fake fetch here: no network in tests).
      await expect(neon?.sql("SELECT 1")).rejects.toThrow();
      expect(seen[0]).toMatch(/neon\.tech\/sql$/);
    } finally {
      process.env = env;
      neonConfig.fetchFunction = undefined;
      setStore(undefined);
    }
  });
});
