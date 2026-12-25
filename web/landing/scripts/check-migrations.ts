/**
 * Build gate: stops a build whose database lacks a migration the code needs. Run by
 * `npm run build` (so by every Vercel deploy) and on its own as `npm run db:check`. It only
 * reads the database. See migrationGate in src/lib/migrate.ts.
 *
 *   DATABASE_URL_UNPOOLED='postgresql://...' npm run db:check   (or DATABASE_URL)
 */
import { neon } from "@neondatabase/serverless";

import { databaseUrl, hostOf, migrationGate } from "../src/lib/migrate";
import type { Row } from "../src/lib/store";

async function main() {
  const { code, message } = await migrationGate(
    {
      DATABASE_URL: process.env.DATABASE_URL,
      DATABASE_URL_UNPOOLED: process.env.DATABASE_URL_UNPOOLED,
      VERCEL_ENV: process.env.VERCEL_ENV,
    },
    (url) => {
      const query = neon(url);
      return async (text, params) => (await query.query(text, params ?? [])) as Row[];
    },
  );
  (code === 0 ? console.log : console.error)(message);
  process.exit(code);
}

main().catch((error: unknown) => {
  // Fail closed: if the database can't be read, nothing shows the code would work there.
  // Says which variable and host it tried, never the password.
  const db = databaseUrl(process.env);
  const where = db ? ` at ${db.name} (${hostOf(db.url)})` : "";
  console.error(`db:check: could not read the database${where}: ${(error as Error).message}`);
  process.exit(1);
});
