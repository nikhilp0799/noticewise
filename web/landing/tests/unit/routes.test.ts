import { readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";

import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { POST as postContact } from "@/app/api/contact/route";
import { GET as purge } from "@/app/api/cron/purge/route";
import { POST as postSurvey } from "@/app/api/survey/route";
import { MAX_BODY_CHARS, MESSAGES, intake } from "@/lib/intake";
import { SURVEY_HOURLY_CAP } from "@/lib/limits";
import { RateLimiter } from "@/lib/rate-limit";
import { setStore, type PgStore } from "@/lib/store";
import { surveySchema } from "@/lib/forms";
import { proxy } from "@/proxy";
import { handle } from "@/lib/proxy-handler";
import { everything, freshStore } from "./db";

const IP = "198.51.100.77";
const UA = "NoticewiseTestAgent/9.9 (Macintosh)";
let ipCounter = 0;

/** Each request from a new address unless one is given, so the rate limit stays out of the way. */
function post(url: string, body: unknown, ip = `192.0.2.${++ipCounter % 250}`) {
  return new Request(`http://localhost${url}`, {
    method: "POST",
    headers: { "content-type": "application/json", "x-forwarded-for": ip, "user-agent": UA },
    body: typeof body === "string" ? body : JSON.stringify(body),
  });
}

const survey = {
  q1: ["benefits"],
  q2: ["missed_deadline"],
  q3: "yes",
  q4: "pay_per_use",
  worst: "SNAP renewal letter came after the deadline",
  email: "early@example.org",
  palette: "periwinkle_sand",
  themeOverride: false,
  utm: { source: "flyer", medium: "print", campaign: "library" },
  website: "",
  elapsedMs: 15_000,
};

const contact = {
  kind: "press",
  message: "Could we talk about the project?",
  name: "Jo Writer",
  email: "jo@news.example",
  organization: "https://news.example",
  website: "",
  elapsedMs: 30_000,
};

let store: PgStore;
beforeEach(async () => {
  store = await freshStore();
});
afterEach(() => {
  vi.restoreAllMocks();
  setStore(undefined);
});

describe("POST /api/survey", () => {
  it("stores a valid answer and replies ok", async () => {
    const res = await postSurvey(post("/api/survey", survey));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ok: true });
    expect(res.headers.get("cache-control")).toBe("no-store");
    const r = await store.results();
    expect(r.responses).toBe(1);
    expect(r.earlyAccess).toBe(1);
    expect(r.channels[0]).toEqual({ key: "flyer", visits: 0, responses: 1 });
  });

  it("refuses invalid answers with a message per field", async () => {
    const res = await postSurvey(post("/api/survey", { ...survey, q3: "sometimes" }));
    expect(res.status).toBe(400);
    const body = await res.json();
    expect(body.message).toBe(MESSAGES.invalid);
    expect(body.fields.q3).toBe("Please choose yes, maybe or no.");
    expect((await store.results()).responses).toBe(0);
  });

  it("drops a bot that fills the honeypot, telling it all went well", async () => {
    const res = await postSurvey(
      post("/api/survey", { ...survey, website: "http://spam.example" }),
    );
    expect(res.status).toBe(200);
    expect(await everything(store)).not.toContain("benefits");
  });

  it("refuses a form sent faster than a person can", async () => {
    const res = await postSurvey(post("/api/survey", { ...survey, elapsedMs: 800 }));
    expect(res.status).toBe(400);
    expect((await res.json()).message).toBe(MESSAGES.tooFast);
  });

  it("rate-limits one sender: 5 sends in 10 minutes", async () => {
    const from = "203.0.113.200";
    const codes = [];
    for (let i = 0; i < 6; i++)
      codes.push((await postSurvey(post("/api/survey", survey, from))).status);
    expect(codes).toEqual([200, 200, 200, 200, 200, 429]);
    expect((await store.results()).responses).toBe(5);
  });

  it("stops at the hourly cap across all senders", async () => {
    await store.sql(
      `INSERT INTO survey_responses (schema_version, palette, q3, q4)
       SELECT 1, 'harbor_sage', 'yes', 'about_3' FROM generate_series(1, $1)`,
      [SURVEY_HOURLY_CAP],
    );
    const res = await postSurvey(post("/api/survey", survey));
    expect(res.status).toBe(503);
    expect((await res.json()).message).toBe(MESSAGES.busy);
  });

  it("refuses oversized, malformed and non-object bodies", async () => {
    expect((await postSurvey(post("/api/survey", "x".repeat(MAX_BODY_CHARS + 1)))).status).toBe(
      413,
    );
    expect((await postSurvey(post("/api/survey", "{not json"))).status).toBe(400);
    expect((await postSurvey(post("/api/survey", "42"))).status).toBe(400);
  });
});

