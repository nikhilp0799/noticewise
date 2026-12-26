/**
 * Storage for the survey, early-access emails, "Talk to us" messages, visit counts and the
 * click counts of the planned-price test.
 *
 * One SQL implementation over a small query function: Neon's HTTP driver in production,
 * and PGlite (Postgres compiled to WebAssembly, in memory) for tests and local work, so
 * the tests run the real migration and the real queries.
 */
import { OFFERS, offerTarget, type ClickTarget, type Offer } from "@/content/questions";
import type { Contact, Survey } from "./forms";
import { SURVEY_SCHEMA_VERSION } from "./forms";
import { redact } from "./redact";
import { migrate } from "./migrate";
import { PALETTES, type Palette } from "@/theme/palettes";

export type Row = Record<string, unknown>;
export type Sql = (text: string, params?: unknown[]) => Promise<Row[]>;

export const RETENTION_MONTHS = 12;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export type Counts = Record<string, number>;
export type Funnel = { key: string; visits: number; responses: number };
/** A planned price: visitors assigned it, and clicks on it. */
export type OfferFunnel = { key: Offer; visits: number; clicks: number };
/** What `recent` counts against a cap: the last hour of survey answers or messages, or
 * today's early-access emails or clicks (early_access keeps the date only). */
export type CapKind = "survey" | "contact" | "early_access" | "click";
export type Results = {
  responses: number;
  overridesExcluded: number;
  questions: { q1: Counts; q2: Counts; q3: Counts; q4: Counts };
  /** Responses by where they were sent from; "" counts rows sent before it was recorded. */
  placements: Counts;
  palettes: Funnel[];
  channels: Funnel[];
  earlyAccess: number;
  worst: { createdAt: Date; text: string }[];
  /** Every counted visit (new palette assignments), the base for the reminder's rate. */
  visits: number;
  offers: OfferFunnel[];
  reminderClicks: number;
  /** Clicks made while reviewing (`?theme=` or `?offer=`), left out unless included. */
  reviewClicksExcluded: number;
};
export type ContactFields = Omit<Contact, "website" | "elapsedMs">;
export type ContactMessage = ContactFields & { id: string; createdAt: Date };

const num = (v: unknown) => Number(v ?? 0);

function counts(rows: Row[]): Counts {
  return Object.fromEntries(rows.map((r) => [String(r.v), num(r.n)]));
}

export class PgStore {
  constructor(readonly sql: Sql) {}

  /** The answers, and the optional email in its own table: two unrelated inserts. */
  async saveSurvey(s: Survey): Promise<void> {
    await this.sql(
      `INSERT INTO survey_responses
         (schema_version, palette, theme_override, q1, q2, q3, q4, worst,
          utm_source, utm_medium, utm_campaign, placement)
       VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)`,
      [
        SURVEY_SCHEMA_VERSION,
        s.palette,
        s.themeOverride,
        s.q1,
        s.q2,
        s.q3,
        s.q4,
        s.worst === null ? null : redact(s.worst),
        s.utm.source,
        s.utm.medium,
        s.utm.campaign,
        s.placement,
      ],
    );
    if (s.email !== null) await this.saveEarlyAccess(s.email);
  }

  /** An early-access email on its own (an address already on the list is left as it is). */
  async saveEarlyAccess(email: string): Promise<void> {
    await this.sql(
      "INSERT INTO early_access (email) VALUES ($1) ON CONFLICT (lower(email)) DO NOTHING",
      [email],
    );
  }

  async saveContact(c: ContactFields): Promise<void> {
    await this.sql(
      `INSERT INTO contact_messages (kind, message, name, email, organization)
       VALUES ($1, $2, $3, $4, $5)`,
      [c.kind, c.message, c.name, c.email, c.organization],
    );
  }

  async countVisit(palette: Palette, source: string | null): Promise<void> {
    await this.sql(
      `INSERT INTO visits (day, palette, utm_source, count) VALUES (current_date, $1, $2, 1)
       ON CONFLICT (day, palette, utm_source) DO UPDATE SET count = visits.count + 1`,
      [palette, source ?? ""],
    );
  }

  /** A new visitor assigned a planned price. */
  async countOfferVisit(offer: Offer): Promise<void> {
    await this.sql(
      `INSERT INTO offer_visits (day, offer, count) VALUES (current_date, $1, 1)
       ON CONFLICT (day, offer) DO UPDATE SET count = offer_visits.count + 1`,
      [offer],
    );
  }

