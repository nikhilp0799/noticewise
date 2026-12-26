# Landing page (demand test): plan

**Status: built (2026-12-17).** Plan reviewed and amended the same day: see "Decisions
on review". Results, measured on a local production build, are at the end. It is not
deployed yet; you deploy it (web/landing/README.md).

The page is a demand test. It explains what noticewise is meant to do, says plainly that it
is in development, and runs a short survey. It also A/B tests three colour palettes. It
lives in `web/landing/` (Next.js App Router, strict TypeScript, Tailwind) and has its own
lint, typecheck, tests and CI job. You deploy it to Vercel yourself.

## Decisions on review (2026-12-17)

- **No contact email anywhere on the page.** Instead there is a second form, "Talk to us",
  separate from the survey:
  - **Fields:** who you are (investor, partner organization, benefits navigator or legal
    aid, press, potential user, other), a first question or message (required), name
    (required), email (required), and organization or link (optional).
  - **A consent line:** the details are used only to reply, and you can ask for deletion
    through the same form.
  - **Storage:** messages go in their own table, `contact_messages`, with nothing linking
    them to survey answers or early-access emails. They get the same spam protection, and
    no IP is stored.
  - **Retention:** messages are deleted 12 months after they arrive, and the notice says
    so.
  - **Where it appears:** in the navigation, in the footer, and as one line near the
    bottom of the page: "Investor, partner or organization helping people with
    paperwork? Talk to us." It is a disclosure that opens the form, from any of those
    links or when the page is opened at `#talk-to-us`.
  - **On /admin/results:** listed newest first, each with its sender type. Emails stay
    off the summary.
- **Deletion requests** go through "Talk to us", not an email address. On the results page,
  messages that mention deleting are flagged, and *Delete everything for an email*
  removes that address's messages and early-access entry.
- **Survey:** unchanged, including the optional early-access email. It is deleted when
  early access opens, or 12 months after it was given, whichever comes first.
- **Questions 1 and 4 below were not answered.** "Everything else stays as planned", so
  the plan's defaults were built:
  - **Question 1:** option (a). The copy follows the README architecture: no "nothing
    leaves your phone", no "works offline", and an explicit note that the photo goes to
    our servers. All the wording is in `web/landing/src/content/copy.ts`, so a change is
    one file.
  - **Question 4:** the footer is worded for product research. Whether an IRB review is
    needed is now an open follow-up.
- **Headline (2026-12-21):** "Understand any letter. Catch mistakes before you send a
  form." It replaces the draft line "Fill forms without mistakes" proposed under
  question 1 below, and the page description and link preview use the same words.
- **Link preview (2026-12-21):** a 1200 x 630 Open Graph image with the headline and a
  glimpse of the Letter X-ray: the sample letter cut off at the edge, three numbered
  highlights (1, 3 and 6, the numbers they have on the page) and the notes for 3 and 6.
  - It uses the default palette, since crawlers get no assignment, and only colour
    pairs the contrast test already checks.
  - It is marked *In development* and *Sample letter*, as the page is.
  - X (Twitter) gets the same picture through twitter-image.tsx, with the
    summary_large_image card.
  - next/og renders it once at build time. It needs WOFF, and the page font ships only
    WOFF2, so the static @fontsource/atkinson-hyperlegible-next 5.3.1 (OFL, 0.7 MB) was
    added for it.
  - metadataBase comes from Vercel's own variables (production domain, then branch or
    deployment URL), so the image URLs are absolute with no new env var.
- **The npm install** went ahead on "build it". It came to 696 MB of `node_modules`, more
  than the 300 to 400 MB estimated below.

## Open questions (as first asked; see the decisions above)

1. **"Nothing leaves your phone" is not the current design.**
   - **The README says otherwise.** The architecture sends the photo from the phone (a PWA)
     to a FastAPI gateway and queued worker pools. Design principles say models run
     "locally or on hardware we control, so nothing is sent to an outside AI service".
     Step 9 serves the models with vLLM on NVIDIA GPUs.
   - **What that means for the page.** Documents do leave the phone in that design. The
     headline, the privacy section's "on-device by design" and "works offline" would all
     describe a different product.
   - **The options:**
     - **(a) Recommended:** keep the page true to the README. Headline along the lines of
       "Understand any letter. Fill forms without mistakes. Your letters never go to an
       outside AI company." Privacy covers no ads, never sold, not kept by default, and
       processed on hardware we run. Drop "works offline".
     - **(b)** Change the product to on-device. That rewrites Steps 9 to 13, since an
       on-device vision model on a low-end phone is a large open problem. That is your
       call, and it needs a README change first.
     - **(c)** Keep the claim, labelled as a goal. I advise against it: a headline reads as
       a promise, whatever the small print says.
   - **A related overclaim.** "Fill any form" promises more than Step 6 plans, which is a
     draft or pre-filled form that the person sends. Option (a) words the headline to
     match.
