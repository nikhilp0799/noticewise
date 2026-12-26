/**
 * Every sentence on the page, in one place.
 *
 * The privacy wording follows the README architecture (2026-12-17, option (a) of the
 * landing-page plan): the phone sends the photo to servers we run, so the page promises
 * that letters never go to an outside AI company. It does not say they never leave the
 * phone, and it does not say the app works offline. Change it here if the architecture
 * changes.
 */

export const NAV = [
  { href: "#how", label: "How it works" },
  { href: "#privacy", label: "Privacy" },
  { href: "#pricing", label: "Pricing" },
  { href: "#faq", label: "FAQ" },
] as const;

export const TALK_HREF = "#talk-to-us";
/** "Join early access" and the pricing link go to the survey card in the hero. */
export const SURVEY_HREF = "#hero-survey";

export const HERO = {
  badge: "In development",
  headline: ["Understand any letter.", "Catch mistakes before you send a form."],
  subhead:
    "noticewise reads a confusing letter with you, tells you in plain words what it means and what to do next, and helps you get the form right. Your letters never go to an outside AI company.",
  cta: "Join early access",
  secondary: "See it read a letter",
  /** Next to the main call to action; the privacy section says what each one means. */
  trust: [
    "Never sent to an outside AI company",
    "Not kept by default",
    "You can cover your name and still get an answer",
  ],
  status:
    "noticewise is still being built, so the app isn't available yet. Tell us what would help, and we'll build that first.",
  pollQuestion: "Which of these stressed you this year?",
  pollHint: "Tick any, then Next. About 45 seconds, and your answers are anonymous.",
};

export const XRAY = {
  eyebrow: "Letter X-ray",
  title: "See what a letter is really asking",
  lead: "This is the kind of letter noticewise is being built to read. Turn on the X-ray to see what it would point out.",
  sample: "Sample letter, made up for this page. The State of Westmark doesn't exist.",
  demo: "The notes are written by hand to show the idea. They aren't output from the app.",
  on: "Show what matters",
  off: "Hide the notes",
  placeholder: "Turn on the X-ray to see 8 things this letter wants you to notice.",
  showInLetter: "Show in letter",
  keyboard: "Tip: use Tab to move between highlights, Enter to open a note, Escape to go back.",
  /** The "By when" note's reminder button (its label is built from the letter's dates). */
  reminder: {
    title: "Reminders come with early access",
    body: "noticewise is still being built, so it can't send reminders yet. Leave your email and we'll write when you can try it.",
  },
};

/** The small early-access form that opens from "Remind me" and from a planned price. */
export const EARLY_ACCESS = {
  label: "Email for early access",
  hint: "We keep only your email, on its own, and delete it when early access opens, or after 12 months at the latest.",
  submit: "Join early access",
  sending: "Sending…",
  thanks: "You're on the list. We'll email you when early access opens.",
  already: "You're on the list already.",
};

export const HOW = {
  eyebrow: "How it will work",
  title: "Three steps, in your own words",
  steps: [
    {
      icon: "camera",
      title: "Snap a photo",
      body: "Take a picture of the letter, even folded or in bad light.",
    },
    {
      icon: "chat",
      title: "Ask in your language",
      body: "Ask out loud or type. English and Spanish first.",
    },
    {
      icon: "check",
      title: "Know exactly what to do",
      body: "Get the deadline, what to send and a checklist, with every date and amount pointed out on your letter.",
    },
  ],
} as const;

export const CATCHES = {
  eyebrow: "What it's built to catch",
  title: "The things that cost people money and coverage",
  items: [
    [
      "Deadlines and hidden deadline rules",
      "“30 days from the date of this notice”, not from the day it arrived.",
    ],
    ["Consequences", "What happens if you don't respond, and when."],
    ["Money", "Amounts, premiums and what changes them."],
    ["Silence-means-yes clauses", "“If we don't hear from you, we'll assume you agree.”"],
    ["Rights given up quietly", "A line that waives a right in passing."],
    ["Short appeal windows", "How long you have to say they got it wrong."],
    ["Missing information", "A form that should be enclosed but isn't."],
    ["Scam warning signs", "Pressure, odd ways to pay, contact details that don't match."],
  ] as const,
};

