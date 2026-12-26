/**
 * The Letter X-ray's sample notice. It follows our synthetic Westmark renewal letter
 * (data/templates/coverage_renewal_request/layout_a_letter) with made-up values: the
 * State of Westmark, its towns and this person do not exist, and 555-01xx numbers are
 * reserved for fiction. Three sentences are added for the page and are not in the
 * template: the "30 days from the date of this notice" rule, the "we will assume you
 * agree" clause, and the enclosed Form HC-210 that is missing.
 *
 * Each highlight's text is the exact phrase its card explains; a test checks that every
 * card has exactly one highlight and the other way round.
 */

export type MarkTone = "act" | "time" | "risk" | "missing";

export type CardId =
  "act" | "missing" | "deadline" | "respond" | "ignore" | "trap" | "received" | "money";

export type Card = {
  id: CardId;
  tone: MarkTone;
  label: string;
  title: string;
  body: string;
  /** The deadline arithmetic, one step per line (the "By when" note only). */
  steps?: string[];
};

// ------------------------------------------------------------------ the deadline math

const MONTHS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
] as const;

/** "March 3": month and day, in UTC, without Intl so server and browser always agree. */
export function monthDay(d: Date): string {
  return `${MONTHS[d.getUTCMonth()] as string} ${d.getUTCDate()}`;
}

export function addDays(d: Date, days: number): Date {
  return new Date(d.getTime() + days * 86_400_000);
}

export function daysBetween(from: Date, to: Date): number {
  return Math.round((to.getTime() - from.getTime()) / 86_400_000);
}

/**
 * The "By when" note's arithmetic, from the letter's own date and rule. `reached` is an
 * example arrival date, and `remindBefore` the reminder the demo offers.
 */
export const DEADLINE = {
  dated: new Date(Date.UTC(2027, 2, 3)),
  days: 30,
  reached: new Date(Date.UTC(2027, 2, 9)),
  remindBefore: 5,
} as const;

export const DUE = addDays(DEADLINE.dated, DEADLINE.days);

/** "Notice dated March 3", "+ 30 days = April 2", "If it reached you March 9, you have 24
 * days." */
export const DEADLINE_STEPS = [
  `Notice dated ${monthDay(DEADLINE.dated)}`,
  `+ ${DEADLINE.days} days = ${monthDay(DUE)}`,
  `If it reached you ${monthDay(DEADLINE.reached)}, you have ${daysBetween(DEADLINE.reached, DUE)} days.`,
];

/** The X-ray's reminder button: "Remind me 5 days before April 2". */
export const REMIND_LABEL = `Remind me ${DEADLINE.remindBefore} days before ${monthDay(DUE)}`;

export type Segment = string | { card: CardId; text: string };
export type Block =
  | { type: "h"; text: string }
  | { type: "p"; parts: Segment[] }
  | { type: "li"; parts: Segment[] }
  | { type: "row"; label: string; parts: Segment[] }
  | { type: "page"; text: string };