describe("POST /api/contact", () => {
  it("stores a message in its own table, unlinked to any survey answer", async () => {
    await postSurvey(post("/api/survey", survey));
    const res = await postContact(post("/api/contact", contact));
    expect(res.status).toBe(200);
    const [msg] = await store.contacts();
    expect(msg).toMatchObject({
      kind: "press",
      name: "Jo Writer",
      organization: "https://news.example",
    });
    const cols = await store.sql(
      `SELECT column_name FROM information_schema.columns WHERE table_name = 'contact_messages'`,
    );
    expect(cols.map((c) => c.column_name).sort()).toEqual(
      ["created_at", "email", "id", "kind", "message", "name", "organization"].sort(),
    );
  });

  it("has the same spam protection as the survey", async () => {
    expect((await postContact(post("/api/contact", { ...contact, website: "x" }))).status).toBe(
      200,
    );
    expect((await postContact(post("/api/contact", { ...contact, elapsedMs: 10 }))).status).toBe(
      400,
    );
    const missing = await postContact(post("/api/contact", { ...contact, name: "", email: "" }));
    expect(missing.status).toBe(400);
    expect(Object.keys((await missing.json()).fields).sort()).toEqual(["email", "name"]);
    expect(await store.contacts()).toEqual([]);
  });
});

describe("the no-IP rule", () => {
  it("stores no address, user agent or header from either form", async () => {
    await postSurvey(post("/api/survey", survey, IP));
    await postContact(post("/api/contact", contact, IP));
    const stored = await everything(store);
    expect(stored).toContain("jo@news.example"); // the rows are there
    for (const secret of [IP, UA, "NoticewiseTestAgent", "x-forwarded-for"]) {
      expect(stored).not.toContain(secret);
    }
  });

  it("logs a failed save without anything from the request", async () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => undefined);
    vi.spyOn(store, "saveSurvey").mockRejectedValue(new Error("connection reset"));
    const res = await postSurvey(post("/api/survey", survey, IP));
    expect(res.status).toBe(500);
    expect(log).toHaveBeenCalledTimes(1);
    const logged = JSON.stringify(log.mock.calls);
    expect(logged).toContain("connection reset");
    for (const secret of [IP, UA, "early@example.org"]) expect(logged).not.toContain(secret);
  });

  it("reads the address in one module only, and the user agent only to skip bots", () => {
    const files = walk(path.join(process.cwd(), "src"));
    const reading = (pattern: RegExp) =>
      files
        .filter((f) => pattern.test(readFileSync(f, "utf8")))
        .map((f) => path.relative(process.cwd(), f));
    expect(reading(/x-forwarded-for|x-real-ip|\.ip\b|geo\b/)).toEqual(["src/lib/rate-limit.ts"]);
    expect(reading(/user-agent|userAgent\(/i)).toEqual(["src/lib/proxy-handler.ts"]);
    expect(reading(/["']referer["']|["']cookie["']/i)).toEqual([]);
  });
});

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const f = path.join(dir, n);
    return statSync(f).isDirectory() ? walk(f) : [f];
  });
}

describe("intake without a database", () => {
  it("answers 503 when no store is configured", async () => {
    const res = await intake(post("/api/survey", survey), {
      kind: "survey",
      schema: surveySchema,
      limiter: new RateLimiter(5, 1000),
      hourlyCap: 10,
      save: async () => undefined,
      store: async () => null,
    });
    expect(res.status).toBe(503);
    expect((await res.json()).message).toBe(MESSAGES.offline);
  });
});

describe("GET /api/cron/purge", () => {
  const get = (auth?: string) =>
    new Request("http://localhost/api/cron/purge", {
      headers: auth ? { authorization: auth } : {},
    });

  it("needs the cron secret", async () => {
    vi.stubEnv("CRON_SECRET", "cron-secret-value");
    expect((await purge(get())).status).toBe(401);
    expect((await purge(get("Bearer wrong"))).status).toBe(401);
    vi.unstubAllEnvs();
    expect((await purge(get("Bearer "))).status).toBe(401); // unset secret: always refused
  });

  it("deletes expired messages and emails", async () => {
    vi.stubEnv("CRON_SECRET", "cron-secret-value");
    await store.saveContact({ ...contact, kind: "press", organization: null });
    await store.sql("UPDATE contact_messages SET created_at = now() - interval '13 months'");
    const res = await purge(get("Bearer cron-secret-value"));
    expect(await res.json()).toEqual({ ok: true, deleted: { contacts: 1, earlyAccess: 0 } });
    vi.unstubAllEnvs();
  });

  it("answers 503 without a database", async () => {
    vi.stubEnv("CRON_SECRET", "cron-secret-value");
    setStore(null);
    expect((await purge(get("Bearer cron-secret-value"))).status).toBe(503);
    vi.unstubAllEnvs();
  });
});

