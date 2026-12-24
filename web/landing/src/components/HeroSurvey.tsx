"use client";

import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import { HERO, HERO_SURVEY, SURVEY } from "@/content/copy";
import { DOCUMENTS, FAIR_PRICE, HAPPENED, WORST_MAX, WOULD_USE } from "@/content/questions";
import { Chip } from "./Chip";
import { Honeypot, Status, inputClass, type SendState } from "./form-parts";
import { useBridge, type Answers } from "./SurveyBridge";
import { buttonClass, linkClass } from "./ui";

export const STEPS = ["docs", "happened", "use", "pay", "worst", "email"] as const;
export type Step = (typeof STEPS)[number];
const FIELD = {
  docs: "q1",
  happened: "q2",
  use: "q3",
  pay: "q4",
  worst: "worst",
  email: "email",
} as const satisfies Record<Step, keyof Answers>;

/** A tap on a one-choice question moves on after this long, so the tick is seen first. */
export const ADVANCE_MS = 200;

/** The steps shown: the "worst one" question only once a document is ticked. */
export function stepsFor(documents: number): Step[] {
  return STEPS.filter((s) => s !== "worst" || documents > 0);
}

/**
 * Steps share one grid cell. One not shown is transparent and inert (out of reach of the
 * pointer, the keyboard and screen readers). Opacity, not visibility: with reduced motion
 * the page gives every property a 0.01 ms transition, and an element still turning visible
 * refuses focus, so the next question could not take it.
 */
const layer =
  "col-start-1 row-start-1 min-w-0 motion-safe:transition-opacity motion-safe:duration-200";
const hidden = "pointer-events-none opacity-0";

const questionClass = "text-xl leading-snug font-bold sm:text-2xl";
const secondaryClass =
  "inline-flex min-h-12 items-center justify-center rounded-full border-2 border-border bg-surface px-5 font-semibold text-brand-strong hover:border-brand-strong";

/** Always rendered, so a message appearing never changes the card's height. */
function StepError({ id, message }: { id: string; message: string | undefined }) {
  return (
    <p id={id} className="mt-2 min-h-7 font-semibold text-error">
      {message}
    </p>
  );
}

/**
 * The survey, one question per step, inside the hero card. Every step sits in the same grid
 * cell, so the card is always as tall as its tallest step and the page never jumps; the
 * steps not shown are transparent and inert, out of reach of the keyboard and screen readers.
 */
