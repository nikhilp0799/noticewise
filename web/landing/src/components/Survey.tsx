"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";

import { SURVEY } from "@/content/copy";
import {
  DOCUMENTS,
  FAIR_PRICE,
  HAPPENED,
  NOTHING_WRONG,
  WORST_MAX,
  WOULD_USE,
  type DocumentValue,
  type HappenedValue,
} from "@/content/questions";
import { isOverride } from "@/lib/assign";
import { fieldErrors, surveySchema } from "@/lib/forms";
import { browserUtm } from "@/lib/utm";
import { Chip } from "./Chip";
import { Honeypot, Status, inputClass, postJson, type SendState } from "./form-parts";
import { scrollBehaviour } from "./motion";
import { useBridge } from "./SurveyBridge";
import { Section, buttonClass } from "./ui";

const ORDER = ["q1", "q2", "q3", "q4", "worst", "email"] as const;

/** Ticks or unticks `value`; "Nothing went wrong" excludes every other answer. */
export function toggleHappened(current: HappenedValue[], value: HappenedValue): HappenedValue[] {
  if (current.includes(value)) return current.filter((v) => v !== value);
  if (value === NOTHING_WRONG) return [NOTHING_WRONG];
  return [...current.filter((v) => v !== NOTHING_WRONG), value];
}

function focusField(key: string): void {
  const el =
    key === "worst" || key === "email"
      ? document.getElementById(key)
      : document.querySelector<HTMLInputElement>(`input[name="${key}"]`);
  el?.focus();
}

