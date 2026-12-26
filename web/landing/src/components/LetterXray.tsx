"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";

import { XRAY } from "@/content/copy";
import {
  CARDS,
  LETTER,
  REMIND_LABEL,
  marksInOrder,
  type CardId,
  type MarkTone,
  type Segment,
} from "@/content/sample-letter";
import { EarlyAccessBox } from "./EarlyAccessBox";
import { Icon } from "./Icon";
import { scrollBehaviour } from "./motion";
import { Section } from "./ui";

const TONE: Record<MarkTone, string> = {
  act: "bg-mark-act",
  time: "bg-mark-time",
  risk: "bg-mark-risk",
  missing: "bg-mark-missing",
};

const ORDER = marksInOrder().map((m) => m.card);
const NUMBER = Object.fromEntries(ORDER.map((id, i) => [id, i + 1])) as Record<CardId, number>;
const CARD = Object.fromEntries(CARDS.map((c) => [c.id, c])) as Record<
  CardId,
  (typeof CARDS)[number]
>;

/**
 * The sample letter with its highlights. With the X-ray on, each highlight is a button
 * (Tab moves through them in reading order). Enter or Space opens its note and moves focus
 * there; Escape goes back to the highlight. Motion is CSS transitions only, switched off
 * under prefers-reduced-motion (globals.css).
 */