  async countClick(target: ClickTarget, review: boolean): Promise<void> {
    await this.sql(
      `INSERT INTO clicks (day, target, review, count) VALUES (current_date, $1, $2, 1)
       ON CONFLICT (day, target, review) DO UPDATE SET count = clicks.count + 1`,
      [target, review],
    );
  }

  /** What counts against a cap (see CapKind). */
  async recent(kind: CapKind): Promise<number> {
    const query = {
      survey:
        "SELECT count(*)::int AS n FROM survey_responses WHERE created_at > now() - interval '1 hour'",
      contact:
        "SELECT count(*)::int AS n FROM contact_messages WHERE created_at > now() - interval '1 hour'",
      early_access: "SELECT count(*)::int AS n FROM early_access WHERE created_on = current_date",
      click: "SELECT coalesce(sum(count), 0)::int AS n FROM clicks WHERE day = current_date",
    }[kind];
    const [row] = await this.sql(query);
    return num(row?.n);
  }

  async results(includeOverrides = false): Promise<Results> {
    const where = includeOverrides ? "TRUE" : "NOT theme_override";
    const q = (sql: string) => this.sql(sql);
    const [
      total,
      overrides,
      q1,
      q2,
      q3,
      q4,
      visits,
      byPalette,
      visitsBySource,
      bySource,
      ea,
      worst,
      placements,
      offerVisits,
      clicks,
      reviewClicks,
    ] = await Promise.all([
      q(`SELECT count(*)::int AS n FROM survey_responses WHERE ${where}`),
      q("SELECT count(*)::int AS n FROM survey_responses WHERE theme_override"),
      q(
        `SELECT unnest(q1) AS v, count(*)::int AS n FROM survey_responses WHERE ${where} GROUP BY v`,
      ),
      q(
        `SELECT unnest(q2) AS v, count(*)::int AS n FROM survey_responses WHERE ${where} GROUP BY v`,
      ),
      q(`SELECT q3 AS v, count(*)::int AS n FROM survey_responses WHERE ${where} GROUP BY v`),
      q(`SELECT q4 AS v, count(*)::int AS n FROM survey_responses WHERE ${where} GROUP BY v`),
      q("SELECT palette AS v, sum(count)::int AS n FROM visits GROUP BY palette"),
      q(
        `SELECT palette AS v, count(*)::int AS n FROM survey_responses WHERE ${where} GROUP BY palette`,
      ),
      q("SELECT utm_source AS v, sum(count)::int AS n FROM visits GROUP BY utm_source"),
      q(
        `SELECT coalesce(utm_source, '') AS v, count(*)::int AS n FROM survey_responses
           WHERE ${where} GROUP BY v`,
      ),
      q("SELECT count(*)::int AS n FROM early_access"),
      q(
        `SELECT created_at, worst FROM survey_responses WHERE worst IS NOT NULL AND ${where}
           ORDER BY created_at DESC LIMIT 200`,
      ),
      q(
        `SELECT coalesce(placement, '') AS v, count(*)::int AS n FROM survey_responses
           WHERE ${where} GROUP BY v`,
      ),
      q("SELECT offer AS v, sum(count)::int AS n FROM offer_visits GROUP BY offer"),
      q(
        `SELECT target AS v, sum(count)::int AS n FROM clicks
           WHERE ${includeOverrides ? "TRUE" : "NOT review"} GROUP BY target`,
      ),
      q("SELECT coalesce(sum(count), 0)::int AS n FROM clicks WHERE review"),
    ]);
    const visitCounts = counts(visits);
    const responseCounts = counts(byPalette);
    const sourceVisits = counts(visitsBySource);
    const sourceResponses = counts(bySource);
    const sources = [...new Set([...Object.keys(sourceVisits), ...Object.keys(sourceResponses)])];
    const offerVisitCounts = counts(offerVisits);
    const clickCounts = counts(clicks);
    return {
      responses: num(total[0]?.n),
      overridesExcluded: includeOverrides ? 0 : num(overrides[0]?.n),
      questions: { q1: counts(q1), q2: counts(q2), q3: counts(q3), q4: counts(q4) },
      placements: counts(placements),
      palettes: PALETTES.map((p) => ({
        key: p,
        visits: visitCounts[p] ?? 0,
        responses: responseCounts[p] ?? 0,
      })),
      channels: sources
        .map((s) => ({ key: s, visits: sourceVisits[s] ?? 0, responses: sourceResponses[s] ?? 0 }))
        .sort(
          (a, b) => b.visits - a.visits || b.responses - a.responses || a.key.localeCompare(b.key),
        ),
      earlyAccess: num(ea[0]?.n),
      worst: worst.map((r) => ({
        createdAt: new Date(String(r.created_at)),
        text: String(r.worst),
      })),
      visits: Object.values(visitCounts).reduce((a, b) => a + b, 0),
      offers: OFFERS.values.map((o) => ({
        key: o,
        visits: offerVisitCounts[o] ?? 0,
        clicks: clickCounts[offerTarget(o)] ?? 0,
      })),
      reminderClicks: clickCounts.reminder ?? 0,
      reviewClicksExcluded: includeOverrides ? 0 : num(reviewClicks[0]?.n),
    };
  }

