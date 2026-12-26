# noticewise landing page

The public page for noticewise while it is in development. It explains the idea with a
sample letter, runs a short survey and a "Talk to us" form, A/B tests three colour
palettes, and tests two planned prices with an honest fake door (nothing can be bought). The plan and the measured results are in
[docs/plans/landing_page.md](../../docs/plans/landing_page.md).

Next.js 16 (App Router), strict TypeScript, Tailwind 4. Postgres on Neon in production;
an in-memory Postgres (PGlite) locally and in tests.

## Run it locally

Node 24 or later (`.nvmrc`).

```bash
cd web/landing
npm ci
npm run dev                 # http://localhost:3000, with an in-memory database
```

Without `DATABASE_URL`, development uses an in-memory database that is emptied on every
restart, so you can try the forms freely. To see the results page locally, set a password
first:

```bash
ADMIN_SECRET=local-admin-secret-123 npm run dev
# then open http://localhost:3000/admin/results (any user name, that password)
```

Preview a palette with `?theme=periwinkle_sand`, `?theme=harbor_sage` or
`?theme=slate_teal`, and a planned price with `?offer=case_pass` or `?offer=pack_3` (both
together work too). Reviews like these are not counted as visits and do not change your
assigned palette or price. Any survey you send, or button you press, while reviewing is
tagged and left out of the comparisons.

### Checks

```bash
npm run check     # what CI runs: lint, format, types, licences, unit tests, build, end-to-end
```

| Step                                                                        | Command                |
| --------------------------------------------------------------------------- | ---------------------- |
| Lint (ESLint with Next.js, TypeScript and strict jsx-a11y rules)            | `npm run lint`         |
| Format (Prettier)                                                           | `npm run format:check` |
| Types (`tsc --noEmit`, strict)                                              | `npm run typecheck`    |
| Licences (no GPL or AGPL in the lock)                                       | `npm run licences`     |
| Unit tests with the 80 % coverage gate (Vitest)                             | `npm test`             |
| Production build                                                            | `npm run build`        |
| End-to-end tests and axe accessibility checks in Google Chrome (Playwright) | `npm run test:e2e`     |

The end-to-end tests start the production build themselves, using installed Google Chrome.
From the repository root, `make landing-check` runs `npm run check`.

### Screenshots and Lighthouse

These run against a production build:

```bash
npm run build
LANDING_LOCAL_DB=1 npm start       # terminal 1
npm run screenshots                # terminal 2: screenshots/<palette>-<desktop|mobile>.png
npm run lighthouse                 # terminal 2: scores table, reports in lighthouse/
```

## Set up the database (Neon, free tier)

1. In your Vercel project, open **Storage → Create Database → Neon** (Marketplace) and
   choose the free plan. Connect it to the project for **Production** only. This sets
   `DATABASE_URL` and a few other `PG*` variables.
   - Without a database, preview deployments cannot save answers: the forms tell people
     to try again later, and nothing is written. This keeps test traffic out of your
     results. If you want previews to save, enable Neon's preview branches instead.
2. Create the tables once, from your machine. Copy the value of `DATABASE_URL_UNPOOLED`
   (Vercel, Settings → Environment Variables, or the direct connection string in the
   Neon dashboard; Neon recommends it for migrations), then run:

   ```bash
   cd web/landing
   DATABASE_URL_UNPOOLED='postgresql://…' npm run db:migrate
   ```

   It prints the host it migrated and what it applied. Running it again is safe: it
   prints `already up to date`. The scripts also accept the pooled `DATABASE_URL`.

3. **When a change adds a migration, run step 2 again before deploying it.** Migrations
   only add, so the deploy already live keeps working once they are applied:
   - `002_survey_placement.sql` (2026-12-24) adds a nullable `placement` column to
     `survey_responses`;
   - `003_offer_test.sql` (2026-12-25) adds the `offer_visits` and `clicks` count tables.
   - **The build enforces this.** `npm run build` starts with `npm run db:check`, which
     only reads the database. A production build whose database lacks a migration stops
     with the command to run, so it never goes live; the previous deploy keeps serving. A
     production build with neither variable set, or one that can't read the database,
     also stops; the log names the variable and host it read, never the password.
     Previews, CI and local builds have no database and skip the check.
   - To see what a database is missing without building:
     `DATABASE_URL_UNPOOLED='postgresql://…' npm run db:check`.

The tables are `survey_responses`, `early_access`, `contact_messages`, `visits`,
`offer_visits` and `clicks`, plus `schema_migrations`. Nothing links them to each other.
The last three hold daily counts only. None of them has a column for an
IP address, user agent or device id, and a test fails if one is added.