export const LETTER = {
  state: "State of Westmark",
  agency: "Westmark Department of Health Coverage",
  office: "Brennick Service Center · 41 Mill Street · Brennick, WM 00231",
  recipient: ["Dana Okafor", "8695 Juniper Ave", "Hollin Bay, WM 00160"],
  meta: [
    ["Date", "March 3, 2027"],
    ["Case number", "WM-RN-18071659"],
    ["Letter ID", "REF6933632039"],
  ] as const,
  banner: "Time to renew your Westmark Health Coverage",
  blocks: [
    { type: "p", parts: ["Dear Dana Okafor,"] },
    {
      type: "p",
      parts: [
        "It is time to renew your Westmark Health Coverage. We reviewed the information we already have, and ",
        { card: "act", text: "we need a few more items to decide if you can keep your coverage" },
        ".",
      ],
    },
    {
      type: "p",
      parts: [
        "Please complete and return ",
        { card: "missing", text: "the enclosed Form HC-210" },
        ", with copies of the items below, ",
        { card: "deadline", text: "within 30 days from the date of this notice" },
        ". If you mail them, the envelope must be postmarked by April 2, 2027.",
      ],
    },
    { type: "li", parts: ["Pay stubs for the last 30 days"] },
    { type: "li", parts: ["A utility bill dated in the last 60 days"] },
    { type: "h", text: "Ways to send them" },
    {
      type: "p",
      parts: [
        {
          card: "respond",
          text: "Upload them through your online account, mail copies to the address at the top of this letter, or bring them to the Brennick Service Center.",
        },
        " Please send copies, not originals. Write your case number on every page.",
      ],
    },
    { type: "h", text: "If we do not get the items in time" },
    {
      type: "p",
      parts: [
        { card: "ignore", text: "Your coverage could end on May 31, 2027." },
        " If that happens and you still need coverage, you can apply again at any time.",
      ],
    },
    {
      type: "p",
      parts: [
        {
          card: "trap",
          text: "If we do not hear from you by April 2, 2027, we will assume you agree with the information on page 2.",
        },
      ],
    },
    { type: "h", text: "If you think we made a mistake" },
    {
      type: "p",
      parts: [
        "You have the right to ask for a fair hearing. ",
        { card: "received", text: "We must receive your request by June 1, 2027." },
        " You can ask by phone, by mail or in person.",
      ],
    },
    { type: "p", parts: ["Questions? Call us at (800) 555-0142. TTY 711."] },
    { type: "page", text: "Page 2 of 2" },
    { type: "h", text: "Information we used" },
    { type: "row", label: "Household size", parts: ["3"] },
    { type: "row", label: "Monthly income", parts: ["$2,840.00"] },
    { type: "row", label: "Income limit", parts: ["$3,112.40"] },
    { type: "row", label: "Monthly premium", parts: [{ card: "money", text: "$56.80" }] },
  ] satisfies Block[] as Block[],
};

export const CARDS: Card[] = [
  {
    id: "act",
    tone: "act",
    label: "Do you need to act?",
    title: "Yes. This is a renewal.",
    body: "They need more papers to keep your coverage going. This isn't a letter you can file away.",
  },
  {
    id: "missing",
    tone: "missing",
    label: "Something missing",
    title: "Form HC-210 isn't in the envelope",
    body: "The letter says it's enclosed, but it isn't there. Call (800) 555-0142 and ask for it now: the 30 days keep running while you wait.",
  },
  {
    id: "deadline",
    tone: "time",
    label: "By when",
    title: "April 2, 2027",
    body: "Counted from the date printed on the letter, not from the day you got it:",
    steps: DEADLINE_STEPS,
  },
  {
    id: "respond",
    tone: "act",
    label: "How to respond",
    title: "Upload, mail or go in person",
    body: "Send copies, not originals, and write case number WM-RN-18071659 on every page. Mailed papers count if the postmark is by April 2.",
  },
  {
    id: "ignore",
    tone: "risk",
    label: "If you ignore it",
    title: "Your coverage could stop on May 31",
    body: "You could apply again, but there may be a gap when doctor visits and prescriptions aren't covered.",
  },
  {
    id: "trap",
    tone: "risk",
    label: "Hidden trap",
    title: "Silence counts as a yes",
    body: "If anything on page 2 is out of date, like your income or who lives with you, saying nothing locks in the old numbers.",
  },
  {
    id: "received",
    tone: "time",
    label: "A different deadline rule",
    title: "Received by, not postmarked by",
    body: "Your papers count by postmark, but a hearing request counts only when it arrives. Mail it a week early, or ask by phone.",
  },
  {
    id: "money",
    tone: "act",
    label: "Money involved",
    title: "$56.80 a month",
    body: "Your premium is based on a monthly income of $2,840.00. If your income has changed, say so when you reply: it can change what you pay.",
  },
];

/** The highlights in reading order. */
export function marksInOrder(blocks: Block[] = LETTER.blocks): { card: CardId; text: string }[] {
  return blocks.flatMap((b) =>
    "parts" in b
      ? b.parts.filter((p): p is { card: CardId; text: string } => typeof p !== "string")
      : [],
  );
}

/** The letter's full text, for checking that every highlight is in it word for word. */
export function letterText(blocks: Block[] = LETTER.blocks): string {
  return blocks
    .map((b) =>
      "parts" in b ? b.parts.map((p) => (typeof p === "string" ? p : p.text)).join("") : b.text,
    )
    .join("\n");
}