export function LetterXray() {
  const [on, setOn] = useState(false);
  const [active, setActive] = useState<CardId | null>(null);
  const marks = useRef(new Map<CardId, HTMLElement>());
  const cards = useRef(new Map<CardId, HTMLElement>());

  function open(id: CardId) {
    setActive(id);
    const card = cards.current.get(id);
    card?.focus({ preventScroll: true });
    card?.scrollIntoView({ behavior: scrollBehaviour(), block: "nearest" });
  }

  function back(id: CardId) {
    setActive(null);
    const mark = marks.current.get(id);
    mark?.focus({ preventScroll: true });
    mark?.scrollIntoView({ behavior: scrollBehaviour(), block: "nearest" });
  }

  // Escape inside a note goes back to its highlight. Listened for on the list, since the
  // notes themselves are not controls.
  const list = useRef<HTMLOListElement>(null);
  const backRef = useRef(back);
  useEffect(() => {
    backRef.current = back;
  });
  useEffect(() => {
    const el = list.current;
    if (!el) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      // Not while typing in the reminder's email box.
      if ((e.target as Element | null)?.closest?.("form")) return;
      const id = (e.target as Element | null)?.closest("[data-note]")?.getAttribute("data-note");
      if (!id) return;
      e.preventDefault();
      backRef.current(id as CardId);
    };
    el.addEventListener("keydown", onKey);
    return () => el.removeEventListener("keydown", onKey);
  }, [on]);

  function render(parts: Segment[]): ReactNode {
    return parts.map((part, i) => {
      if (typeof part === "string") return <span key={i}>{part}</span>;
      const card = CARD[part.card];
      const n = NUMBER[part.card];
      const lit = on ? TONE[card.tone] : "bg-transparent";
      const delay = { transitionDelay: on ? `${(n - 1) * 70}ms` : "0ms" };
      if (!on) {
        return (
          <span
            key={i}
            className={`rounded-md transition-colors duration-500 ${lit}`}
            style={delay}
          >
            {part.text}
          </span>
        );
      }
      return (
        <mark
          key={i}
          className={`rounded-md px-0.5 text-text transition-colors duration-500 [box-decoration-break:clone] ${lit} ${
            active === part.card ? "ring-2 ring-focus" : ""
          }`}
          style={delay}
        >
          {/* A span, not a <button>: browsers lay buttons out as inline blocks, so a long
              phrase could not wrap with the sentence around it. */}
          <span
            role="button"
            tabIndex={0}
            ref={(el) => {
              if (el) marks.current.set(part.card, el);
              else marks.current.delete(part.card);
            }}
            aria-describedby={`note-${part.card}-label`}
            aria-controls={`note-${part.card}`}
            aria-expanded={active === part.card}
            onClick={() => open(part.card)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                open(part.card);
              }
            }}
            className="cursor-pointer rounded-md text-left [font:inherit] decoration-2 underline-offset-4 [box-decoration-break:clone] hover:underline"
          >
            {part.text}
            <span
              aria-hidden="true"
              className="ml-1 inline-grid h-5 min-w-5 place-items-center rounded-full bg-brand-strong px-1 align-text-top text-xs font-bold text-on-brand"
            >
              {n}
            </span>
          </span>
        </mark>
      );
    });
  }

  return (
    <Section id="xray" eyebrow={XRAY.eyebrow} title={XRAY.title} lead={XRAY.lead}>
      <div className="flex flex-wrap items-center gap-4">
        <button
          type="button"
          aria-pressed={on}
          onClick={() => {
            setOn((v) => !v);
            setActive(null);
          }}
          className="inline-flex min-h-12 items-center gap-3 rounded-full border-2 border-brand-strong bg-surface px-5 py-2 font-bold text-brand-strong shadow-soft"
        >
          <span
            aria-hidden="true"
            className={`relative h-6 w-11 rounded-full transition-colors ${on ? "bg-brand-strong" : "bg-border"}`}
          >
            <span
              className={`absolute top-1 left-1 h-4 w-4 rounded-full bg-surface transition-transform ${on ? "translate-x-5" : ""}`}
            />
          </span>
          {on ? XRAY.off : XRAY.on}
        </button>
        <p className="text-sm text-muted">{XRAY.keyboard}</p>
      </div>

      <div className="mt-8 grid gap-8 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)] lg:items-start">
        <figure className="m-0">
          <figcaption className="mb-3 text-sm text-muted">
            <strong className="text-text">{XRAY.sample}</strong> {XRAY.demo}
          </figcaption>
          <article
            aria-label="Sample letter"
            className="rounded-2xl border border-border/40 bg-surface p-5 text-[0.95rem] leading-relaxed shadow-lift sm:p-8"
          >
            <div className="flex items-start justify-between gap-4 border-b border-border/40 pb-4">
              <div className="flex items-center gap-3">
                <span
                  aria-hidden="true"
                  className="grid h-11 w-11 shrink-0 place-items-center rounded-full border-2 border-text text-sm font-bold"
                >
                  WM
                </span>
                <div>
                  <p className="text-xs font-bold tracking-wide uppercase">{LETTER.state}</p>
                  <p className="font-bold">{LETTER.agency}</p>
                  <p className="text-xs text-muted">{LETTER.office}</p>
                </div>
              </div>
            </div>
            <div className="mt-4 flex flex-wrap justify-between gap-4 text-sm">
              <address className="not-italic">
                {LETTER.recipient.map((line) => (
                  <span key={line} className="block">
                    {line}
                  </span>
                ))}
              </address>
              <dl className="grid grid-cols-[auto_auto] gap-x-3">
                {LETTER.meta.map(([k, v]) => (
                  <div key={k} className="contents">
                    <dt className="text-muted">{k}</dt>
                    <dd className="font-semibold">{v}</dd>
                  </div>
                ))}
              </dl>
            </div>
            <p className="mt-5 rounded-lg border-2 border-text px-3 py-2 font-bold">
              {LETTER.banner}
            </p>
            <div className="mt-4 space-y-3">{groupBlocks()}</div>
          </article>
        </figure>

        <div className="lg:sticky lg:top-24">
          {on ? (
            <ol ref={list} aria-label="What this letter wants you to notice" className="grid gap-3">
              {ORDER.map((id, i) => {
                const card = CARD[id];
                return (
                  <li key={id} className="nw-rise" style={{ animationDelay: `${i * 60}ms` }}>
                    <article
                      id={`note-${id}`}
                      ref={(el) => {
                        if (el) cards.current.set(id, el);
                        else cards.current.delete(id);
                      }}
                      tabIndex={-1}
                      aria-labelledby={`note-${id}-label note-${id}-title`}
                      data-note={id}
                      className={`rounded-2xl border-l-8 bg-surface p-4 shadow-soft transition ${
                        active === id ? "border-brand-strong ring-2 ring-focus" : "border-border"
                      }`}
                    >
                      <p
                        id={`note-${id}-label`}
                        className="flex items-center gap-2 text-sm font-bold"
                      >
                        <span
                          aria-hidden="true"
                          className={`grid h-6 min-w-6 place-items-center rounded-full px-1 text-xs ${TONE[card.tone]}`}
                        >
                          {i + 1}
                        </span>
                        {card.label}
                      </p>
                      <h3 id={`note-${id}-title`} className="mt-1 text-lg font-bold">
                        {card.title}
                      </h3>
                      <p className="mt-1 text-muted">{card.body}</p>
                      {card.steps ? (
                        <ol
                          aria-label="The deadline, step by step"
                          className="mt-2 grid gap-1 rounded-xl bg-surface-alt p-3 font-semibold tabular-nums"
                        >
                          {card.steps.map((step) => (
                            <li key={step}>{step}</li>
                          ))}
                        </ol>
                      ) : null}
                      {id === "deadline" ? (
                        <div className="mt-3">
                          <EarlyAccessBox
                            id="reminder-box"
                            level={4}
                            target="reminder"
                            trigger={
                              <>
                                <Icon name="clock" className="h-5 w-5" />
                                {REMIND_LABEL}
                              </>
                            }
                            triggerClass="inline-flex min-h-11 items-center gap-2 rounded-full border-2 border-brand-strong bg-surface px-4 py-2 text-left font-semibold text-brand-strong"
                            title={XRAY.reminder.title}
                            body={XRAY.reminder.body}
                          />
                        </div>
                      ) : null}
                      <button
                        type="button"
                        onClick={() => back(id)}
                        className="mt-2 text-sm font-semibold text-brand-strong underline underline-offset-4"
                      >
                        {XRAY.showInLetter}
                      </button>
                    </article>
                  </li>
                );
              })}
            </ol>
          ) : (
            <p className="rounded-2xl border-2 border-dashed border-border bg-surface p-6 text-muted">
              {XRAY.placeholder}
            </p>
          )}
        </div>
      </div>
    </Section>
  );

  /** Paragraphs, with list items grouped into lists and page 2's rows into a table. */
  function groupBlocks(): ReactNode[] {
    const out: ReactNode[] = [];
    let list: ReactNode[] = [];
    let rows: ReactNode[] = [];
    const flush = () => {
      if (list.length)
        out.push(
          <ul key={`ul-${out.length}`} className="list-disc space-y-1 pl-6">
            {list}
          </ul>,
        );
      if (rows.length)
        out.push(
          <dl key={`dl-${out.length}`} className="grid grid-cols-[1fr_auto] gap-x-6 gap-y-1">
            {rows}
          </dl>,
        );
      list = [];
      rows = [];
    };
    LETTER.blocks.forEach((b, i) => {
      if (b.type === "li") {
        list.push(<li key={i}>{render(b.parts)}</li>);
        return;
      }
      if (b.type === "row") {
        rows.push(
          <div key={i} className="contents">
            <dt>{b.label}</dt>
            <dd className="text-right font-semibold">{render(b.parts)}</dd>
          </div>,
        );
        return;
      }
      flush();
      if (b.type === "h")
        out.push(
          <h3 key={i} className="pt-2 font-bold">
            {b.text}
          </h3>,
        );
      else if (b.type === "page")
        out.push(
          <p
            key={i}
            className="mt-4 border-t-2 border-dashed border-border/60 pt-4 text-center text-xs text-muted"
          >
            {b.text}
          </p>,
        );
      else out.push(<p key={i}>{render(b.parts)}</p>);
    });
    flush();
    return out;
  }
}
