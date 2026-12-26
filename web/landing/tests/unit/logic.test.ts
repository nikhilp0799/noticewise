import { describe, expect, it } from "vitest";

import { DOCUMENTS, NOTHING_WRONG } from "@/content/questions";
import { checkAdmin, safeEqual } from "@/lib/admin-auth";
import {
  isOverride,
  isReviewUrl,
  randomOffer,
  randomPalette,
  resolveOffer,
  resolvePalette,
} from "@/lib/assign";
import { isBot } from "@/lib/bots";
import {
  clickSchema,
  contactSchema,
  earlyAccessSchema,
  fieldErrors,
  surveySchema,
} from "@/lib/forms";
import { statements } from "@/lib/migrate";
import { RateLimiter, senderKey } from "@/lib/rate-limit";
import { REMOVED, redact } from "@/lib/redact";
import { percent, wilson } from "@/lib/stats";
import { EMPTY_UTM, normaliseUtm, readUtm, sanitiseUtm, sessionUtm } from "@/lib/utm";
import { PALETTES } from "@/theme/palettes";

const validSurvey = {
  q1: ["tax"],
  q2: ["spent_hours"],
  q3: "yes",
  q4: "about_3",
  worst: "The IRS letter said I owed $1,200 by March 3.",
  email: "",
  palette: "harbor_sage",
  themeOverride: false,
  utm: { source: "LinkedIn", medium: "social", campaign: "Spring 2027" },
  website: "",
  elapsedMs: 12_000,
};

describe("palette assignment", () => {
  it("assigns a new visitor a palette, and keeps a returning visitor's", () => {
    expect(resolvePalette(undefined, null, () => 0.5)).toEqual({
      palette: "harbor_sage",
      override: false,
      assigned: true,
    });
    expect(resolvePalette("slate_teal", null)).toEqual({
      palette: "slate_teal",
      override: false,
      assigned: false,
    });
  });

  it("reassigns a cookie that names no palette", () => {
    expect(resolvePalette("neon", null, () => 0).assigned).toBe(true);
  });

  it("lets ?theme= override without assigning, and ignores unknown names", () => {
    expect(resolvePalette("harbor_sage", "slate_teal")).toEqual({
      palette: "slate_teal",
      override: true,
      assigned: false,
    });
    expect(resolvePalette("harbor_sage", "neon")).toMatchObject({
      palette: "harbor_sage",
      override: false,
    });
    expect(isOverride("?theme=slate_teal", "slate_teal")).toBe(true);
    expect(isOverride("?theme=slate_teal", "harbor_sage")).toBe(false);
    expect(isOverride("", "harbor_sage")).toBe(false);
  });

  it("assigns a planned price the same way, and ?offer= reviews it", () => {
    expect(resolveOffer(undefined, null, () => 0.7)).toEqual({
      offer: "pack_3",
      override: false,
      assigned: true,
    });
    expect(resolveOffer("case_pass", null)).toMatchObject({ offer: "case_pass", assigned: false });
    expect(resolveOffer("case_pass", "pack_3")).toEqual({
      offer: "pack_3",
      override: true,
      assigned: false,
    });
    expect(resolveOffer("bogus", "nope", () => 0).assigned).toBe(true);
    // Reviewing the other test assigns nothing.
    expect(resolveOffer(undefined, null, () => 0.7, true)).toEqual({
      offer: "case_pass",
      override: true,
      assigned: false,
    });
    expect(resolvePalette(undefined, null, () => 0.9, true)).toEqual({
      palette: "periwinkle_sand",
      override: true,
      assigned: false,
    });
    expect(isReviewUrl(new URLSearchParams("offer=pack_3"))).toBe(true);
    expect(isReviewUrl(new URLSearchParams("theme=slate_teal"))).toBe(true);
    expect(isReviewUrl(new URLSearchParams("offer=free&theme=neon"))).toBe(false);
    expect(isOverride("?offer=pack_3", "harbor_sage", "pack_3")).toBe(true);
    expect(isOverride("?offer=pack_3", "harbor_sage", "case_pass")).toBe(false);
    expect(isOverride("?offer=pack_3", "harbor_sage")).toBe(false);
    const seen = { case_pass: 0, pack_3: 0 };
    for (let i = 0; i < 2000; i++) seen[randomOffer()] += 1;
    expect(Math.abs(seen.case_pass - 1000)).toBeLessThan(120);
  });

  it("spreads palettes evenly over many visitors", () => {
    const n = 3000;
    const seen: Record<string, number> = {};
    for (let i = 0; i < n; i++) {
      const p = randomPalette();
      seen[p] = (seen[p] ?? 0) + 1;
    }
    expect(Object.keys(seen).sort()).toEqual([...PALETTES].sort());
    // Each share within 1000 +/- 120 (about 5 standard deviations).
    for (const p of PALETTES) expect(Math.abs((seen[p] ?? 0) - n / 3)).toBeLessThan(120);
  });

  it("maps the random source onto the palettes without bias at the edges", () => {
    expect(randomPalette(() => 0)).toBe(PALETTES[0]);
    expect(randomPalette(() => 0.999999)).toBe(PALETTES[2]);
    expect(randomPalette(() => 1)).toBe(PALETTES[2]);
  });
});