2. **A contact address and how long emails are kept.** The survey privacy notice needs
   both: an address for questions and deletion requests, and a retention period. My
   proposal is to delete early-access emails when early access opens, or after 12 months,
   whichever comes first. I won't use your personal address without asking.
3. **A dependency install of about 300 to 400 MB.** `npm install` for Next.js, Tailwind,
   Vitest, Playwright and Lighthouse. Playwright's Chromium is already cached on this Mac
   (`chromium-1228`), so no browser download is needed. CLAUDE.md holds large downloads for
   your go, so I'm asking. No model runs.
4. **Will the survey results be published?** If they go into a paper or thesis, recruiting
   through Northeastern groups may need IRB review first. Product research alone usually
   doesn't. The answer changes only the footer wording and whether a consent line comes
   before Q1.

## Decisions I propose (say if you want any changed)

### Palettes and the A/B test

- **Design tokens.** Each palette is a set of tokens in one TypeScript file,
  `src/theme/palettes.ts`. Background, surface, text, muted text, brand, brand-strong, accent,
  focus ring, highlight colours and on-brand text are rendered as CSS variables under
  `[data-palette=...]`. Tailwind reads the variables, so components never name a palette. The
  contrast test reads the same file, so the CSS and the test cannot drift apart.
- **The brand colours fail AA as text, so they get tuned shades.** Measured contrast against
  white (AA needs 4.5:1 for body text):
  - Periwinkle #6C7BD9: 3.84. A button with white text needs a darker periwinkle.
  - Soft Teal #6FB7AE: 2.32. Warm Sage #A8B79E: 2.11. Warm Sand #E9DCC3: 1.36. These are
    background and accent colours only, always with dark text on them.
  - Harbor Navy #1F3A5F (11.48) and Crisp Slate #3E4C59 (8.81) pass as they are.

  Each palette keeps its given hues for large areas and adds a darker "strong" shade wherever
  text sits on the colour. The final values and their measured ratios go into the plan's
  results section.
- **The contrast test.** It lists every text and background pair each palette actually uses,
  including:
  - body, muted and link text;
  - button text on the brand colour;
  - chip text, selected and unselected;
  - text on the X-ray highlight colours;
  - error text;
  - the focus ring against its background, which needs 3:1 (WCAG 1.4.11).

  Every pair must meet AA in every palette. A component may not use a pair that is missing
  from the list: the pairs are typed, and a lint rule bans raw colours.
- **How visitors are assigned.**
  - Middleware assigns a palette on a visitor's first request and stores it in one
    first-party cookie, `nw_palette` (the palette name only, kept 90 days, `SameSite=Lax`).
    Doing it server side means the first paint is already in the right palette, with no
    flash.
  - This is the only cookie the page sets. The footer says what it is for.
  - The middleware rewrites the request to one of three statically prerendered variants, so
    the page stays static and fast.
- **`?theme=<name>` overrides the palette for review.**
  - It shows the named palette but does not change the stored assignment and is not counted
    as a visit.
  - A survey sent under an override is stored with `theme_override = true` and left out of
    the per-palette comparison by default, so your own reviews don't skew the test.
  - An unknown name falls back to the assigned palette.
- **Measuring conversion per palette.** A conversion rate needs visit counts as well as
  responses.
  - Vercel Web Analytics custom events need a paid plan (check when you sign up), so the
    middleware counts visits itself.
  - It adds one to a counter row (day, palette, utm source) when it first assigns a palette.
    It does this after the response is sent, so the page isn't slowed.
  - The count has no visitor id. Obvious bots are skipped by their user agent, which is
    checked in memory and never stored.

### The page

- **Sections 1 to 9 as in your brief.**
  - **Hero:** the one-tap poll chips scroll to the survey and open it with that answer ticked
    in Q1.
  - **The in-development notice** is a plain line under the hero and is repeated in the FAQ.
    There are no testimonials, user numbers or "trusted by" logos.
  - **How it works, step 2:** "Ask in your language: English and Spanish first", since
    Step 4 covers those two.
- **Letter X-ray.**
  - **The sample letter** is built from our Westmark renewal letter (`layout_a_letter`) with
    sample values. It is labelled "Sample letter, made up for this page. The State of
    Westmark doesn't exist."
  - **Three added sentences.** The real template lacks some of the traps your brief names.
    The sample adds:
    - "respond within 30 days from the date of this notice";
    - "if we do not hear from you by [date], we will assume the information on page 2 is
      still correct";
    - "complete and return the enclosed Form HC-210", with no form shown.

    The template files are not touched (they are DVC dependencies). The sample is a static
    copy in `src/content/sample-letter.ts`.
  - **A trap the template already has.** Items must be *postmarked* by one date, but a
    hearing request must be *received* by another. That becomes a card too.
  - **How it works.**
    - A "Show what matters" toggle reveals the highlights; the button has a pressed state.
      Each highlight is a `<mark>` linked to its card.
    - On a phone, the cards stack under the letter. On a desktop, they sit beside it, joined
      by a connector line.
    - Keyboard: Tab moves through the highlights in reading order; Enter or Space opens a
      card; Escape closes it; focus returns to the highlight.
    - The motion is CSS transitions only. Under `prefers-reduced-motion` they are off and
      everything shows at once.
  - **Every card points at its exact sentence.** The cards and the letter are one data
    structure (sentence id → card), and a test checks that every card's sentence appears in
    the letter, word for word.
