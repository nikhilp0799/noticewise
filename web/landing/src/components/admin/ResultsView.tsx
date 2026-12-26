import {
  CONTACT_KINDS,
  DOCUMENTS,
  FAIR_PRICE,
  HAPPENED,
  OFFERS,
  PLACEMENTS,
  WOULD_USE,
} from "@/content/questions";
import { percent, wilson } from "@/lib/stats";
import type { ContactMessage, Counts, Funnel, OfferFunnel, Results } from "@/lib/store";

type Action = (form: FormData) => void | Promise<void>;

const QUESTIONS = [
  { key: "q1", title: "Q1 Which documents stressed you", labels: DOCUMENTS.label },
  { key: "q2", title: "Q2 What happened", labels: HAPPENED.label },
  { key: "q3", title: "Q3 Would use it", labels: WOULD_USE.label },
  { key: "q4", title: "Q4 What feels fair to pay", labels: FAIR_PRICE.label },
] as const;

const DELETION = /\b(delete|deletion|remove|erase|forget|borrar|eliminar)\b/i;

export function looksLikeDeletionRequest(message: string): boolean {
  return DELETION.test(message);
}

function when(d: Date): string {
  return d.toISOString().slice(0, 16).replace("T", " ") + " UTC";
}

function Bars({
  counts,
  labels,
  total,
}: {
  counts: Counts;
  labels: Record<string, string>;
  total: number;
}) {
  const max = Math.max(1, ...Object.values(counts));
  return (
    <table className="w-full text-sm">
      <tbody>
        {Object.entries(labels).map(([value, label]) => {
          const n = counts[value] ?? 0;
          return (
            <tr key={value}>
              <th scope="row" className="w-1/2 py-1 pr-3 text-left font-normal">
                {label}
              </th>
              <td className="py-1">
                <div className="flex items-center gap-2">
                  <div
                    className="h-3 rounded-full bg-brand-strong"
                    style={{ width: `${(n / max) * 100}%`, minWidth: n ? "0.25rem" : 0 }}
                  />
                  <span className="tabular-nums">
                    {n}
                    {total ? <span className="text-muted"> ({percent(n / total, 0)})</span> : null}
                  </span>
                </div>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function FunnelTable({
  caption,
  rows,
  keyLabel,
}: {
  caption: string;
  rows: Funnel[];
  keyLabel: string;
}) {
  return (
    <table className="w-full text-sm">
      <caption className="mb-2 text-left text-lg font-bold">{caption}</caption>
      <thead>
        <tr className="text-left text-muted">
          <th scope="col" className="py-1 pr-3">
            {keyLabel}
          </th>
          <th scope="col" className="py-1 pr-3 text-right">
            Visits
          </th>
          <th scope="col" className="py-1 pr-3 text-right">
            Responses
          </th>
          <th scope="col" className="py-1 pr-3 text-right">
            Conversion
          </th>
          <th scope="col" className="py-1 text-right">
            95 % interval
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => {
          const w = wilson(r.responses, r.visits);
          return (
            <tr key={r.key} className="border-t border-border/40">
              <th scope="row" className="py-1 pr-3 text-left font-semibold">
                {r.key || "(no tag)"}
              </th>
              <td className="py-1 pr-3 text-right tabular-nums">{r.visits}</td>
              <td className="py-1 pr-3 text-right tabular-nums">{r.responses}</td>
              <td className="py-1 pr-3 text-right tabular-nums">{percent(w.rate)}</td>
              <td className="py-1 text-right tabular-nums">
                {w.low === null ? "–" : `${percent(w.low)} to ${percent(w.high)}`}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** Responses by where they were sent from: the hero card, the bottom section, and rows
 * sent before the page recorded it (2026-12-24). */
export function PlacementTable({ counts, total }: { counts: Counts; total: number }) {
  const rows: [string, string][] = PLACEMENTS.values.map((p) => [p, PLACEMENTS.label[p]]);
  if (counts[""]) rows.push(["", "Not recorded (sent before 2026-12-24)"]);
  return (
    <table className="w-full text-sm">
      <caption className="mb-2 text-left text-lg font-bold">Where people answered</caption>
      <thead>
        <tr className="text-left text-muted">
          <th scope="col" className="py-1 pr-3">
            Survey
          </th>
          <th scope="col" className="py-1 pr-3 text-right">
            Responses
          </th>
          <th scope="col" className="py-1 text-right">
            Share
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([key, label]) => {
          const n = counts[key] ?? 0;
          return (
            <tr key={key || "none"} className="border-t border-border/40">
              <th scope="row" className="py-1 pr-3 text-left font-semibold">
                {label}
              </th>
              <td className="py-1 pr-3 text-right tabular-nums">{n}</td>
              <td className="py-1 text-right tabular-nums">
                {total ? percent(n / total, 0) : "–"}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** The planned-price test: visitors shown each option, clicks on it, and the click rate. */
export function OfferTable({
  offers,
  reminderClicks,
  visits,
}: {
  offers: OfferFunnel[];
  reminderClicks: number;
  visits: number;
}) {
  const rows = [
    ...offers.map((o) => ({
      key: o.key,
      label: OFFERS.label[o.key],
      shown: o.visits,
      clicks: o.clicks,
    })),
    {
      key: "reminder",
      label: "Remind me (X-ray, everyone)",
      shown: visits,
      clicks: reminderClicks,
    },
  ];
  return (
    <table className="w-full text-sm">
      <caption className="mb-2 text-left text-lg font-bold">Planned price and Remind me</caption>
      <thead>
        <tr className="text-left text-muted">
          <th scope="col" className="py-1 pr-3">
            Button
          </th>
          <th scope="col" className="py-1 pr-3 text-right">
            Shown to
          </th>
          <th scope="col" className="py-1 pr-3 text-right">
            Clicks
          </th>
          <th scope="col" className="py-1 pr-3 text-right">
            Click rate
          </th>
          <th scope="col" className="py-1 text-right">
            95 % interval
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => {
          const w = wilson(r.clicks, r.shown);
          return (
            <tr key={r.key} className="border-t border-border/40">
              <th scope="row" className="py-1 pr-3 text-left font-semibold">
                {r.label}
              </th>
              <td className="py-1 pr-3 text-right tabular-nums">{r.shown}</td>
              <td className="py-1 pr-3 text-right tabular-nums">{r.clicks}</td>
              <td className="py-1 pr-3 text-right tabular-nums">{percent(w.rate)}</td>
              <td className="py-1 text-right tabular-nums">
                {w.low === null ? "–" : `${percent(w.low)} to ${percent(w.high)}`}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/**
 * The owner's results page. Emails appear only in the messages list (to reply) and never
 * in the summary; early-access emails are counted, never listed.
 */
export function ResultsView({
  results,
  contacts,
  includeOverrides,
  notice,
  deleteContact,
  deleteEmail,
}: {
  results: Results;
  contacts: ContactMessage[];
  includeOverrides: boolean;
  notice: string | null;
  deleteContact: Action;
  deleteEmail: Action;
}) {
  const card = "rounded-3xl bg-surface p-6 shadow-soft";
  return (
    <main className="mx-auto grid max-w-5xl gap-6 px-4 py-10">
      <header>
        <h1 className="text-3xl font-bold">Results</h1>
        <p className="mt-2 text-muted">
          {results.responses} survey responses · {results.earlyAccess} early-access emails ·{" "}
          {contacts.length} messages.{" "}
          {includeOverrides ? (
            <>
              Including reviews (<code>?theme=</code> or <code>?offer=</code>).{" "}
              <a className="font-semibold text-brand-strong underline" href="/admin/results">
                Leave them out
              </a>
            </>
          ) : (
            <>
              {results.overridesExcluded} response(s) sent while reviewing (<code>?theme=</code> or{" "}
              <code>?offer=</code>) left out.{" "}
              <a
                className="font-semibold text-brand-strong underline"
                href="/admin/results?overrides=1"
              >
                Include them
              </a>
            </>
          )}
        </p>
        {notice ? (
          <p role="status" className="mt-3 font-semibold text-success">
            {notice}
          </p>
        ) : null}
        <nav aria-label="Sections" className="mt-3 flex gap-4 text-sm">
          <a className="text-brand-strong underline" href="#summary">
            Summary
          </a>
          <a className="text-brand-strong underline" href="#free-text">
            Free-text answers
          </a>
          <a className="text-brand-strong underline" href="#messages">
            Messages
          </a>
          <a className="text-brand-strong underline" href="#erase">
            Deletion requests
          </a>
        </nav>
      </header>

      <section id="summary" aria-label="Summary" className="grid gap-6">
        <div className={card}>
          <FunnelTable caption="Per palette" keyLabel="Palette" rows={results.palettes} />
          <p className="mt-3 text-sm text-muted">
            Visits are new palette assignments (bots and reviews not counted). A difference means
            little until the intervals stop overlapping.
          </p>
        </div>
        <div className={card}>
          <FunnelTable
            caption="Per channel (utm_source)"
            keyLabel="Channel"
            rows={results.channels}
          />
        </div>
        <div className={card}>
          <OfferTable
            offers={results.offers}
            reminderClicks={results.reminderClicks}
            visits={results.visits}
          />
          <p className="mt-3 text-sm text-muted">
            Each visitor is shown one planned price at random (from 2026-12-25); nothing can be
            bought. Shown to: visitors assigned that price, whether or not they scrolled to it.
            Clicks: at most one per button per page view, so a visitor who comes back can click
            again. Remind me is compared with every counted visit.{" "}
            {includeOverrides
              ? "Clicks made while reviewing are included."
              : `${results.reviewClicksExcluded} click(s) made while reviewing left out.`}
          </p>
        </div>
        <div className={card}>
          <PlacementTable counts={results.placements} total={results.responses} />
          <p className="mt-3 text-sm text-muted">
            The survey moved into the hero card on 2026-12-24; the bottom section stayed for people
            who scroll down.
          </p>
        </div>
        <div className="grid gap-6 md:grid-cols-2">
          {QUESTIONS.map((q) => (
            <div key={q.key} className={card}>
              <h2 className="mb-2 text-lg font-bold">{q.title}</h2>
              <Bars counts={results.questions[q.key]} labels={q.labels} total={results.responses} />
            </div>
          ))}
        </div>
      </section>

      <section id="free-text" aria-labelledby="free-text-title" className={card}>
        <h2 id="free-text-title" className="text-lg font-bold">
          Q5 The worst one ({results.worst.length})
        </h2>
        <p className="text-sm text-muted">Redacted before storage.</p>
        <ul className="mt-3 grid gap-2">
          {results.worst.map((w, i) => (
            <li key={i} className="rounded-xl bg-surface-alt p-3">
              <span className="block text-xs text-muted">{when(w.createdAt)}</span>
              {w.text}
            </li>
          ))}
        </ul>
      </section>

      <section id="messages" aria-labelledby="messages-title" className={card}>
        <h2 id="messages-title" className="text-lg font-bold">
          Talk to us messages ({contacts.length}), newest first
        </h2>
        <p className="text-sm text-muted">Deleted automatically 12 months after they arrive.</p>
        <ul className="mt-3 grid gap-3">
          {contacts.map((c) => (
            <li key={c.id} className="rounded-2xl border border-border/50 p-4">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="rounded-full bg-accent px-2 py-0.5 font-bold">
                  {CONTACT_KINDS.label[c.kind]}
                </span>
                {looksLikeDeletionRequest(c.message) ? (
                  <span className="rounded-full bg-mark-risk px-2 py-0.5 font-bold">
                    Deletion request?
                  </span>
                ) : null}
                <span className="text-muted">{when(c.createdAt)}</span>
              </div>
              <p className="mt-2 font-semibold">
                {c.name} ·{" "}
                <a className="text-brand-strong underline" href={`mailto:${c.email}`}>
                  {c.email}
                </a>
                {c.organization ? (
                  <span className="font-normal text-muted"> · {c.organization}</span>
                ) : null}
              </p>
              <p className="mt-1 whitespace-pre-wrap">{c.message}</p>
              <form action={deleteContact} className="mt-2">
                <input type="hidden" name="id" value={c.id} />
                <button type="submit" className="text-sm font-semibold text-error underline">
                  Delete this message
                </button>
              </form>
            </li>
          ))}
        </ul>
      </section>

      <section id="erase" aria-labelledby="erase-title" className={card}>
        <h2 id="erase-title" className="text-lg font-bold">
          Delete everything for an email
        </h2>
        <p className="text-sm text-muted">
          For a deletion request: removes every message and the early-access entry with this
          address. Survey answers hold no email, so there is nothing else to remove.
        </p>
        <form action={deleteEmail} className="mt-3 flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-sm font-semibold">
            Email
            <input
              name="email"
              type="email"
              required
              className="rounded-xl border-2 border-border bg-surface px-3 py-2 font-normal"
            />
          </label>
          <button
            type="submit"
            className="rounded-full bg-brand-strong px-4 py-2 font-semibold text-on-brand"
          >
            Delete
          </button>
        </form>
      </section>
    </main>
  );
}
