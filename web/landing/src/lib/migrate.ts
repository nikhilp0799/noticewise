/** Applies db/migrations/*.sql in name order, once each, recorded in schema_migrations. */
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";

import type { Sql } from "./store";

/** Splits a migration into statements (our migrations hold no functions or quoted ";"). */
export function statements(sql: string): string[] {
  return sql
    .split("\n")
    .filter((line) => !line.trim().startsWith("--"))
    .join("\n")
    .split(/;\s*(?:\n|$)/)
    .map((s) => s.trim())
    .filter(Boolean);
}

/** The migration files the code expects, in the order they apply. */
export async function migrationFiles(): Promise<string[]> {
  // Paths spelled out in full so the bundler traces db/migrations only.
  return (await readdir(path.join(process.cwd(), "db", "migrations")))
    .filter((f) => f.endsWith(".sql"))
    .sort();
}

/**
 * The migrations this code expects that the database has not had yet. Read-only: unlike
 * `migrate`, it creates nothing, so a build can run it against production safely.
 */
export async function pendingMigrations(sql: Sql): Promise<string[]> {
  const [row] = await sql("SELECT to_regclass('public.schema_migrations') IS NOT NULL AS present");
  const done = new Set(
    row?.present
      ? (await sql("SELECT name FROM schema_migrations")).map((r) => String(r.name))
      : [],
  );
  return (await migrationFiles()).filter((f) => !done.has(f));
}

export type DatabaseEnv = {
  DATABASE_URL?: string;
  DATABASE_URL_UNPOOLED?: string;
  VERCEL_ENV?: string;
};

/**
 * The connection string the scripts use: Neon's direct (unpooled) one when it is set, as
 * Neon recommends for migrations, else the pooled one. Both work with the HTTP driver.
 */
export function databaseUrl(
  env: Readonly<Record<string, string | undefined>>,
): { name: string; url: string } | null {
  if (env.DATABASE_URL_UNPOOLED)
    return { name: "DATABASE_URL_UNPOOLED", url: env.DATABASE_URL_UNPOOLED };
  if (env.DATABASE_URL) return { name: "DATABASE_URL", url: env.DATABASE_URL };
  return null;
}

/** The host only, for logs: never the user or password. */
export function hostOf(url: string): string {
  try {
    return new URL(url).host || "an unreadable address";
  } catch {
    return "an unreadable address";
  }
}

/**
 * The build gate (`npm run db:check`, run by `npm run build`). A production build fails
 * while its database lacks a migration the code needs, so a deploy can never go live
 * expecting columns that don't exist yet; the deploy already live keeps serving. Builds
 * without a database (previews, CI, local) have nothing to check, except a production
 * build, which must have one. A database that can't be read fails too (thrown, and
 * reported by the script). Returns the exit code and what to print.
 */
export async function migrationGate(
  env: DatabaseEnv,
  connect: (url: string) => Sql,
): Promise<{ code: 0 | 1; message: string }> {
  const db = databaseUrl(env);
  if (!db) {
    if (env.VERCEL_ENV === "production") {
      return {
        code: 1,
        message:
          "db:check: this is a production build but neither DATABASE_URL nor DATABASE_URL_UNPOOLED is set, so no form could save. Connect the Neon database to Production (README, Set up the database).",
      };
    }
    return { code: 0, message: "db:check: no database in this build; nothing to check." };
  }
  const where = `${db.name} (${hostOf(db.url)})`;
  const pending = await pendingMigrations(connect(db.url));
  if (pending.length > 0) {
    return {
      code: 1,
      message: [
        `db:check: read the database at ${where}: it is missing ${pending.length} migration(s) this code needs: ${pending.join(", ")}.`,
        "This build is stopped so it can't go live; the deploy already live keeps serving.",
        "Apply them, then deploy again:",
        "  cd web/landing && DATABASE_URL_UNPOOLED='<Neon direct connection string>' npm run db:migrate",
      ].join("\n"),
    };
  }
  return {
    code: 0,
    message: `db:check: read the database at ${where}: it has every migration this code needs.`,
  };
}

export async function migrate(sql: Sql): Promise<string[]> {
  await sql(
    "CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())",
  );
  const done = new Set(
    (await sql("SELECT name FROM schema_migrations")).map((r) => String(r.name)),
  );
  const files = await migrationFiles();
  const applied: string[] = [];
  for (const file of files) {
    if (done.has(file)) continue;
    for (const statement of statements(
      await readFile(path.join(process.cwd(), "db", "migrations", file), "utf8"),
    )) {
      await sql(statement);
    }
    await sql("INSERT INTO schema_migrations (name) VALUES ($1)", [file]);
    applied.push(file);
  }
  return applied;
}