- **Pricing** is labelled "Planned pricing, not final. Tell us what feels fair in the survey
  below." It links to Q4.
- **FAQ.** Uses `<details>`, so it works without JavaScript. For free legal help it points to
  LawHelp.org, the directory of free legal aid programmes.
- **Font.** Atkinson Hyperlegible Next, self-hosted through `next/font` (made for
  low-vision readers and calm in tone), falling back to system-ui. One family, two weights.

### Survey

- **Questions as in your brief.** Answers are chips, which are checkboxes and radio buttons
  inside `<fieldset>`s with `<legend>`s, so screen readers read them as questions.
  - Q5, the free-text question, appears only once Q1 has an answer, and its value is cleared
    if Q1 is emptied.
  - Q6, the email, is optional.
  - Only Q3 and Q4 are required. Errors are announced through a live region, and focus moves
    to the first one.
- **One schema checks both sides.** The same zod schema validates in the browser and in the
  server route:
  - answers come from fixed value lists;
  - Q5 holds at most 280 characters;
  - the email is checked for format;
  - the UTM values are lower-cased, limited to 64 characters of `[a-z0-9._-]`, and dropped
    otherwise.
- **The free-text answer is redacted before it is stored.** It asks people to leave out
  names, case numbers and account numbers. Anything that still looks like an email, a phone
  number or a run of five or more digits is replaced with `[removed]`.
- **The email is stored on its own.** It goes to a separate table with no link to the
  answers, and its date is rounded to the day so the two can't be matched by time. The
  results page never shows it. How to export the emails for early access is a documented SQL
  query.

### Data, spam and privacy

- **Database.** Neon Postgres on the free tier, added through the Vercel Marketplace, which
  sets `DATABASE_URL`. The `@neondatabase/serverless` driver. Plain SQL migrations in
  `db/migrations/` and a `npm run db:migrate` script. No ORM.
  - `responses`:
    - fields: id, created_at, palette, theme_override, q1[], q2[], q3, q4, worst,
      utm_source, utm_medium, utm_campaign, schema_version;
    - not stored: IP address, user agent, referrer, visitor id.
  - `early_access`: email, created_on (date only).
  - `visits`: day, palette, utm_source, count.
- **Spam.**
  - A honeypot field, hidden from people and from screen readers.
  - A minimum fill time: a form opened less than 3 seconds before it was sent is refused.
  - Rate limiting in memory in each server instance: at most 5 sends per 10 minutes. It is
    keyed by an HMAC of the IP address made with a random key that exists only in that
    process's memory, so the IP is never written to the database, a log or a disk.
  - A global cap of 300 responses per hour, counted in the database.
  - **The honest limit:** an in-memory limit does not hold across Vercel instances. The
    global cap is the backstop. A refused request gets a plain message, never an error
    page.
- **The no-IP rule, tested.**
  - The route never reads `x-forwarded-for` or `user-agent` outside the rate limiter.
  - The rows it writes have exactly the allowed columns.
  - The migration has no column whose name looks like an IP, user agent or fingerprint.
  - Logs carry no request headers.
- **Analytics.** Vercel Web Analytics only, which is cookie-free. No Google Analytics, no
  ad pixels and no third-party scripts at all. The content security policy enforces this:
  scripts may come only from the site itself and Vercel's analytics path.
- **The footer privacy notice** says, in plain words:
  - what the survey stores, and what it doesn't;
  - the one cookie and what it is for;
  - that the hosting provider (Vercel) sees IP addresses in order to deliver the page, as
    every host does, but we don't store them;
  - how long emails are kept;
  - who to contact.
- **UTM capture.** `utm_source`, `utm_medium` and `utm_campaign` are read from the landing
  URL and kept in `sessionStorage` for that tab only, then sent with the survey. Your
  channels get ready-made links in the README, for example `?utm_source=linkedin`,
  `reddit`, `flyer` and `neu_groups`, with a medium for each.

### Admin results

- **Access.** `/admin/results` is protected by HTTP Basic auth in middleware. The password
  is `ADMIN_SECRET`, compared in constant time. The page is never cached (`no-store`) and
  never indexed (`noindex`), and it sets no cookie.
- **What it shows:**
  - counts for each answer of each question;
  - responses, visits and conversion per palette, with a 95 % interval so you don't read
    noise as a winner;
  - responses and visits per channel;
  - the redacted free-text answers on a second tab.

  Overrides are left out by default, with a toggle to include them. Emails never appear.

### Quality and checks

- **Performance.** Static pages and no client JavaScript outside the X-ray, the poll and the
  survey, which are client components. Self-hosted fonts and no images except SVG.
