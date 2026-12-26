"use client";

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";

import { EARLY_ACCESS } from "@/content/copy";
import type { ClickTarget } from "@/content/questions";
import { Honeypot, Status, inputClass, type SendState } from "./form-parts";
import { FieldError } from "./Survey";
import { useBridge } from "./SurveyBridge";
import { buttonClass } from "./ui";

/**
 * A button that says what noticewise would do ("Remind me 5 days before April 2", "Choose
 * Case pass"), and the truth it opens: that this isn't live yet, with an early-access form.
 * The first press in a page view is counted (`target`). It is a disclosure: the button
 * shows whether the box is open, and opening it moves focus to the box's heading.
 */
export function EarlyAccessBox({
  id,
  target,
  trigger,
  triggerClass,
  title,
  body,
  level = 3,
}: {
  /** The heading level inside the box: 4 when it sits in a note that has an h3. */
  level?: 3 | 4;
  id: string;
  target: ClickTarget;
  trigger: ReactNode;
  triggerClass: string;
  title: string;
  body: string;
}) {
  const { track, joined, join } = useBridge();
  const [open, setOpen] = useState(false);
  const [email, setEmail] = useState("");
  const [website, setWebsite] = useState("");
  const [error, setError] = useState<string | undefined>();
  const [state, setState] = useState<SendState>({ status: "idle" });
  const heading = useRef<HTMLHeadingElement>(null);
  const Heading = level === 4 ? "h4" : "h3";
  // The box starts closed, so this moves focus only when someone opens it.
  useEffect(() => {
    if (open) heading.current?.focus();
  }, [open]);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setState({ status: "sending" });
    const result = await join(email, website);
    if (result.ok) {
      setState({ status: "done", withEmail: true });
      return;
    }
    setError(result.fields.email);
    setState(result.message ? { status: "error", message: result.message } : { status: "idle" });
    if (result.fields.email) document.getElementById(`${id}-email`)?.focus();
  }

  return (
    <div>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => {
          track(target);
          setOpen((v) => !v);
        }}
        className={triggerClass}
      >
        {trigger}
      </button>
      {open ? (
        <div
          id={id}
          className="mt-3 rounded-2xl border-2 border-dashed border-border bg-surface-alt p-4"
        >
          <Heading ref={heading} tabIndex={-1} className="font-bold">
            {title}
          </Heading>
          <p className="mt-1 text-muted">{body}</p>
          {state.status === "done" || (joined && state.status === "idle") ? (
            <p role="status" className="mt-3 font-semibold text-success">
              {state.status === "done" ? EARLY_ACCESS.thanks : EARLY_ACCESS.already}
            </p>
          ) : (
            <form noValidate onSubmit={submit} className="relative mt-3 grid gap-3">
              <div>
                <label htmlFor={`${id}-email`} className="font-semibold">
                  {EARLY_ACCESS.label}
                </label>
                <input
                  id={`${id}-email`}
                  type="email"
                  name="email"
                  inputMode="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  aria-invalid={Boolean(error) || undefined}
                  aria-describedby={error ? `${id}-email-error ${id}-hint` : `${id}-hint`}
                  className={`${inputClass} mt-1`}
                />
                <FieldError id={`${id}-email-error`} message={error} />
                <p id={`${id}-hint`} className="mt-1 text-sm text-muted">
                  {EARLY_ACCESS.hint}
                </p>
              </div>
              <Honeypot value={website} onChange={setWebsite} />
              <div className="flex flex-wrap items-center gap-3">
                <button type="submit" className={buttonClass} disabled={state.status === "sending"}>
                  {state.status === "sending" ? EARLY_ACCESS.sending : EARLY_ACCESS.submit}
                </button>
                <Status state={state} />
              </div>
            </form>
          )}
        </div>
      ) : null}
    </div>
  );
}