export const PRIVACY = {
  eyebrow: "Privacy",
  title: "Private by design",
  lead: "These are design goals for an app in development, not audited guarantees. We'll publish how we test them before anyone uses the app with a real letter.",
  items: [
    {
      title: "Your letters never go to an outside AI company",
      body: "The models that read your letter run on computers we operate, not on a third-party AI service.",
    },
    {
      title: "Not kept by default",
      body: "A letter is read to answer you, and isn't stored unless you ask us to keep it.",
    },
    {
      title: "No ads. Never sold.",
      body: "We make money from the app, never from your data.",
    },
    {
      title: "You stay in control",
      body: "noticewise explains and prepares. It never sends anything on your behalf.",
    },
  ],
  honest:
    "One honest note: to read a photo, the app sends it from your phone to our servers. It isn't processed on your phone.",
};

export const PRICING = {
  eyebrow: "Planned pricing",
  title: "Free to start",
  label: "Planned pricing, not final",
  headline: "Checking a letter is free.",
  detail: "If it needs action, get the full plan, deadline reminder and help with your reply.",
  option: "One option we're considering",
  /** Each visitor sees one of these at random (the planned-price test). */
  offers: {
    case_pass: {
      name: "Case pass",
      what: "This letter + its follow-up letters for 7 days",
      price: "about $5",
    },
    pack_3: { name: "3-letter pack", what: "Never expires", price: "about $9" },
  },
  choose: (name: string) => `Choose ${name}`,
  /** What a click on a price option opens: the truth, then early access. */
  notLive: {
    title: "Payment isn't live yet",
    body: "noticewise is still being built, so there's nothing to buy and nothing is charged. Thanks for telling us which option you'd pick: we counted the click, with nothing that identifies you. Leave your email and we'll write when early access opens.",
  },
  ask: "Tell us what feels fair in the survey",
};

export const SURVEY = {
  eyebrow: "Survey",
  title: "Help us build the right thing",
  lead: "Six quick questions, mostly taps. About 45 seconds. Your answers are anonymous.",
  q1: { legend: "1. Which documents stressed you this year?", hint: "Tick any." },
  q2: { legend: "2. What happened?", hint: "Tick any." },
  q3: {
    legend:
      "3. Would you use an app like this if your letters never went to an outside AI company?",
  },
  q4: { legend: "4. What feels fair to pay?" },
  q5: {
    label: "5. The worst one, in one sentence (optional)",
    hint: "Please leave out names, case numbers and account numbers.",
  },
  q6: {
    label: "Email for early access (optional)",
    hint: "We'll write when you can try it. Stored apart from your answers, and deleted when early access opens, or after 12 months at the latest.",
  },
  required: "required",
  submit: "Send my answers",
  sending: "Sending…",
  thanks: "Thank you! Your answers are in.",
  thanksEmail: "We'll email you when early access opens.",
  alreadyAnswered: "Thanks, you've already answered.",
};

/** The bottom survey's questions without their numbers: the hero card shows "2 of 6". */
const unnumbered = (text: string) => text.replace(/^\d+\.\s*/, "");

/** The survey card in the hero: the same questions, one per step. */
export const HERO_SURVEY = {
  /** For screen readers; the bottom section keeps the survey's own title. */
  title: "Quick survey, one question at a time",
  progress: (step: number, total: number) => `${step} of ${total}`,
  announce: (step: number, total: number) => `Question ${step} of ${total}`,
  happened: { legend: unnumbered(SURVEY.q2.legend), hint: SURVEY.q2.hint },
  use: { legend: unnumbered(SURVEY.q3.legend), hint: "Tap one." },
  pay: { legend: unnumbered(SURVEY.q4.legend), hint: "Tap one." },
  worst: { label: unnumbered(SURVEY.q5.label), hint: SURVEY.q5.hint },
  email: {
    label: SURVEY.q6.label,
    hint: SURVEY.q6.hint,
    skip: "Skip sends your answers without an email.",
  },
  next: "Next",
  back: "Back",
  skip: "Skip",
  xray: "See it read a letter",
};