- **Lighthouse.** Measured locally on the production build (`next build && next start`),
  using the mobile and desktop presets, for each palette. The real numbers are reported,
  including any below 95. The deployed site is your measurement, since it sits on your
  Vercel account.
- **Checks.**
  - `npm run check` runs ESLint (with `jsx-a11y`), `tsc --noEmit` (strict, plus
    `noUncheckedIndexedAccess`), Vitest with an 80 % coverage gate (the same bar as the
    Python side), Playwright end-to-end tests with axe accessibility checks, and a licence
    check.
  - `make landing-check` in the root Makefile runs `npm run check`. Python's `make check`
    doesn't change.
- **Licence check.** Our own script reads every installed package's licence from the lock
  file and fails on GPL or AGPL, the same policy as `tests/test_licences.py`.
- **CI.** A separate workflow, `.github/workflows/landing.yml`. It runs on changes under
  `web/landing/`, using Node 24 (LTS) and `npm ci`, then runs the checks. One caveat: if you
  make it a required check, a path filter would leave pull requests that don't touch
  `web/landing/` waiting for a check that never runs. In that case, drop the filter.
- **Screenshots.** `npm run screenshots` uses Playwright to capture full-page shots of all
  three palettes at 1440 × 900 and 390 × 844. They are saved to `web/landing/screenshots/`,
  which is gitignored, so they stay local unless you choose to commit them.

## Tests

| What | How |
|---|---|
| Palette contrast | every listed pair, every palette, at AA (4.5:1 text, 3:1 large text and focus ring) |
| Palette assignment | a new visitor gets a palette and the cookie, the spread is roughly even over 3,000 draws, a returning visitor keeps theirs, a bad cookie is reassigned |
| Override | `?theme=` shows the named palette without changing the cookie or counting a visit; unknown names fall back; surveys are tagged `theme_override` |
| Survey validation | required questions, fixed value lists, 280-character cap, email format, honeypot, minimum fill time, rate limit, global cap |
| Branching | Q5 appears only with a Q1 answer and is cleared when Q1 is emptied; a hero chip opens the survey with Q1 ticked |
| UTM capture | read, normalised, kept for the session, sent with the survey; bad values dropped |
| No-IP rule | stored rows and the schema have no IP, user agent or fingerprint field; nothing from the headers reaches the database or logs |
| Free-text redaction | emails, phone numbers and long digit runs replaced |
| X-ray | every card's sentence is in the letter; keyboard path; reduced motion shows everything with no transition |
| Admin | 401 without the secret; counts, intervals and channels from a fixed set of rows; no email on the page |
| Accessibility | axe on the page in all three palettes, with no violations |

Database tests run against PGlite, an in-memory Postgres, using the real migration and the
real queries. Your Neon database is not needed for `npm run check`.

## Files (as built)

```
web/landing/
  package.json, package-lock.json, tsconfig.json, next.config.ts, eslint.config.mjs,
  vitest.config.mts, playwright.config.ts, postcss.config.mjs, .prettierrc.json,
  .prettierignore, .nvmrc, .env.example, .gitignore, vercel.json, README.md
  db/migrations/001_init.sql
  scripts/  migrate.ts, check-licences.ts, licence-policy.ts, screenshots.ts, lighthouse.mjs
  src/proxy.ts                     Next 16's name for middleware; calls lib/proxy-handler.ts
  src/app/  layout.tsx, globals.css, icon.svg, opengraph-image.tsx, twitter-image.tsx,
            p/[palette]/page.tsx,
            api/survey/route.ts, api/contact/route.ts, api/cron/purge/route.ts,
            admin/results/page.tsx, admin/results/actions.ts
  src/components/  Landing, Header, Logo, Icon, ui, Hero, Poll, SurveyBridge, Chip,
                   LetterXray, HowItWorks, Catches, Privacy, Pricing, Survey, form-parts,
                   motion, Faq, TalkToUs, Footer, OgCard, admin/ResultsView
  src/content/  copy.ts, questions.ts, sample-letter.ts
  src/theme/  palettes.ts, contrast.ts
  src/lib/  forms.ts, intake.ts, limits.ts, rate-limit.ts, redact.ts, utm.ts, assign.ts,
            bots.ts, admin-auth.ts, proxy-handler.ts, store.ts, migrate.ts, stats.ts, site.ts
  tests/unit/  setup.ts, db.ts, palettes, logic, store, routes, components, admin,
               layout, licences, og
  tests/e2e/  page.spec.ts, mobile.spec.ts
.github/workflows/landing.yml
Makefile                           landing-check target
docs/plans/landing_page.md         this plan, with the results below
docs/followups.md                  items 17 to 22
README.md                          one line under Step 1 pointing here
```

## Deferred (in docs/followups.md, items 17 to 22)

- **A Spanish version of the page.** Machine-written Spanish needs a native speaker's review
  first (item 11).
- **Lighthouse and axe on the deployed URL.** They need your Vercel deployment.
- **The final palette choice and pricing.** These wait for enough survey responses. The
  admin page's intervals show when the difference between palettes is clear.
