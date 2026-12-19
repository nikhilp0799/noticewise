"use client";

import { HERO } from "@/content/copy";
import { DOCUMENTS } from "@/content/questions";
import { chipClass } from "./Chip";
import { useBridge } from "./SurveyBridge";

/** The one-tap poll: each chip opens the survey with that answer ticked in Q1. */
export function Poll() {
  const { pick } = useBridge();
  return (
    <div className="rounded-3xl bg-surface p-6 shadow-lift sm:p-8">
      <h2 id="poll-title" className="text-xl font-bold sm:text-2xl">
        {HERO.pollQuestion}
      </h2>
      <p id="poll-hint" className="mt-2 text-muted">
        {HERO.pollHint}
      </p>
      <ul aria-labelledby="poll-title" className="mt-5 flex flex-wrap gap-2">
        {DOCUMENTS.values.map((doc) => (
          <li key={doc}>
            <button
              type="button"
              className={`${chipClass} focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-focus`}
              aria-describedby="poll-hint"
              onClick={() => pick(doc)}
            >
              {DOCUMENTS.label[doc]}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