describe("bots", () => {
  it.each([
    ["Mozilla/5.0 (compatible; Googlebot/2.1)", true],
    ["curl/8.4.0", true],
    ["Mozilla/5.0 (X11; Linux x86_64) HeadlessChrome/131.0", true],
    [null, true],
    ["Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1", false],
  ])("%s -> %s", (ua, bot) => expect(isBot(ua)).toBe(bot));
});

describe("survey validation", () => {
  it("accepts a valid answer and normalises it", () => {
    const s = surveySchema.parse(validSurvey);
    expect(s.email).toBeNull();
    expect(s.utm).toEqual({ source: "linkedin", medium: "social", campaign: "spring_2027" });
    expect(s.worst).toBe(validSurvey.worst);
  });

  it("records which survey sent it, and stores nothing when an older page leaves it out", () => {
    expect(surveySchema.parse({ ...validSurvey, placement: "hero" }).placement).toBe("hero");
    expect(surveySchema.parse({ ...validSurvey, placement: "bottom" }).placement).toBe("bottom");
    expect(surveySchema.parse(validSurvey).placement).toBeNull();
    expect(surveySchema.safeParse({ ...validSurvey, placement: "footer" }).success).toBe(false);
  });

  it("requires Q3 and Q4, with plain messages", () => {
    const r = surveySchema.safeParse({ ...validSurvey, q3: "", q4: undefined });
    expect(r.success).toBe(false);
    if (r.success) return;
    const errors = fieldErrors(r.error);
    expect(errors.q3).toBe("Please choose yes, maybe or no.");
    expect(errors.q4).toBe("Please choose what feels fair.");
  });

  it("accepts only the listed answers, each once", () => {
    for (const bad of [
      { q1: ["passport"] },
      { q1: ["tax", "tax"] },
      { q2: ["won_lottery"] },
      { q3: "sometimes" },
      { q4: "about_10" },
      { palette: "neon" },
    ]) {
      expect(surveySchema.safeParse({ ...validSurvey, ...bad }).success, JSON.stringify(bad)).toBe(
        false,
      );
    }
    expect(surveySchema.safeParse({ ...validSurvey, q1: [...DOCUMENTS.values] }).success).toBe(
      true,
    );
  });

  it("does not let 'Nothing went wrong' go with other answers", () => {
    const r = surveySchema.safeParse({ ...validSurvey, q2: [NOTHING_WRONG, "ignored"] });
    expect(r.success).toBe(false);
    expect(surveySchema.safeParse({ ...validSurvey, q2: [NOTHING_WRONG] }).success).toBe(true);
  });

  it("asks Q5 only with a Q1 answer: without one it is dropped", () => {
    expect(surveySchema.parse({ ...validSurvey, q1: [] }).worst).toBeNull();
    expect(surveySchema.parse({ ...validSurvey, worst: "   " }).worst).toBeNull();
    const long = surveySchema.safeParse({ ...validSurvey, worst: "x".repeat(281) });
    expect(long.success).toBe(false);
    if (!long.success) expect(fieldErrors(long.error).worst).toMatch(/280/);
  });

  it("checks the optional email's format", () => {
    expect(surveySchema.parse({ ...validSurvey, email: " a@b.co " }).email).toBe("a@b.co");
    const bad = surveySchema.safeParse({ ...validSurvey, email: "not-an-email" });
    expect(bad.success).toBe(false);
    if (!bad.success) expect(fieldErrors(bad.error).email).toMatch(/doesn't look right/);
  });

  it("drops malformed UTM values instead of failing", () => {
    expect(surveySchema.parse({ ...validSurvey, utm: "oops" }).utm).toEqual(EMPTY_UTM);
  });
});

describe("contact validation", () => {
  const valid = {
    kind: "investor",
    message: "Who is building this?",
    name: "Sam Lee",
    email: "sam@example.org",
    organization: "",
    website: "",
    elapsedMs: 20_000,
  };

  it("requires who you are, a message, a name and an email", () => {
    const r = contactSchema.safeParse({ ...valid, kind: "", message: " ", name: "", email: "" });
    expect(r.success).toBe(false);
    if (r.success) return;
    expect(Object.keys(fieldErrors(r.error)).sort()).toEqual(["email", "kind", "message", "name"]);
  });

  it("keeps the organization optional and limits lengths", () => {
    expect(contactSchema.parse(valid).organization).toBeNull();
    expect(contactSchema.safeParse({ ...valid, message: "x".repeat(1001) }).success).toBe(false);
    expect(contactSchema.safeParse({ ...valid, email: "sam@" }).success).toBe(false);
  });

  it("names the form when an error has no field", () => {
    const r = contactSchema.safeParse(null);
    expect(r.success).toBe(false);
    if (!r.success) expect(Object.keys(fieldErrors(r.error))).toEqual(["form"]);
  });
});

describe("early access and click validation", () => {
  it("needs a real email, and keeps the spam fields", () => {
    const ok = earlyAccessSchema.parse({ email: " dana@example.org ", elapsedMs: 4000 });
    expect(ok).toEqual({ email: "dana@example.org", website: "", elapsedMs: 4000 });
    const empty = earlyAccessSchema.safeParse({ email: "", elapsedMs: 4000 });
    expect(empty.success || fieldErrors(empty.error).email).toBe("Please give your email.");
  });

  it("knows only the counted buttons", () => {
    expect(clickSchema.parse({ target: "offer_case_pass", review: false })).toEqual({
      target: "offer_case_pass",
      review: false,
    });
    expect(clickSchema.safeParse({ target: "offer_free", review: false }).success).toBe(false);
    expect(clickSchema.safeParse({ target: "reminder", review: "yes" }).success).toBe(false);
  });

  it("accepts the per-case price in the survey", () => {
    expect(surveySchema.parse({ ...validSurvey, q4: "per_case" }).q4).toBe("per_case");
  });
});

describe("UTM capture", () => {
  it("reads, lower-cases and drops what doesn't fit", () => {
    expect(readUtm("?utm_source=Reddit&utm_medium=Post+Link&utm_campaign=%3Cscript%3E")).toEqual({
      source: "reddit",
      medium: "post_link",
      campaign: null,
    });
    expect(normaliseUtm("x".repeat(65))).toBeNull();
    expect(normaliseUtm(42)).toBeNull();
    expect(sanitiseUtm(null)).toEqual(EMPTY_UTM);
  });

  it("keeps the landing tags for the tab, and a new tagged link replaces them", () => {
    const kept = new Map<string, string>();
    const storage = {
      getItem: (k: string) => kept.get(k) ?? null,
      setItem: (k: string, v: string) => void kept.set(k, v),
    };
    expect(sessionUtm("?utm_source=flyer", storage).source).toBe("flyer");
    expect(sessionUtm("", storage).source).toBe("flyer");
    expect(sessionUtm("?utm_source=neu_groups", storage).source).toBe("neu_groups");
    expect(sessionUtm("", null)).toEqual(EMPTY_UTM);
  });

  it("falls back to the URL when storage is blocked or corrupt", () => {
    const blocked = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    };
    expect(sessionUtm("?utm_source=reddit", blocked).source).toBe("reddit");
    expect(sessionUtm("", { getItem: () => "{oops", setItem: () => undefined })).toEqual(EMPTY_UTM);
  });
});