- **Deleting the early-access emails** when early access opens.
- **Whether the survey needs IRB review** (question 4).
- **The X-ray's connector lines on desktop**, which were not built (see Results).

## Results (2026-12-17, local production build)

Measured with `next build` and `next start`, using the in-memory database, on the
development Mac. Nothing has been deployed; numbers from the deployed site are follow-up
item 18.

### Contrast (WCAG 2.2 AA), every listed pair in every palette

| Palette | Body text | Button text | Lowest text pair (needs 4.5) | Lowest UI pair (needs 3.0) | Button colour |
|---|---|---|---|---|---|
| periwinkle_sand | 14.90 | 6.68 | 5.68, link on the sand band | 3.12, outline on the sand band | #4452B8 |
| harbor_sage | 14.37 | 11.48 | 6.25, muted text on the grey highlight | 3.09, outline on the sage band | #1F3A5F (Harbor Navy, as given) |
| slate_teal | 14.18 | 6.29 | 5.42, link on the teal band | 3.06, outline on the teal band | #1F6B62 |

The given colours are kept as `brand` and `accent`: decorative areas, badges with dark
text, and the logo. Tailwind's own colours are switched off, so a component can only use
the tokens. Two unit tests back this up:
- no raw colour appears in the source;
- no non-text token is used as a text colour.

axe also checks the contrast the browser actually renders, in all three palettes (below).

### Lighthouse 13.9 (simulated throttling), local production build

| Palette | Preset | Performance | Accessibility | Best practices | SEO | LCP | TBT | CLS |
|---|---|---|---|---|---|---|---|---|
| periwinkle_sand | mobile | 100 | 100 | 100 | 100 | 0.9 s | 10 ms | 0 |
| periwinkle_sand | desktop | 100 | 100 | 100 | 100 | 0.3 s | 0 ms | 0 |
| harbor_sage | mobile | 100 | 100 | 100 | 100 | 0.9 s | 0 ms | 0 |
| harbor_sage | desktop | 100 | 100 | 100 | 100 | 0.2 s | 0 ms | 0 |
| slate_teal | mobile | 100 | 100 | 100 | 100 | 0.9 s | 0 ms | 0 |
| slate_teal | desktop | 100 | 100 | 100 | 100 | 0.2 s | 0 ms | 0 |

Best practices first scored 92, for three reasons:
- a missing favicon;
- zod 4 probing `new Function` once, which the content security policy blocks and Chrome
  reports; zod's `jitless` mode stops the probe;
- an unrecognised `interest-cohort` permissions-policy entry.

All three are fixed. On Vercel the page also loads the cookie-free analytics script, which
the local build leaves out, so the deployed scores may differ slightly.

### Tests

- **Unit tests (Vitest):** 215 tests (204 before the link preview). Coverage is 98.5 % of
  statements and 94.1 % of branches, against the 80 % gate.
- **End-to-end tests (Playwright, Google Chrome, production build):** 13 tests (12 before
  the link preview, which added a check of the card tags and both 1200 x 630 PNGs).
  - axe finds no violations (WCAG 2.0, 2.1 and 2.2 A and AA, plus best practices) in any
    palette, with the X-ray off and on and the form errors showing. The results page is
    checked too.
  - The palette cookie, the override and visit counting are checked.
  - The page makes no request to another site.
  - The X-ray works by keyboard and with reduced motion.
  - The poll, the survey and the results page are tested end to end, and so are the
    "Talk to us" form, its listing and a deletion request.
  - Phones: no sideways scrolling, and the poll's tap targets are at least 44 px.
- **Licence check:** 641 packages in the lock, none GPL or AGPL, none without a licence.
  The LGPL-3.0 packages are sharp's libvips binaries, an optional dependency of Next.js
  that this page does not use; LGPL is allowed by the same policy as the Python side.

### Where the build differs from the plan

- **Middleware is `src/proxy.ts`.** Next.js 16 renamed middleware to "proxy", and it runs
  on Node.js. It is the same job.
- **No connector lines in the X-ray.** On desktop, numbered badges on the highlights and the
  notes, and a ring on the open pair, join them instead. The lines are an open option
  (follow-up item 22).
- **Each highlight is a `<mark>` holding a span with `role="button"`,** which handles Enter
  and Space itself. A real `<button>` is laid out as an inline block, so a long highlighted
  phrase could not wrap with its sentence on a phone.
- **The trap sentence follows your brief more closely.** It reads "we will assume you agree
  with the information on page 2", not "...assume the information on page 2 is still
  correct".
- **The email question's number follows what is shown:** 5 while Q5 is hidden, 6 once it
  appears.
- **Raw colours are banned by a unit test, not a lint rule.** Tailwind's default colours are
  also switched off.
- **The free-text answers sit on the results page under their own heading,** not on a
  separate tab.
- **The CSP allows inline scripts from this site.** Next.js needs `'unsafe-inline'` for a
  static page without nonces. It still allows no script from any other site, and the
  end-to-end test checks that no other origin is contacted.