export const TALK = {
  line: "Investor, partner or organization helping people with paperwork?",
  cta: "Talk to us",
  title: "Talk to us",
  lead: "Tell us who you are and what you'd like to ask. We read every message.",
  kind: "Who are you?",
  message: "Your first question or message",
  name: "Name",
  email: "Email",
  organization: "Organization or link (optional)",
  consent:
    "We'll only use this to reply to you. You can ask us to delete it through this same form. We delete messages 12 months after they arrive.",
  submit: "Send message",
  sending: "Sending…",
  thanks: "Thanks, your message is in. We'll reply to the email you gave.",
};

export const FAQ = {
  title: "Questions",
  items: [
    {
      q: "Is this legal advice?",
      a: "No. noticewise explains a letter and flags what to watch for. It isn't a lawyer and doesn't decide anything for you. For high-stakes letters, like an eviction, a court date or losing benefits, it will point you to free legal help.",
      link: {
        href: "https://www.lawhelp.org/",
        text: "Find free legal aid near you at LawHelp.org",
      },
    },
    {
      q: "Why not just use ChatGPT?",
      a: "Because noticewise is being built for exactly this kind of letter. Every answer shows the line of your letter it comes from, so you can check it. The deadline math is shown step by step. Traps, like a clause where silence counts as a yes, are flagged. It reminds you before the deadline and helps with your reply. Your letters never go to an outside AI company. And checking a letter is free.",
    },
    {
      q: "Is my data safe?",
      a: "That's what it's designed for: your letters never go to an outside AI company, aren't kept by default, and are never sold or used for ads. The app is still in development, so these are commitments we're building toward, not audited guarantees. This page's survey is anonymous: the privacy notice below says exactly what it stores.",
    },
    {
      q: "What does it cost?",
      a: "The plan we're testing: checking a letter is free. If it needs action, you'd pay for the full plan, a deadline reminder and help with your reply. Prices aren't set and nothing can be bought yet. The survey asks what feels fair.",
    },
    {
      q: "When can I use it?",
      a: "Not yet: noticewise is in development. Leave your email in the survey and we'll write once early access opens.",
    },
  ],
};

export const FOOTER = {
  title: "Privacy notice for this page",
  items: [
    [
      "What the survey stores",
      "Your answers, which colour version of this page you saw, which link brought you here (for example a LinkedIn post or a flyer) and when you answered. The answers are anonymous. Anything in your one-sentence answer that looks like an email, phone or account number is removed before it's saved.",
    ],
    [
      "Early-access email",
      "From the survey, or from the early-access box that opens under “Remind me” or a planned price. Stored on its own, with nothing linking it to your answers or to which button you pressed. Deleted when early access opens, or 12 months after you gave it, whichever comes first.",
    ],
    [
      "Button counts",
      "When you press “Remind me” or choose a planned price, we add one to that button's count for the day. Nothing else is recorded with it.",
    ],
    [
      "Talk to us",
      "Your message, name, email and organization, used only to reply to you. Deleted 12 months after it arrives.",
    ],
    [
      "Never stored",
      "Your IP address, browser details or anything that identifies your device. Our host, Vercel, sees IP addresses in order to deliver the page, as every host does; we don't keep them.",
    ],
    [
      "Two cookies",
      "nw_palette remembers which of three colour versions you were shown, and nw_offer which of two planned prices, each for 90 days. No other cookies and no ad trackers. Visit statistics are cookie-free (Vercel Web Analytics).",
    ],
    [
      "Questions or deletion",
      "Use the Talk to us form. We can delete an email you gave us. Survey answers are anonymous, so we can't find yours to delete.",
    ],
  ] as const,
  bottom: "noticewise is in development. It is not legal advice.",
};