## Environment variables

| Name           | Where                                    | What                                                                              |
| -------------- | ---------------------------------------- | --------------------------------------------------------------------------------- |
| `DATABASE_URL` | Production (set by the Neon integration) | Postgres connection string                                                        |
| `ADMIN_SECRET` | Production                               | Password for `/admin/results`, at least 16 characters (`openssl rand -base64 24`) |
| `CRON_SECRET`  | Production                               | Vercel Cron sends it to `/api/cron/purge` (`openssl rand -base64 24`)             |

[`.env.example`](.env.example) lists them for local work. Never commit a `.env.local`.

## Deploy to Vercel

1. **Add New → Project** and import the GitHub repository.
2. Set **Root Directory** to `web/landing`. Vercel detects Next.js; leave the build
   settings at their defaults. Under **Settings → Build and Deployment**, choose Node.js
   24.x.
3. Add the database (above) and the environment variables.
4. Under **Analytics**, enable **Web Analytics**. It is cookie-free, and the page only adds
   its script when built on Vercel.
5. Deploy. The daily retention job in [`vercel.json`](vercel.json) is registered on
   production deployments; the Hobby plan allows one run a day.
6. Check the deployment:
   - the page loads, and a private window gets a palette;
   - `/?theme=slate_teal` shows that palette;
   - a survey you send appears on `/admin/results` under _Include them_, since it was
     sent under `?theme=`;
   - so do your presses of _Remind me_ (open the X-ray's "By when" note) and _Choose …_
     in Pricing, in the _Planned price and Remind me_ table;
   - `/admin/results` asks for the password.
   - the link preview: paste the URL into LinkedIn's Post Inspector or a draft post on X.
     It should show the 1200 x 630 picture from `src/app/opengraph-image.tsx`, built
     once at deploy time, and `og:image` should point at your domain.

## Links for each channel

Every channel gets its own `utm_source`, so the results page can compare them. Replace
the domain with yours:

| Channel               | Link                                                                                  |
| --------------------- | ------------------------------------------------------------------------------------- |
| LinkedIn              | `https://YOUR-DOMAIN/?utm_source=linkedin&utm_medium=social&utm_campaign=launch`      |
| Reddit                | `https://YOUR-DOMAIN/?utm_source=reddit&utm_medium=social&utm_campaign=launch`        |
| Flyers (as a QR code) | `https://YOUR-DOMAIN/?utm_source=flyer&utm_medium=print&utm_campaign=launch`          |
| Northeastern groups   | `https://YOUR-DOMAIN/?utm_source=neu_groups&utm_medium=community&utm_campaign=launch` |

Tags are lower-cased, and spaces become underscores. A tag with characters outside
`a-z 0-9 . _ -` is dropped.

## Results, replies and deletion

`/admin/results` shows:

- counts for every answer;
- visits, responses and conversion per palette and per channel, with 95 % intervals;
- where each response was sent from: the survey card in the hero or the survey section
  near the bottom (rows sent before 2026-12-24 show as not recorded);
- the planned-price test: for each price, the visitors shown it, the clicks on _Choose_
  and the click rate with a 95 % interval; and the clicks on _Remind me_ against every
  counted visit;
- the redacted one-sentence answers;
- the "Talk to us" messages, newest first, each with its sender type.

Emails appear only in the messages list, so you can reply. Early-access emails are counted
but never shown.

- **Deletion requests** arrive through "Talk to us". Messages that mention deleting are
  flagged. Use _Delete everything for an email_ at the bottom of the page. Survey answers
  hold no email, so there is nothing else to delete.
- **Retention:** messages and early-access emails are deleted 12 months after they
  arrive, by the daily cron job and again whenever the results page loads.
- **When early access opens**, export the emails, write to everyone once, then delete
  them all, as the privacy notice promises. Run these in the Neon SQL editor:

  ```sql
  SELECT email FROM early_access ORDER BY created_on;   -- export
  DELETE FROM early_access;                             -- then delete
  ```

## What is never stored

- IP addresses, user agents, referrers, or visitor or device ids.
- The rate limiter keeps a keyed hash of the sender's address, in one server instance's
  memory, for 10 minutes. The key is random and never leaves that memory.
- Vercel, as the host, sees IP addresses in order to deliver the page, and the footer says
  so.
- Two cookies: `nw_palette` holds the palette name and `nw_offer` the planned price
  shown, each for 90 days.
- A press of _Remind me_ or _Choose_ adds one to that button's count for the day, and
  nothing else. An early-access email given under either is stored on its own, like the
  survey's.