- **One variable font file** (weights 200 to 800, Latin), not two separate weights.
- **There is no fallback page at `/`.** The proxy always rewrites `/` to a palette's page,
  so a fourth, unassigned variant would only be reachable by mistake.

## What you get when it's done

As you listed:
- how to run it locally;
- how to set up the database and environment variables (`DATABASE_URL`, `ADMIN_SECRET`);
- how to deploy to Vercel;
- the six screenshots;
- the Lighthouse numbers;
- the file list, the check output and a commit message.

## Change 2026-12-24: the survey moves into the hero

**Why:** the survey sat near the bottom of the page. A tap on a chip in the hero card
scrolled people far down, and many never got there.

### What changed

- **The hero card is the survey, one question per step** (`HeroSurvey.tsx`). The steps
  are the bottom survey's questions in the same order:
  1. the documents (tick any, then Next);
  2. what happened (tick any, then Next);
  3. would you use it, and 4. what feels fair to pay: one tap moves on;
  5. the worst one, only when step 1 has an answer (optional, with Skip);
  6. the early-access email (optional), then Send.

  The card also has:
  - a progress line ("2 of 6", or "of 5" without step 5) with a bar;
  - Back at the top, and Skip and Next or Send at the bottom.
- **The card's height never changes between steps.** Every step sits in the same grid
  cell, so the card is as tall as its tallest step. Steps not shown are transparent and
  `inert`, out of reach of the pointer, the keyboard and screen readers. The thank-you
  shares the cell too, so sending does not shrink the card. Error messages have reserved
  space.
- **Accessibility:**
  - Focus moves to each new step's question.
  - A polite live region says "Question 2 of 6".
  - Arrow keys move between the choices of a one-tap question without moving on. Enter
    or Next moves on, and so does a tap on the answer already chosen.
  - A required step left empty shows its message and focuses its first choice.
- **Reduced motion:** the steps cross-fade only when motion is allowed.
  - **Found by the end-to-end test:** with reduced motion, the page gives every property
    a 0.01 ms transition. A step un-hidden with `visibility` was still hidden when focus
    moved, so Chrome refused the focus.
  - Steps are hidden with opacity and `inert` instead.
- **One shared state** (`SurveyBridge.tsx`):
  - Both surveys read and write the same answers, so a tick in one shows in the other.
  - Once either is sent, the other shows "Thanks, you've already answered."
  - Both send through one function, with the same honeypot field, the same fill timer
    (started when the page loads, as before) and the same schema.
  - The state lives in the page only. After a reload the form is back. Nothing new is
    stored in the browser, so the page still sets only its one cookie.
- **The links:** "Join early access" (header and hero) and the pricing link go to
  `#hero-survey`.
- **On a phone** the card comes right after the headline and subtext, before the buttons.
  The source order is the reading order on every screen.
  - Document chips are 56 px tiles in two columns.
  - One-choice and "what happened" chips fill the row, at 48 px.
  - Next or Send fills the bottom of the card.
  - At 390 x 844 the whole card fits on screen.
- **`placement`:** a new column in `survey_responses` (migration
  `002_survey_placement.sql`), `hero` or `bottom`. It is nullable, and nothing already
  stored changes.
  - The schema treats it as optional, so a page cached from before the change can still
    send; those rows show as "not recorded".
  - `/admin/results` has a "Where people answered" table with counts and shares.
- **Removed:** the poll component. Its card became the survey. Every section, the bottom
  survey and the hero's buttons stay.

### Interpretations to check

- **The consent line.** The survey has no separate consent line. Two lines do that job:
  - The email step keeps the bottom survey's wording verbatim: stored apart from the
    answers, deleted when early access opens or after 12 months.
  - Step 1 says the answers are anonymous.

  The "Talk to us" consent line is unchanged.
- **Skip on the email step sends the answers without the email.** A line under the field
  says so.
- **The results table counts responses by survey, not conversion.** Visits cannot be
  split by which survey a visitor would use. The before-and-after comparison is the
  conversion per palette and channel over time.

### Results (2026-12-24, local production build)

- **Unit tests:** 226 (215 before). Coverage 98.6 % of statements and 95.1 % of branches.
  `HeroSurvey.tsx` is at 99 % of statements and 96 % of branches.
- **End-to-end tests:** 16 (13 before), in Google Chrome.
  - axe finds no violations in any palette, including the hero card at a later step with
    its error showing.
  - The survey is completed from the hero on desktop and on a phone (Pixel 7). The card's
    height is checked at each step (within 1 px), and the phone run checks tap sizes.
  - The bottom survey still sends, and the card then shows it is answered.
  - The links go to the card, and the results page counts each placement.
- **Contrast:** no new colour pairs. The palette tests and axe pass in all three palettes.
- **Lighthouse 13.9**, simulated throttling:

| Palette | Preset | Performance | Accessibility | Best practices | SEO | LCP | TBT | CLS |
|---|---|---|---|---|---|---|---|---|
| periwinkle_sand | mobile | 100 | 100 | 100 | 100 | 0.9 s | 0 ms | 0 |
| periwinkle_sand | desktop | 100 | 100 | 100 | 100 | 0.2 s | 0 ms | 0 |
| harbor_sage | mobile | 100 | 100 | 100 | 100 | 0.9 s | 0 ms | 0 |
| harbor_sage | desktop | 100 | 100 | 100 | 100 | 0.2 s | 0 ms | 0 |
| slate_teal | mobile | 100 | 100 | 100 | 100 | 0.9 s | 0 ms | 0 |
| slate_teal | desktop | 100 | 100 | 100 | 100 | 0.2 s | 0 ms | 0 |

- **Screenshots:** `npm run screenshots` now also captures every step of the hero card at
  1440 x 900 and 390 x 844, into `web/landing/screenshots/hero-survey/` (gitignored).
- **Deploying:** run `npm run db:migrate` against Neon before the new page goes live (see
  the README). The page already deployed keeps working with the new column.

## Incident 2026-12-24: the survey and the results page failed after the deploy

- **What broke:** the hero-survey deploy expects the `placement` column from
  `002_survey_placement.sql`, and production's database did not have it yet.
  - Every survey send got "Something went wrong on our side" (HTTP 500). Nothing was
    stored, not even the early-access email, which is saved after the answers.
  - `/admin/results` showed "This page couldn't load".
  - "Talk to us" kept working: it never touches that table.
- **Why:** the migration was a manual step, documented in the README but not enforced, so
  the deploy went live before it.
  - The Vercel log was not available here. The cause is shown by reproducing that
    database state in a test (`tests/unit/migrations.test.ts`).
- **Fix:** apply the migration (`npm run db:migrate` against Neon). It only adds a
  nullable column, so the live deploy starts working at once, with no redeploy.
- **Prevention:** `npm run build` now runs `npm run db:check` first. It reads
  `schema_migrations` and stops a build whose database lacks a migration in
  `db/migrations/`, so a deploy can't go live expecting columns that don't exist.
  - It also stops a production build without `DATABASE_URL`, or one that can't reach the
    database.
  - It never changes the database: applying migrations stays a deliberate step.
- **Lost:** survey answers sent between the deploy and the migration were not stored and
  cannot be recovered. The runtime logs hold only the error message, never a request body.
- **Follow-up, 2026-12-24, 20:41 UTC:** the merge of PR #25 failed its production build,
  and the live site stayed on the previous deploy.
  - A single review-tagged survey sent to production at that point still got HTTP 500
    and stored nothing, so production's database still lacked `002_survey_placement.sql`.
  - The build failure is therefore most likely the new check doing its job. The build
    log, readable with `npx vercel inspect <deployment> --logs`, shows which case it was:
    the check now names the variable and host it read.
  - The scripts now prefer `DATABASE_URL_UNPOOLED`, Neon's direct connection, and also
    accept `DATABASE_URL`.

## Change 2026-12-25: deadline math, a reminder and a planned-price test

**Why:** more founder feedback on the page. Six additions; nothing else on the page
changes, except the pricing story, which the new one replaces (see "Interpretations").

### What changed

1. **The X-ray's "By when" note shows the deadline math, step by step:** "Notice dated
   March 3", "+ 30 days = April 2", "If it reached you March 9, you have 24 days."
   - The lines are computed from the sample letter's own date and rule
     (`DEADLINE` in `src/content/sample-letter.ts`), not typed in.
   - A test checks the dates against the letter's text, and that the three lines read as
     the founder's sentence word for word. March 9 is an example arrival date.
2. **"Remind me 5 days before April 2"**, a button in the same note.
   - It opens a box: "Reminders come with early access", with an email field.
   - The click is counted (see "Data" below).
3. **The pricing story:** "Checking a letter is free. If it needs action, get the full plan,
   deadline reminder and help with your reply." It is still labelled *Planned pricing,
   not final*.
   - Under it, one paid option, chosen at random per visitor:
     - *Case pass*: this letter + its follow-up letters for 7 days, about $5;
     - *3-letter pack*: never expires, about $9.
   - The visitor's option is kept in a second cookie, `nw_offer`, for 90 days, and the
     page shows no other price anywhere.
   - *Choose …* is counted, then opens "Payment isn't live yet". It says there is nothing
     to buy and nothing is charged, that the click was counted with nothing that
     identifies the visitor, and offers the same early-access box.
   - `/admin/results` has a *Planned price and Remind me* table: for each option, the
     visitors shown it, the clicks, the click rate and a 95 % Wilson interval. A Remind
     me row is set against every counted visit.
4. **Trust lines under the hero's buttons:** "Never sent to an outside AI company", "Not
   kept by default", "You can cover your name and still get an answer".
5. **Survey Q4** gains "One price per case (all letters about the same issue), about $5".
   - It is the last option, so the earlier ones keep their places.
   - `SURVEY_SCHEMA_VERSION` is now 2, so answers from before it can be told apart.
