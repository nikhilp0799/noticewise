"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import {
  NOTHING_WRONG,
  type DocumentValue,
  type HappenedValue,
  type Placement,
} from "@/content/questions";
import { isOverride } from "@/lib/assign";
import { fieldErrors, surveySchema } from "@/lib/forms";
import { browserUtm } from "@/lib/utm";
import type { Palette } from "@/theme/palettes";
import { postJson } from "./form-parts";

export type Answers = {
  q1: DocumentValue[];
  q2: HappenedValue[];
  q3: string;
  q4: string;
  worst: string;
  email: string;
};
export type Sent = { placement: Placement; withEmail: boolean };
export type SendResult =
  { ok: true } | { ok: false; message: string; fields: Record<string, string> };

type Bridge = {
  palette: Palette;
  answers: Answers;
  update: (patch: Partial<Answers>) => void;
  toggleDoc: (doc: DocumentValue) => void;
  toggleHappened: (value: HappenedValue) => void;
  /** Field errors the answers would get if sent now (the shared zod schema). */
  check: () => Record<string, string>;
  /** Set once either survey has been sent; both then stop showing their form. */
  sent: Sent | null;
  send: (placement: Placement, website: string, last?: Partial<Answers>) => Promise<SendResult>;
};

export const CHECK_ANSWERS = "Please check the highlighted answers.";

const EMPTY: Answers = { q1: [], q2: [], q3: "", q4: "", worst: "", email: "" };

/** Ticks or unticks `value`; "Nothing went wrong" excludes every other answer. */
export function toggleHappened(current: HappenedValue[], value: HappenedValue): HappenedValue[] {
  if (current.includes(value)) return current.filter((v) => v !== value);
  if (value === NOTHING_WRONG) return [NOTHING_WRONG];
  return [...current.filter((v) => v !== NOTHING_WRONG), value];
}

const BridgeContext = createContext<Bridge | null>(null);

/**
 * One survey, shown twice: the card in the hero and the section near the bottom. Both read
 * and write these answers, so a tick in one shows in the other, and once either is sent the
 * other says so instead of asking again. Also tells both which palette is shown.
 */
export function SurveyBridge({ palette, children }: { palette: Palette; children: ReactNode }) {
  const [answers, setAnswers] = useState<Answers>(EMPTY);
  const [sent, setSent] = useState<Sent | null>(null);
  // The minimum fill time counts from when the page's survey first appeared, as before.
  const started = useRef(0);
  useEffect(() => {
    started.current = Date.now();
  }, []);

  const update = useCallback((patch: Partial<Answers>) => {
    setAnswers((prev) => ({ ...prev, ...patch }));
  }, []);

  const toggleDoc = useCallback((doc: DocumentValue) => {
    setAnswers((prev) => {
      const q1 = prev.q1.includes(doc) ? prev.q1.filter((d) => d !== doc) : [...prev.q1, doc];
      // The "worst one" question hides without a document, and its answer goes with it.
      return { ...prev, q1, worst: q1.length === 0 ? "" : prev.worst };
    });
  }, []);

  const toggle = useCallback((value: HappenedValue) => {
    setAnswers((prev) => ({ ...prev, q2: toggleHappened(prev.q2, value) }));
  }, []);

  const payload = useCallback(
    (all: Answers, placement: Placement | undefined, website: string) => ({
      ...all,
      palette,
      themeOverride: isOverride(window.location.search, palette),
      utm: browserUtm(),
      website,
      elapsedMs: Date.now() - started.current,
      ...(placement ? { placement } : {}),
    }),
    [palette],
  );

  const check = useCallback(() => {
    const result = surveySchema.safeParse(payload(answers, undefined, ""));
    return result.success ? {} : fieldErrors(result.error);
  }, [answers, payload]);

  const send = useCallback(
    async (placement: Placement, website: string, last: Partial<Answers> = {}) => {
      const all = { ...answers, ...last };
      const body = payload(all, placement, website);
      const valid = surveySchema.safeParse(body);
      if (!valid.success) {
        return { ok: false as const, message: CHECK_ANSWERS, fields: fieldErrors(valid.error) };
      }
      const result = await postJson("/api/survey", body);
      if (!result.ok)
        return { ok: false as const, message: result.message, fields: result.fields ?? {} };
      setAnswers(all);
      setSent({ placement, withEmail: all.email.trim() !== "" });
      return { ok: true as const };
    },
    [answers, payload],
  );

  const value = useMemo(
    () => ({ palette, answers, update, toggleDoc, toggleHappened: toggle, check, sent, send }),
    [palette, answers, update, toggleDoc, toggle, check, sent, send],
  );
  return <BridgeContext.Provider value={value}>{children}</BridgeContext.Provider>;
}

export function useBridge(): Bridge {
  const bridge = useContext(BridgeContext);
  if (!bridge) throw new Error("useBridge must be used inside <SurveyBridge>");
  return bridge;
}