describe("the proxy", () => {
  const browser = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1";
  const req = (url: string, headers: Record<string, string> = {}) =>
    new NextRequest(`https://noticewise.example${url}`, {
      headers: { "user-agent": browser, ...headers },
    });
  const event = () => {
    const pending: Promise<unknown>[] = [];
    return { pending, waitUntil: (p: Promise<unknown>) => void pending.push(p) };
  };

  it("assigns a new visitor a palette, sets the one cookie and counts the visit", async () => {
    const ev = event();
    const counted: unknown[] = [];
    const res = await handle(
      req("/?utm_source=LinkedIn"),
      ev,
      async (p, s) => void counted.push([p, s]),
    );
    const target = res.headers.get("x-middleware-rewrite") ?? "";
    const palette = target.match(/\/p\/([a-z_]+)/)?.[1];
    expect(palette).toBeTruthy();
    const cookie = res.cookies.get("nw_palette");
    expect(cookie?.value).toBe(palette);
    expect(cookie).toMatchObject({ httpOnly: true, sameSite: "lax", secure: true, path: "/" });
    expect(cookie?.maxAge).toBe(60 * 60 * 24 * 90);
    await Promise.all(ev.pending);
    expect(counted).toEqual([[palette, "linkedin"]]);
    expect(target).toContain("utm_source=LinkedIn"); // the query reaches the page
  });

  it("keeps a returning visitor's palette and does not count again", async () => {
    const ev = event();
    const res = await handle(req("/", { cookie: "nw_palette=harbor_sage" }), ev, async () => {
      throw new Error("should not count");
    });
    expect(res.headers.get("x-middleware-rewrite")).toContain("/p/harbor_sage");
    expect(res.cookies.get("nw_palette")).toBeUndefined();
    expect(ev.pending).toEqual([]);
  });

  it("shows ?theme= without changing the cookie or counting", async () => {
    const ev = event();
    const res = await handle(req("/?theme=slate_teal", { cookie: "nw_palette=harbor_sage" }), ev);
    expect(res.headers.get("x-middleware-rewrite")).toContain("/p/slate_teal");
    expect(res.headers.get("set-cookie")).toBeNull();
    expect(ev.pending).toEqual([]);
    const fresh = await handle(req("/?theme=slate_teal"), event());
    expect(fresh.headers.get("set-cookie")).toBeNull(); // a reviewer is never assigned
  });

  it("does not count bots, but still gives them a page", async () => {
    const ev = event();
    const res = await handle(req("/", { "user-agent": "Googlebot/2.1" }), ev);
    expect(res.headers.get("x-middleware-rewrite")).toMatch(/\/p\//);
    expect(ev.pending).toEqual([]);
  });

  it("counts visits in the database, and survives a failed count", async () => {
    const ev = event();
    await proxy(req("/?utm_source=reddit"), ev as never);
    await Promise.all(ev.pending);
    expect((await store.results()).channels).toEqual([{ key: "reddit", visits: 1, responses: 0 }]);

    const log = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const ev2 = event();
    await handle(req("/"), ev2, async () => {
      throw new Error("db down");
    });
    await Promise.all(ev2.pending);
    expect(log).toHaveBeenCalledWith("noticewise visit count failed:", "db down");
  });

  it("sends the prerendered variants back to / so every visit is assigned the same way", async () => {
    const res = await handle(req("/p/slate_teal?utm_source=x"), event());
    expect(res.status).toBe(308);
    expect(res.headers.get("location")).toBe("https://noticewise.example/?utm_source=x");
  });

  it("guards /admin with Basic auth", async () => {
    vi.stubEnv("ADMIN_SECRET", "admin-secret-for-tests");
    const none = await handle(req("/admin/results"), event());
    expect(none.status).toBe(401);
    expect(none.headers.get("www-authenticate")).toMatch(/^Basic realm=/);
    const ok = await handle(
      req("/admin/results", { authorization: `Basic ${btoa("me:admin-secret-for-tests")}` }),
      event(),
    );
    expect(ok.headers.get("x-middleware-next")).toBe("1");
    vi.stubEnv("ADMIN_SECRET", "");
    expect((await handle(req("/admin/results"), event())).status).toBe(503);
    vi.unstubAllEnvs();
  });
});
