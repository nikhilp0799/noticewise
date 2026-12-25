/**
 * Creates or updates the tables in the Neon database at DATABASE_URL_UNPOOLED (the direct
 * connection Neon recommends for migrations), or else DATABASE_URL.
 *
 *   DATABASE_URL_UNPOOLED='postgresql://...' npm run db:migrate
 */
import { neon } from "@neondatabase/serverless";

import { databaseUrl, hostOf, migrate } from "../src/lib/migrate";
import type { Row } from "../src/lib/store";

async function main() {
  const db = databaseUrl(process.env);
  if (!db) {
    console.error(
      "Set DATABASE_URL_UNPOOLED (or DATABASE_URL) to your Neon connection string first.",
    );
    process.exit(1);
  }
  console.log(`migrating the database at ${db.name} (${hostOf(db.url)})`);
  const query = neon(db.url);
  const applied = await migrate(
    async (text, params) => (await query.query(text, params ?? [])) as Row[],
  );
  console.log(applied.length ? `applied: ${applied.join(", ")}` : "already up to date");
}

void main();