export function HeroSurvey() {
  const { answers, update, toggleDoc, toggleHappened, check, sent, send } = useBridge();
  const [step, setStep] = useState<Step>("docs");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [state, setState] = useState<SendState>({ status: "idle" });
  const [website, setWebsite] = useState("");
  const [announcement, setAnnouncement] = useState("");
  const moved = useRef(false); // focus follows the steps only once the visitor moves
  const arrowKey = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const thanks = useRef<HTMLDivElement>(null);

  const steps = stepsFor(answers.q1.length);
  const index = Math.max(0, steps.indexOf(step));
  const done = sent !== null;

  useEffect(() => {
    if (moved.current) document.getElementById(`hero-${step}-question`)?.focus();
  }, [step]);
  useEffect(() => () => clearTimeout(timer.current), []);
  useEffect(() => {
    if (sent?.placement === "hero") thanks.current?.focus();
  }, [sent]);

  function show(next: Step) {
    clearTimeout(timer.current);
    moved.current = true;
    setStep(next);
    setAnnouncement(HERO_SURVEY.announce(steps.indexOf(next) + 1, steps.length));
  }

  function go(next: Step | undefined) {
    if (!next) return;
    setErrors({});
    setState({ status: "idle" });
    show(next);
  }

  function focusField(field: string) {
    const el =
      field === "worst" || field === "email"
        ? document.getElementById(`hero-${field}`)
        : document.querySelector<HTMLInputElement>(`input[name="hero-${field}"]`);
    el?.focus();
  }

  async function submit(last: Partial<Answers> = {}) {
    setState({ status: "sending" });
    const result = await send("hero", website, last);
    if (result.ok) return;
    setErrors(result.fields);
    setState({ status: "error", message: result.message });
    const wrong = steps.find((s) => FIELD[s] in result.fields);
    if (wrong && wrong !== step) show(wrong);
    else if (wrong) focusField(FIELD[wrong]);
  }

  function forward(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (step === "email") {
      void submit();
      return;
    }
    const field = FIELD[step];
    const message = check()[field];
    if (message) {
      setErrors({ [field]: message });
      focusField(field);
      return;
    }
    go(steps[index + 1]);
  }

  function skip() {
    if (step === "email") {
      update({ email: "" });
      void submit({ email: "" });
      return;
    }
    update({ worst: "" });
    go(steps[index + 1]);
  }

  // One tap on a one-choice question moves on; arrow keys only move between the choices
  // (browsers fire a click for those too), and Enter moves on through the form.
  const keys = {
    onKeyDown: (e: KeyboardEvent<HTMLInputElement>) => {
      if (e.key.startsWith("Arrow")) arrowKey.current = true;
    },
    onKeyUp: () => {
      arrowKey.current = false;
    },
  };
  function choose() {
    if (arrowKey.current) return;
    const next = steps[index + 1];
    clearTimeout(timer.current);
    timer.current = setTimeout(() => go(next), ADVANCE_MS);
  }

  const panel = (key: Step) => {
    const active = !done && key === step;
    return {
      className: `${layer} ${active ? "" : hidden}`,
      inert: !active,
      "aria-hidden": active ? undefined : true,
    };
  };
  const errorFor = (field: string) => (errors[field] ? `hero-${field}-error` : undefined);
  const optional = step === "worst" || step === "email";
  const sending = state.status === "sending";

  return (
    <section
      id="hero-survey"
      aria-labelledby="hero-survey-title"
      className="rounded-3xl bg-surface p-6 shadow-lift sm:p-8"
    >
      <h2 id="hero-survey-title" className="sr-only">
        {HERO_SURVEY.title}
      </h2>
      <p aria-live="polite" className="sr-only">
        {announcement}
      </p>
      <div className="grid">
        <form
          id="hero-survey-form"
          noValidate
          onSubmit={forward}
          className={`relative flex flex-col ${layer} ${done ? hidden : ""}`}
          inert={done}
          aria-hidden={done || undefined}
        >
          <div className="flex min-h-12 items-center justify-between gap-3">
            <div className="flex-1">
              <p className="text-sm font-bold text-muted">
                {HERO_SURVEY.progress(index + 1, steps.length)}
              </p>
              <div aria-hidden="true" className="mt-2 h-1.5 max-w-40 rounded-full bg-surface-alt">
                <div
                  className="h-full rounded-full bg-brand-strong motion-safe:transition-[width]"
                  style={{ width: `${((index + 1) / steps.length) * 100}%` }}
                />
              </div>
            </div>
            {index > 0 ? (
              <button type="button" onClick={() => go(steps[index - 1])} className={secondaryClass}>
                {HERO_SURVEY.back}
              </button>
            ) : null}
          </div>

          <div className="mt-5 grid flex-1">
            <fieldset {...panel("docs")} aria-describedby="hero-q1-hint">
              <legend id="hero-docs-question" tabIndex={-1} className={questionClass}>
                {HERO.pollQuestion}
              </legend>
              <p id="hero-q1-hint" className="mt-2 text-muted">
                {HERO.pollHint}
              </p>
              <div className="mt-5 grid grid-cols-2 gap-2 sm:flex sm:flex-wrap">
                {DOCUMENTS.values.map((doc) => (
                  <Chip
                    key={doc}
                    id={`hero-q1-${doc}`}
                    type="checkbox"
                    name="hero-q1"
                    value={doc}
                    label={DOCUMENTS.label[doc]}
                    checked={answers.q1.includes(doc)}
                    onChange={() => toggleDoc(doc)}
                    size="tile"
                  />
                ))}
              </div>
            </fieldset>

            <fieldset {...panel("happened")} aria-describedby="hero-q2-hint">
              <legend id="hero-happened-question" tabIndex={-1} className={questionClass}>
                {HERO_SURVEY.happened.legend}
              </legend>
              <p id="hero-q2-hint" className="mt-2 text-muted">
                {HERO_SURVEY.happened.hint}
              </p>
              <div className="mt-5 flex flex-col gap-2 sm:flex-row sm:flex-wrap">
                {HAPPENED.values.map((v) => (
                  <Chip
                    key={v}
                    type="checkbox"
                    name="hero-q2"
                    value={v}
                    label={HAPPENED.label[v]}
                    checked={answers.q2.includes(v)}
                    onChange={() => toggleHappened(v)}
                    size="wide"
                  />
                ))}
              </div>
              <StepError id="hero-q2-error" message={errors.q2} />
            </fieldset>

            <fieldset {...panel("use")} aria-describedby={errorFor("q3")}>
              <legend id="hero-use-question" tabIndex={-1} className={questionClass}>
                {HERO_SURVEY.use.legend}
              </legend>
              <p className="mt-2 text-muted">{HERO_SURVEY.use.hint}</p>
              <div className="mt-5 flex flex-col gap-2 sm:flex-row sm:flex-wrap">
                {WOULD_USE.values.map((v) => (
                  <Chip
                    key={v}
                    type="radio"
                    name="hero-q3"
                    value={v}
                    label={WOULD_USE.label[v]}
                    checked={answers.q3 === v}
                    invalid={Boolean(errors.q3)}
                    onChange={() => update({ q3: v })}
                    onClick={choose}
                    {...keys}
                    size="wide"
                  />
                ))}
              </div>
              <StepError id="hero-q3-error" message={errors.q3} />
            </fieldset>

            <fieldset {...panel("pay")} aria-describedby={errorFor("q4")}>
              <legend id="hero-pay-question" tabIndex={-1} className={questionClass}>
                {HERO_SURVEY.pay.legend}
              </legend>
              <p className="mt-2 text-muted">{HERO_SURVEY.pay.hint}</p>
              <div className="mt-5 flex flex-col gap-2 sm:flex-row sm:flex-wrap">
                {FAIR_PRICE.values.map((v) => (
                  <Chip
                    key={v}
                    type="radio"
                    name="hero-q4"
                    value={v}
                    label={FAIR_PRICE.label[v]}
                    checked={answers.q4 === v}
                    invalid={Boolean(errors.q4)}
                    onChange={() => update({ q4: v })}
                    onClick={choose}
                    {...keys}
                    size="wide"
                  />
                ))}
              </div>
              <StepError id="hero-q4-error" message={errors.q4} />
            </fieldset>

            <div {...panel("worst")}>
              <label
                id="hero-worst-question"
                tabIndex={-1}
                htmlFor="hero-worst"
                className={`block ${questionClass}`}
              >
                {HERO_SURVEY.worst.label}
              </label>
              <p id="hero-worst-hint" className="mt-2 text-muted">
                {HERO_SURVEY.worst.hint}
              </p>
              <textarea
                id="hero-worst"
                name="hero-worst"
                rows={3}
                maxLength={WORST_MAX}
                value={answers.worst}
                onChange={(e) => update({ worst: e.target.value })}
                aria-invalid={Boolean(errors.worst) || undefined}
                aria-describedby={["hero-worst-hint", errorFor("worst")].filter(Boolean).join(" ")}
                className={`${inputClass} mt-4`}
              />
              <p className="mt-1 text-right text-sm text-muted" aria-hidden="true">
                {answers.worst.length} / {WORST_MAX}
              </p>
              <StepError id="hero-worst-error" message={errors.worst} />
            </div>

            <div {...panel("email")}>
              <label
                id="hero-email-question"
                tabIndex={-1}
                htmlFor="hero-email"
                className={`block ${questionClass}`}
              >
                {HERO_SURVEY.email.label}
              </label>
              <p id="hero-email-hint" className="mt-2 text-muted">
                {HERO_SURVEY.email.hint}
              </p>
              <input
                id="hero-email"
                name="hero-email"
                type="email"
                autoComplete="email"
                inputMode="email"
                value={answers.email}
                onChange={(e) => update({ email: e.target.value })}
                aria-invalid={Boolean(errors.email) || undefined}
                aria-describedby={["hero-email-hint", errorFor("email")].filter(Boolean).join(" ")}
                className={`${inputClass} mt-4`}
              />
              <StepError id="hero-email-error" message={errors.email} />
              <p id="hero-skip-hint" className="text-sm text-muted">
                {HERO_SURVEY.email.skip}
              </p>
            </div>
          </div>

          <Honeypot value={website} onChange={setWebsite} />

          <div className="mt-5 flex items-center gap-3">
            {optional ? (
              <button
                type="button"
                onClick={skip}
                disabled={sending}
                aria-describedby={step === "email" ? "hero-skip-hint" : undefined}
                className={secondaryClass}
              >
                {HERO_SURVEY.skip}
              </button>
            ) : null}
            <button
              type="submit"
              disabled={sending}
              className={`${buttonClass} flex-1 sm:ml-auto sm:flex-none`}
            >
              {step === "email" ? (sending ? SURVEY.sending : SURVEY.submit) : HERO_SURVEY.next}
            </button>
          </div>
          <div className="mt-2">
            <Status state={state} />
          </div>
        </form>

        <div
          ref={thanks}
          tabIndex={-1}
          role={sent?.placement === "hero" ? "status" : undefined}
          className={`self-center ${layer} ${done ? "" : hidden}`}
          inert={!done}
          aria-hidden={done ? undefined : true}
        >
          {sent?.placement === "hero" ? (
            <>
              <p className="text-2xl font-bold text-success">{SURVEY.thanks}</p>
              {sent.withEmail ? <p className="mt-2 text-lg">{SURVEY.thanksEmail}</p> : null}
            </>
          ) : sent ? (
            <p className="text-2xl font-bold">{SURVEY.alreadyAnswered}</p>
          ) : null}
          {done ? (
            <p className="mt-6">
              <a href="#xray" className={linkClass}>
                {HERO_SURVEY.xray}
              </a>
            </p>
          ) : null}
        </div>
      </div>
    </section>
  );
}