describe("redaction of the free-text answer", () => {
  it.each([
    ["write to me at dana@example.com please", `write to me at ${REMOVED} please`],
    ["call 617-555-0199 today", `call ${REMOVED} today`],
    ["call (617) 555 0199", `call ${REMOVED}`],
    ["my SSN 123-45-6789", `my SSN ${REMOVED}`],
    ["case WM-RN-18071659 was closed", `case WM-RN-${REMOVED} was closed`],
    ["account 12345", `account ${REMOVED}`],
  ])("%s", (input, expected) => expect(redact(input)).toBe(expected));

  it("keeps dates, prices and short numbers", () => {
    const text = "Owed $1,200.00 by 03/15/2027, 30 days, room 12";
    expect(redact(text)).toBe(text);
  });
});

describe("rate limiting", () => {
  it("allows the limit within the window, then refuses until it passes", () => {
    let now = 0;
    const limiter = new RateLimiter(2, 1000, () => now);
    expect(limiter.allow("a")).toBe(true);
    expect(limiter.allow("a")).toBe(true);
    expect(limiter.allow("a")).toBe(false);
    expect(limiter.allow("b")).toBe(true);
    now = 1001;
    expect(limiter.allow("a")).toBe(true);
  });

  it("forgets the oldest senders beyond its size cap", () => {
    const limiter = new RateLimiter(1, 60_000);
    for (let i = 0; i < 10_005; i++) limiter.allow(`k${i}`);
    expect(limiter.size).toBe(10_000);
  });

  it("keys senders by a keyed hash, never the address itself", () => {
    const a = senderKey(new Headers({ "x-forwarded-for": "203.0.113.7, 10.0.0.1" }));
    expect(a).not.toContain("203.0.113.7");
    expect(a).toBe(senderKey(new Headers({ "x-real-ip": "203.0.113.7" })));
    expect(a).not.toBe(senderKey(new Headers({ "x-forwarded-for": "203.0.113.8" })));
    expect(senderKey(new Headers())).toBe(senderKey(new Headers()));
  });
});

