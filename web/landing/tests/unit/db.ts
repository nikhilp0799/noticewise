import { localStore, setStore, type PgStore } from "@/lib/store";

/** A fresh in-memory Postgres with the real migration, installed as the shared store. */
export async function freshStore(): Promise<PgStore> {
  const store = await localStore();
  setStore(store);
  return store;
}

/** Every row of every table, as JSON, for checking what was stored. */
export async function everything(store: PgStore): Promise<string> {
  const tables = [
    "survey_responses",
    "early_access",
    "contact_messages",
    "visits",
    "offer_visits",
    "clicks",
  ];
  const out: Record<string, unknown> = {};
  for (const t of tables) out[t] = await store.sql(`SELECT * FROM ${t}`);
  return JSON.stringify(out);
}