  /** "Talk to us" messages, newest first. */
  async contacts(): Promise<ContactMessage[]> {
    const rows = await this.sql(
      `SELECT id, created_at, kind, message, name, email, organization
       FROM contact_messages ORDER BY created_at DESC, id`,
    );
    return rows.map((r) => ({
      id: String(r.id),
      createdAt: new Date(String(r.created_at)),
      kind: r.kind as Contact["kind"],
      message: String(r.message),
      name: String(r.name),
      email: String(r.email),
      organization: r.organization === null ? null : String(r.organization),
    }));
  }

  async deleteContact(id: string): Promise<number> {
    if (!UUID.test(id)) return 0;
    return (await this.sql("DELETE FROM contact_messages WHERE id = $1 RETURNING id", [id])).length;
  }

  /** A deletion request: every message and early-access entry with this email. */
  async deleteByEmail(email: string): Promise<{ contacts: number; earlyAccess: number }> {
    const e = email.trim();
    if (!e) return { contacts: 0, earlyAccess: 0 };
    const contacts = await this.sql(
      "DELETE FROM contact_messages WHERE lower(email) = lower($1) RETURNING id",
      [e],
    );
    const early = await this.sql(
      "DELETE FROM early_access WHERE lower(email) = lower($1) RETURNING id",
      [e],
    );
    return { contacts: contacts.length, earlyAccess: early.length };
  }

  /** Deletes messages and early-access emails older than the retention period. */
  async purgeExpired(): Promise<{ contacts: number; earlyAccess: number }> {
    const contacts = await this.sql(
      `DELETE FROM contact_messages
       WHERE created_at < now() - interval '${RETENTION_MONTHS} months' RETURNING id`,
    );
    const early = await this.sql(
      `DELETE FROM early_access
       WHERE created_on < current_date - interval '${RETENTION_MONTHS} months' RETURNING id`,
    );
    return { contacts: contacts.length, earlyAccess: early.length };
  }
}

// --------------------------------------------------------------------- which database

type Holder = { __noticewiseStore?: Promise<PgStore | null> };
const holder = globalThis as Holder;

export function localDatabaseAllowed(env: NodeJS.ProcessEnv = process.env): boolean {
  return env.NODE_ENV !== "production" || env.LANDING_LOCAL_DB === "1";
}

/** An in-memory Postgres with the migrations applied (tests and local work). */
export async function localStore(): Promise<PgStore> {
  const { PGlite } = await import(
    /* webpackIgnore: true */ /* turbopackIgnore: true */ "@electric-sql/pglite"
  );
  const db = new PGlite();
  const sql: Sql = async (text, params) => (await db.query<Row>(text, params)).rows;
  await migrate(sql);
  return new PgStore(sql);
}

async function createStore(): Promise<PgStore | null> {
  const url = process.env.DATABASE_URL;
  if (url) {
    const { neon } = await import("@neondatabase/serverless");
    const query = neon(url);
    return new PgStore(async (text, params) => (await query.query(text, params ?? [])) as Row[]);
  }
  if (localDatabaseAllowed()) {
    console.warn("noticewise: DATABASE_URL is not set; using an in-memory database.");
    return localStore();
  }
  return null;
}

/** The shared store; null in production without DATABASE_URL (forms then answer 503). */
export function getStore(): Promise<PgStore | null> {
  holder.__noticewiseStore ??= createStore().catch((error: unknown) => {
    holder.__noticewiseStore = undefined;
    throw error;
  });
  return holder.__noticewiseStore;
}

export function setStore(store: PgStore | null | undefined): void {
  holder.__noticewiseStore = store === undefined ? undefined : Promise.resolve(store);
}
