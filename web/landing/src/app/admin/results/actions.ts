"use server";

import { headers } from "next/headers";
import { redirect } from "next/navigation";

import { checkAdmin } from "@/lib/admin-auth";
import { getStore } from "@/lib/store";

/** Server actions are POSTs to this page: the proxy checks auth, and so does each action. */
export async function requireAdmin(): Promise<void> {
  if ((await checkAdmin((await headers()).get("authorization"))) !== "ok") {
    throw new Error("unauthorised");
  }
}

export async function deleteContactAction(form: FormData): Promise<void> {
  await requireAdmin();
  const store = await getStore();
  const n = (await store?.deleteContact(String(form.get("id") ?? ""))) ?? 0;
  redirect(`/admin/results?deleted=${n}#messages`);
}

export async function deleteEmailAction(form: FormData): Promise<void> {
  await requireAdmin();
  const store = await getStore();
  const r = (await store?.deleteByEmail(String(form.get("email") ?? ""))) ?? {
    contacts: 0,
    earlyAccess: 0,
  };
  redirect(`/admin/results?erased=${r.contacts}-${r.earlyAccess}#erase`);
}
