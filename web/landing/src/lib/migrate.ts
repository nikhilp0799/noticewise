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

export async function migrate(sql: Sql): Promise<string[]> {
  await sql(
    "CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())",
  );
  const done = new Set(
    (await sql("SELECT name FROM schema_migrations")).map((r) => String(r.name)),
  );
  // Paths spelled out in full so the bundler traces db/migrations only.
  const files = (await readdir(path.join(process.cwd(), "db", "migrations")))
    .filter((f) => f.endsWith(".sql"))
    .sort();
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
