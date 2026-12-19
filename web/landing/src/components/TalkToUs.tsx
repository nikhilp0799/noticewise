"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";

import { TALK, TALK_HREF } from "@/content/copy";
import { CONTACT_KINDS, MESSAGE_MAX, NAME_MAX, ORG_MAX } from "@/content/questions";
import { contactSchema, fieldErrors } from "@/lib/forms";
import { Honeypot, Status, inputClass, postJson, type SendState } from "./form-parts";
import { scrollBehaviour } from "./motion";
import { FieldError } from "./Survey";
import { buttonClass } from "./ui";

const ORDER = ["kind", "message", "name", "email", "organization"] as const;

/**
 * "Talk to us": a disclosure near the bottom of the page holding the contact form. It opens
 * from its own button, from any link to #talk-to-us (navigation, footer), and when the page
 * is opened at #talk-to-us. Built on <details>, so it still opens without JavaScript.
 */
export function TalkToUs() {
  const details = useRef<HTMLDetailsElement>(null);
  const done = useRef<HTMLDivElement>(null);
  const started = useRef(0);
  const [form, setForm] = useState({
    kind: "",
    message: "",
    name: "",
    email: "",
    organization: "",
    website: "",
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [state, setState] = useState<SendState>({ status: "idle" });

  useEffect(() => {
    started.current = Date.now();
    const open = () => {
      const el = details.current;
      if (!el) return;
      el.open = true;
      el.scrollIntoView({ behavior: scrollBehaviour(), block: "start" });
      el.querySelector<HTMLElement>("summary")?.focus({ preventScroll: true });
    };
    if (window.location.hash === TALK_HREF) open();
    const onClick = (e: MouseEvent) => {
      const link = (e.target as Element | null)?.closest?.(`a[href="${TALK_HREF}"]`);
      if (!link) return;
      e.preventDefault();
      history.replaceState(null, "", TALK_HREF);
      open();
    };
    document.addEventListener("click", onClick);
    return () => document.removeEventListener("click", onClick);
  }, []);

  useEffect(() => {
    if (state.status === "done") done.current?.focus();
  }, [state.status]);

  const set = (key: keyof typeof form) => (value: string) =>
    setForm((f) => ({ ...f, [key]: value }));

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const payload = { ...form, elapsedMs: Date.now() - started.current };
    const check = contactSchema.safeParse(payload);
    if (!check.success) {
      const found = fieldErrors(check.error);
      setErrors(found);
      setState({ status: "error", message: "Please check the highlighted fields." });
      const first = ORDER.find((k) => k in found);
      if (first) document.getElementById(`contact-${first}`)?.focus();
      return;
    }
    setErrors({});
    setState({ status: "sending" });
    const result = await postJson("/api/contact", payload);
    if (result.ok) setState({ status: "done" });
    else {
      setErrors(result.fields ?? {});
      setState({ status: "error", message: result.message });
    }
  }

  const field = (key: (typeof ORDER)[number]) => ({
    id: `contact-${key}`,
    name: key,
    value: form[key],
    "aria-invalid": Boolean(errors[key]) || undefined,
    "aria-describedby": errors[key] ? `contact-${key}-error` : undefined,
  });

  return (
    <section aria-labelledby="talk-title" className="bg-bg">
      <div className="mx-auto max-w-6xl px-4 py-16 sm:px-6">
        <details
          ref={details}
          id="talk-to-us"
          className="group rounded-3xl border-2 border-border bg-surface shadow-soft"
        >
          <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-4 p-6 sm:p-8 [&::-webkit-details-marker]:hidden">
            <span className="text-lg font-semibold sm:text-xl">{TALK.line}</span>
            <span className={buttonClass}>
              <span id="talk-title">{TALK.cta}</span>
              <span aria-hidden="true" className="transition group-open:rotate-90">
                →
              </span>
            </span>
          </summary>
          <div className="border-t border-border/40 p-6 sm:p-8">
            {state.status === "done" ? (
              <div ref={done} tabIndex={-1} role="status">
                <p className="text-xl font-bold text-success">{TALK.thanks}</p>
              </div>
            ) : (
              <form noValidate onSubmit={submit} className="relative grid max-w-2xl gap-6">
                <p className="text-muted">{TALK.lead}</p>

                <div>
                  <label htmlFor="contact-kind" className="font-bold">
                    {TALK.kind}
                  </label>
                  <select
                    {...field("kind")}
                    required
                    onChange={(e) => set("kind")(e.target.value)}
                    className={`${inputClass} mt-2 max-w-md`}
                  >
                    <option value="">Choose one</option>
                    {CONTACT_KINDS.values.map((k) => (
                      <option key={k} value={k}>
                        {CONTACT_KINDS.label[k]}
                      </option>
                    ))}
                  </select>
                  <FieldError id="contact-kind-error" message={errors.kind} />
                </div>

                <div>
                  <label htmlFor="contact-message" className="font-bold">
                    {TALK.message}
                  </label>
                  <textarea
                    {...field("message")}
                    required
                    rows={4}
                    maxLength={MESSAGE_MAX}
                    onChange={(e) => set("message")(e.target.value)}
                    className={`${inputClass} mt-2`}
                  />
                  <FieldError id="contact-message-error" message={errors.message} />
                </div>

                <div className="grid gap-6 sm:grid-cols-2">
                  <div>
                    <label htmlFor="contact-name" className="font-bold">
                      {TALK.name}
                    </label>
                    <input
                      {...field("name")}
                      required
                      autoComplete="name"
                      maxLength={NAME_MAX}
                      onChange={(e) => set("name")(e.target.value)}
                      className={`${inputClass} mt-2`}
                    />
                    <FieldError id="contact-name-error" message={errors.name} />
                  </div>
                  <div>
                    <label htmlFor="contact-email" className="font-bold">
                      {TALK.email}
                    </label>
                    <input
                      {...field("email")}
                      required
                      type="email"
                      inputMode="email"
                      autoComplete="email"
                      onChange={(e) => set("email")(e.target.value)}
                      className={`${inputClass} mt-2`}
                    />
                    <FieldError id="contact-email-error" message={errors.email} />
                  </div>
                </div>

                <div>
                  <label htmlFor="contact-organization" className="font-bold">
                    {TALK.organization}
                  </label>
                  <input
                    {...field("organization")}
                    autoComplete="organization"
                    maxLength={ORG_MAX}
                    onChange={(e) => set("organization")(e.target.value)}
                    className={`${inputClass} mt-2 max-w-md`}
                  />
                  <FieldError id="contact-organization-error" message={errors.organization} />
                </div>

                <Honeypot value={form.website} onChange={set("website")} />

                <p className="rounded-2xl bg-surface-alt p-4 text-sm">{TALK.consent}</p>

                <div className="flex flex-wrap items-center gap-4">
                  <button
                    type="submit"
                    className={buttonClass}
                    disabled={state.status === "sending"}
                  >
                    {state.status === "sending" ? TALK.sending : TALK.submit}
                  </button>
                  <Status state={state} />
                </div>
              </form>
            )}
          </div>
        </details>
      </div>
    </section>
  );
}
