import type { Metadata } from "next";

import { ResultsView } from "@/components/admin/ResultsView";
import { getStore } from "@/lib/store";
import { deleteContactAction, deleteEmailAction, requireAdmin } from "./actions";

export const dynamic = "force-dynamic";
export const metadata: Metadata = {
  title: "Results · noticewise admin",
  robots: { index: false, follow: false },
};

type Search = Record<string, string | string[] | undefined>;

export default async function AdminResults({ searchParams }: { searchParams: Promise<Search> }) {
  await requireAdmin();
  const sp = await searchParams;
  const includeOverrides = sp.overrides === "1";
  const store = await getStore();
  if (!store) {
    return <p className="p-8">No database is configured (set DATABASE_URL).</p>;
  }
  // Retention runs daily by cron; running it here too keeps the list honest between runs.
  await store.purgeExpired();
  const [results, contacts] = await Promise.all([
    store.results(includeOverrides),
    store.contacts(),
  ]);
  const notice =
    typeof sp.deleted === "string"
      ? `Deleted ${sp.deleted} message(s).`
      : typeof sp.erased === "string"
        ? `Deleted ${sp.erased.split("-")[0] ?? 0} message(s) and ${sp.erased.split("-")[1] ?? 0} early-access email(s).`
        : null;
  return (
    <ResultsView
      results={results}
      contacts={contacts}
      includeOverrides={includeOverrides}
      notice={notice}
      deleteContact={deleteContactAction}
      deleteEmail={deleteEmailAction}
    />
  );
}