6. **FAQ, second entry: "Why not just use ChatGPT?"** It covers every point in the brief:
   - every answer shows its source line;
   - the deadline math is shown;
   - traps are flagged;
   - reminders before the deadline and help with the reply;
   - letters never go to an outside AI company;
   - checking is free.

   "What does it cost?" now tells the same story, without naming either option.

**Data** (migration `003_offer_test.sql`). It only adds tables, so the live deploy keeps
working once it is applied.
- **`offer_visits(day, offer, count)`:** new price assignments. Like `visits`, bots and
  reviews are not counted.
- **`clicks(day, target, review, count)`:** `reminder`, `offer_case_pass` or
  `offer_pack_3`.
  - At most one click per button per page view.
  - Clicks made while reviewing are kept apart, and are left out unless *Include them* is
    on.
- **The early-access box** posts to `/api/early-access`. It stores the email alone in
  `early_access`, with nothing linking it to which button opened the box.
  - It has the same honeypot, fill time and rate limit as the forms, and a daily cap of
    500, because `early_access` keeps the date only.
- **`/api/click`** is size-limited, rate-limited (30 per 10 minutes per sender, keyed as an
  in-memory HMAC like the forms) and capped at 5,000 a day.
  - A refused or failed count never shows the visitor an error.
- **The no-IP rule holds for both new routes**, and a test covers it.

**Pages:** the proxy now rewrites to `/p/<palette>/<offer>`, with six prerendered pages.
- `?offer=case_pass` or `?offer=pack_3` reviews a price the way `?theme=` reviews a
  palette: nothing is assigned or counted, and a survey or click sent then is tagged.
- A visitor from before this change keeps their palette and is given a price on their
  next visit.

**The privacy notice** names the second cookie and the button counts, and says where an
early-access email can now come from.

### Interpretations to check

- **"Keep everything else from v2" was read as "the current page".** No separate v2 brief
  was found in the repository.
- **The old pricing story is replaced, not kept beside the new one:** "First 5 forms free,
  then about $4 a month". Showing both would contradict itself.
  - The survey still asks about $3 and $5 a month.
  - The section title, "Free to start", stays.
- **"Shown to" counts visitors assigned the option, not visitors who scrolled to it.** The
  assignment is random, so the two options' rates compare fairly. The absolute rates
  understate interest among people who saw the price.
- **A second cookie, `nw_offer`, rather than adding the price to `nw_palette`.** Changing
  `nw_palette`'s contents would have reassigned every current visitor's palette. The
  notice now says "Two cookies".
- **"You can cover your name and still get an answer" is not tested in the product yet.**
  The page calls its privacy points design goals; follow-up 28 asks for a test before
  launch. The FAQ's source-line, reminder and reply-help points are planned in the
  README (Steps 6 and 7) and are covered by the same follow-up.
- **Remind me sits inside the "By when" note**, so it appears once the X-ray is on. It
  says "5 days before April 2", as in the brief's example.
- **Choosing a price says the click was counted.** An honest fake door shouldn't leave
  the visitor thinking a choice was saved to their name.

### Results (2026-12-25, local production build)

- **Unit tests:** 252 (231 before). Coverage is 98.9 % of statements and 96.5 % of
  branches.
- **End-to-end tests:** 17 (16 before), in Google Chrome.
  - axe finds no violations in any palette with the reminder box and the price box open,
    the price box showing its error.
  - A new visitor gets both cookies, and only their own price is on the page. Reviews
    change neither cookie.
  - A Remind me click, a joined email and a price click show up on `/admin/results` with
    the right counts.
- **Hero card at 390 x 844:** 741 px tall, against 777 px under the header, so it still
  fits.
  - The price step's new option wraps to three lines on a phone, which makes it the
    tallest step. The first step has more empty space below its chips as a result.
- **Lighthouse 13.9**, simulated throttling. The pages were opened with `?theme=`, so each
  shows the first price:

| Palette | Preset | Performance | Accessibility | Best practices | SEO | LCP | TBT | CLS |
|---|---|---|---|---|---|---|---|---|
| periwinkle_sand | mobile | 100 | 100 | 100 | 100 | 0.9 s | 0 ms | 0 |
| periwinkle_sand | desktop | 100 | 100 | 100 | 100 | 0.2 s | 0 ms | 0 |
| harbor_sage | mobile | 100 | 100 | 100 | 100 | 0.9 s | 10 ms | 0 |
| harbor_sage | desktop | 100 | 100 | 100 | 100 | 0.2 s | 0 ms | 0 |
| slate_teal | mobile | 100 | 100 | 100 | 100 | 0.9 s | 10 ms | 0 |
| slate_teal | desktop | 100 | 100 | 100 | 100 | 0.2 s | 0 ms | 0 |

- **Screenshots:** `npm run screenshots` now also captures the additions at both sizes,
  in `web/landing/screenshots/additions/` (gitignored).
- **Deploying:** run `npm run db:migrate` against Neon first. Until then the build check
  stops the deploy, naming `003_offer_test.sql`.