export function Survey() {
  const { palette, onPick } = useBridge();
  const [q1, setQ1] = useState<DocumentValue[]>([]);
  const [q2, setQ2] = useState<HappenedValue[]>([]);
  const [q3, setQ3] = useState("");
  const [q4, setQ4] = useState("");
  const [worst, setWorst] = useState("");
  const [email, setEmail] = useState("");
  const [website, setWebsite] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [state, setState] = useState<SendState>({ status: "idle" });
  const started = useRef(0);
  const done = useRef<HTMLDivElement>(null);

  useEffect(() => {
    started.current = Date.now();
  }, []);

  // A tap on the hero poll ticks that answer and brings the survey into view.
  useEffect(
    () =>
      onPick((doc) => {
        setQ1((prev) => (prev.includes(doc) ? prev : [...prev, doc]));
        const box = document.getElementById(`q1-${doc}`);
        box?.focus({ preventScroll: true });
        document
          .getElementById("survey-form")
          ?.scrollIntoView({ behavior: scrollBehaviour(), block: "start" });
      }),
    [onPick],
  );

  useEffect(() => {
    if (state.status === "done") done.current?.focus();
  }, [state.status]);

  function toggleDoc(doc: DocumentValue) {
    const next = q1.includes(doc) ? q1.filter((d) => d !== doc) : [...q1, doc];
    setQ1(next);
    if (next.length === 0) setWorst(""); // Q5 hides, and its answer goes with it
  }

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const payload = {
      q1,
      q2,
      q3,
      q4,
      worst,
      email,
      palette,
      themeOverride: isOverride(window.location.search, palette),
      utm: browserUtm(),
      website,
      elapsedMs: Date.now() - started.current,
    };
    const check = surveySchema.safeParse(payload);
    if (!check.success) {
      const found = fieldErrors(check.error);
      setErrors(found);
      setState({ status: "error", message: "Please check the highlighted answers." });
      const first = ORDER.find((k) => k in found);
      if (first) focusField(first);
      return;
    }
    setErrors({});
    setState({ status: "sending" });
    const result = await postJson("/api/survey", payload);
    if (result.ok) {
      setState({ status: "done", withEmail: email.trim() !== "" });
    } else {
      setErrors(result.fields ?? {});
      setState({ status: "error", message: result.message });
    }
  }

  const err = (key: string) => errors[key];
  const errId = (key: string) => (errors[key] ? `${key}-error` : undefined);

  return (
    <Section id="survey" eyebrow={SURVEY.eyebrow} title={SURVEY.title} lead={SURVEY.lead}>
      {state.status === "done" ? (
        <div
          ref={done}
          tabIndex={-1}
          role="status"
          className="max-w-2xl rounded-3xl bg-surface p-8 shadow-soft"
        >
          <p className="text-2xl font-bold text-success">{SURVEY.thanks}</p>
          {state.withEmail ? <p className="mt-2 text-lg">{SURVEY.thanksEmail}</p> : null}
        </div>
      ) : (
        <form
          id="survey-form"
          noValidate
          onSubmit={submit}
          className="relative grid max-w-3xl gap-8 rounded-3xl bg-surface p-5 shadow-soft sm:p-8"
        >
          <fieldset aria-describedby={errId("q1")}>
            <legend className="text-lg font-bold">{SURVEY.q1.legend}</legend>
            <p className="mt-1 text-muted">{SURVEY.q1.hint}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {DOCUMENTS.values.map((doc) => (
                <Chip
                  key={doc}
                  id={`q1-${doc}`}
                  type="checkbox"
                  name="q1"
                  value={doc}
                  label={DOCUMENTS.label[doc]}
                  checked={q1.includes(doc)}
                  onChange={() => toggleDoc(doc)}
                />
              ))}
            </div>
            <FieldError id="q1-error" message={err("q1")} />
          </fieldset>

          <fieldset aria-describedby={errId("q2")}>
            <legend className="text-lg font-bold">{SURVEY.q2.legend}</legend>
            <p className="mt-1 text-muted">{SURVEY.q2.hint}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {HAPPENED.values.map((v) => (
                <Chip
                  key={v}
                  type="checkbox"
                  name="q2"
                  value={v}
                  label={HAPPENED.label[v]}
                  checked={q2.includes(v)}
                  onChange={() => setQ2((prev) => toggleHappened(prev, v))}
                />
              ))}
            </div>
            <FieldError id="q2-error" message={err("q2")} />
          </fieldset>

          <fieldset aria-describedby={errId("q3")}>
            <legend className="text-lg font-bold">
              {SURVEY.q3.legend} <span className="font-normal text-muted">({SURVEY.required})</span>
            </legend>
            <div className="mt-3 flex flex-wrap gap-2">
              {WOULD_USE.values.map((v) => (
                <Chip
                  key={v}
                  type="radio"
                  required
                  name="q3"
                  value={v}
                  label={WOULD_USE.label[v]}
                  checked={q3 === v}
                  invalid={Boolean(err("q3"))}
                  onChange={() => setQ3(v)}
                />
              ))}
            </div>
            <FieldError id="q3-error" message={err("q3")} />
          </fieldset>

          <fieldset id="q4" aria-describedby={errId("q4")}>
            <legend className="text-lg font-bold">
              {SURVEY.q4.legend} <span className="font-normal text-muted">({SURVEY.required})</span>
            </legend>
            <div className="mt-3 flex flex-wrap gap-2">
              {FAIR_PRICE.values.map((v) => (
                <Chip
                  key={v}
                  type="radio"
                  required
                  name="q4"
                  value={v}
                  label={FAIR_PRICE.label[v]}
                  checked={q4 === v}
                  invalid={Boolean(err("q4"))}
                  onChange={() => setQ4(v)}
                />
              ))}
            </div>
            <FieldError id="q4-error" message={err("q4")} />
          </fieldset>

          {q1.length > 0 ? (
            <div>
              <label htmlFor="worst" className="text-lg font-bold">
                {SURVEY.q5.label}
              </label>
              <p id="worst-hint" className="mt-1 text-muted">
                {SURVEY.q5.hint}
              </p>
              <textarea
                id="worst"
                name="worst"
                rows={2}
                maxLength={WORST_MAX}
                value={worst}
                onChange={(e) => setWorst(e.target.value)}
                aria-invalid={Boolean(err("worst")) || undefined}
                aria-describedby={["worst-hint", errId("worst")].filter(Boolean).join(" ")}
                className={`${inputClass} mt-3`}
              />
              <p className="mt-1 text-right text-sm text-muted" aria-hidden="true">
                {worst.length} / {WORST_MAX}
              </p>
              <FieldError id="worst-error" message={err("worst")} />
            </div>
          ) : null}

          <div>
            <label htmlFor="email" className="text-lg font-bold">
              {q1.length > 0 ? 6 : 5}. {SURVEY.q6.label}
            </label>
            <p id="email-hint" className="mt-1 text-muted">
              {SURVEY.q6.hint}
            </p>
            <input
              id="email"
              name="email"
              type="email"
              autoComplete="email"
              inputMode="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              aria-invalid={Boolean(err("email")) || undefined}
              aria-describedby={["email-hint", errId("email")].filter(Boolean).join(" ")}
              className={`${inputClass} mt-3 max-w-md`}
            />
            <FieldError id="email-error" message={err("email")} />
          </div>

          <Honeypot value={website} onChange={setWebsite} />

          <div className="flex flex-wrap items-center gap-4">
            <button type="submit" className={buttonClass} disabled={state.status === "sending"}>
              {state.status === "sending" ? SURVEY.sending : SURVEY.submit}
            </button>
            <Status state={state} />
          </div>
        </form>
      )}
    </Section>
  );
}

export function FieldError({ id, message }: { id: string; message: string | undefined }) {
  return message ? (
    <p id={id} className="mt-2 font-semibold text-error">
      {message}
    </p>
  ) : null;
}