describe("conversion intervals", () => {
  it("gives a Wilson interval", () => {
    const w = wilson(10, 100);
    expect(w.rate).toBeCloseTo(0.1, 10);
    expect(w.low).toBeCloseTo(0.0552, 3);
    expect(w.high).toBeCloseTo(0.1744, 3);
    expect(wilson(0, 0)).toEqual({ rate: null, low: null, high: null });
    expect(wilson(5, 3).rate).toBe(1);
    expect(percent(0.1234)).toBe("12.3 %");
    expect(percent(null)).toBe("–");
  });
});

describe("admin auth", () => {
  const basic = (user: string, pass: string) => `Basic ${btoa(`${user}:${pass}`)}`;
  const secret = "a-long-enough-secret";

  it("accepts the secret with any user name", async () => {
    expect(await checkAdmin(basic("owner", secret), secret)).toBe("ok");
    expect(await checkAdmin(basic("", secret), secret)).toBe("ok");
  });

  it("refuses a wrong, missing or malformed password", async () => {
    expect(await checkAdmin(basic("owner", "nope"), secret)).toBe("unauthorised");
    expect(await checkAdmin(null, secret)).toBe("unauthorised");
    expect(await checkAdmin("Bearer x", secret)).toBe("unauthorised");
    expect(await checkAdmin("Basic %%%", secret)).toBe("unauthorised");
    expect(await checkAdmin(`Basic ${btoa("nocolon")}`, secret)).toBe("unauthorised");
  });

  it("stays shut until a long enough secret is set", async () => {
    expect(await checkAdmin(basic("o", "short"), "short")).toBe("not_configured");
    expect(await checkAdmin(basic("o", ""), undefined)).toBe("not_configured");
  });

  it("compares in constant time over the hashes", async () => {
    expect(await safeEqual("abc", "abc")).toBe(true);
    expect(await safeEqual("abc", "abd")).toBe(false);
    expect(await safeEqual("abc", "abcdef")).toBe(false);
  });
});

describe("migration splitting", () => {
  it("drops comments and splits on statement ends", () => {
    expect(statements("-- note\nCREATE TABLE a (x int);\n\nCREATE INDEX b ON a (x);\n")).toEqual([
      "CREATE TABLE a (x int)",
      "CREATE INDEX b ON a (x)",
    ]);
  });
});
