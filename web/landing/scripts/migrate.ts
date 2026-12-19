/**
 * Creates or updates the tables in the database at DATABASE_URL (Neon).
 *
 *   DATABASE_URL='postgresql://...' npm run db:migrate
 */
import { neon } from "@neondatabase/serverless";

import { migrate } from "../src/lib/migrate";
import type { Row } from "../src/lib/store";

async function main() {
  const url = process.env.DATABASE_URL;
  if (!url) {
    console.error("Set DATABASE_URL to your Neon connection string first.");
    process.exit(1);
  }
  const query = neon(url);
  const applied = await migrate(
    async (text, params) => (await query.query(text, params ?? [])) as Row[],
  );
  console.log(applied.length ? `applied: ${applied.join(", ")}` : "already up to date");
}

void main();
