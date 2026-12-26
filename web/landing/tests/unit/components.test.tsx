// @vitest-environment jsdom
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LetterXray } from "@/components/LetterXray";
import { ADVANCE_MS, HeroSurvey, stepsFor } from "@/components/HeroSurvey";
import { Survey, toggleHappened } from "@/components/Survey";
import { SurveyBridge, useBridge } from "@/components/SurveyBridge";
import { TalkToUs } from "@/components/TalkToUs";
import { Landing } from "@/components/Landing";
import {
  CARDS,
  DEADLINE,
  DUE,
  LETTER,
  REMIND_LABEL,
  addDays,
  daysBetween,
  letterText,
  marksInOrder,
  monthDay,
} from "@/content/sample-letter";
import { EARLY_ACCESS, FAQ, HERO, PRICING, XRAY } from "@/content/copy";
import { Pricing } from "@/components/Pricing";
import type { Offer } from "@/content/questions";

type Sent = { url: string; body: Record<string, unknown> };
let sent: Sent[] = [];
let reply: unknown = { ok: true };

beforeEach(() => {
  sent = [];
  reply = { ok: true };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      sent.push({ url, body: JSON.parse(String(init.body)) });
      if (reply instanceof Error) throw reply;
      return new Response(JSON.stringify(reply), { status: 200 });
    }),
  );
  window.history.replaceState(null, "", "/");
  window.sessionStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

function renderSurvey(palette: "harbor_sage" | "slate_teal" = "harbor_sage") {
  return render(
    <SurveyBridge palette={palette} offer="case_pass">
      <HeroSurvey />
      <Survey />
    </SurveyBridge>,
  );
}

/** The X-ray needs the page's shared state: its reminder joins early access. */
function renderXray() {
  return render(
    <SurveyBridge palette="harbor_sage" offer="case_pass">
      <LetterXray />
    </SurveyBridge>,
  );
}

function renderPricing(offer: Offer) {
  return render(
    <SurveyBridge palette="slate_teal" offer={offer}>
      <Pricing offer={offer} />
    </SurveyBridge>,
  );
}

/** The bottom section's form, and the hero card. */
const bottom = () => within(document.getElementById("survey-form") as HTMLElement);
const hero = () => within(document.getElementById("hero-survey") as HTMLElement);
const q = (name: string) => bottom().getByRole("checkbox", { name: new RegExp(name) });

describe("survey branching", () => {
  it("shows Q5 only once Q1 has an answer, and clears it when Q1 empties", async () => {
    const user = userEvent.setup();
    renderSurvey();
    expect(bottom().queryByLabelText(/The worst one/)).toBeNull();
    expect(bottom().getByLabelText(/^5\. Email for early access/)).toBeTruthy();

    await user.click(q("Tax forms"));
    const worst = bottom().getByLabelText(/The worst one/);
    expect(bottom().getByLabelText(/^6\. Email for early access/)).toBeTruthy();
    await user.type(worst, "IRS notice");
    await user.click(q("Tax forms"));
    expect(bottom().queryByLabelText(/The worst one/)).toBeNull();
    await user.click(q("Tax forms"));
    expect((bottom().getByLabelText(/The worst one/) as HTMLTextAreaElement).value).toBe("");
  });

  it("makes 'Nothing went wrong' exclusive", async () => {
    expect(toggleHappened(["ignored", "paid_more"], "nothing_wrong")).toEqual(["nothing_wrong"]);
    expect(toggleHappened(["nothing_wrong"], "ignored")).toEqual(["ignored"]);
    expect(toggleHappened(["ignored"], "ignored")).toEqual([]);
    const user = userEvent.setup();
    renderSurvey();
    await user.click(q("Missed a deadline"));
    await user.click(q("Nothing went wrong"));
    expect((q("Missed a deadline") as HTMLInputElement).checked).toBe(false);
    expect((q("Nothing went wrong") as HTMLInputElement).checked).toBe(true);
  });

  it("points at the first missing answer instead of sending", async () => {
    const user = userEvent.setup();
    renderSurvey();
    await user.click(bottom().getByRole("button", { name: "Send my answers" }));
    expect(sent).toEqual([]);
    expect(bottom().getByRole("alert").textContent).toMatch(/check the highlighted/);
    expect(bottom().getByText("Please choose yes, maybe or no.")).toBeTruthy();
    expect(bottom().getByText("Please choose what feels fair.")).toBeTruthy();
    expect(document.activeElement).toBe(bottom().getByRole("radio", { name: "Yes" }));
    expect(bottom().getByRole("radio", { name: "Yes" }).getAttribute("aria-invalid")).toBe("true");
  });

  it("sends the answers with the palette, the override flag and the tab's UTM tags", async () => {
    window.history.replaceState(
      null,
      "",
      "/?theme=slate_teal&utm_source=Reddit&utm_campaign=r+benefits",
    );
    const user = userEvent.setup();
    renderSurvey("slate_teal");
    await user.click(q("Benefit notices"));
    await user.click(bottom().getByRole("radio", { name: "Maybe" }));
    await user.click(bottom().getByRole("radio", { name: "Pay per use" }));
    await user.type(bottom().getByLabelText(/Email for early access/), "me@example.org");
    await user.click(bottom().getByRole("button", { name: "Send my answers" }));

    expect(sent).toHaveLength(1);
    expect(sent[0]?.url).toBe("/api/survey");
    expect(sent[0]?.body).toMatchObject({
      q1: ["benefits"],
      q2: [],
      q3: "maybe",
      q4: "pay_per_use",
      email: "me@example.org",
      palette: "slate_teal",
      themeOverride: true,
      utm: { source: "reddit", medium: null, campaign: "r_benefits" },
      website: "",
      placement: "bottom",
    });
    expect(typeof sent[0]?.body.elapsedMs).toBe("number");
    const thanks = await screen.findByRole("status");
    expect(thanks.textContent).toMatch(/Thank you!.*email you when early access opens/);
    expect(document.activeElement).toBe(thanks);
    // The hero card no longer asks: it says the survey is already answered.
    expect(hero().getByText("Thanks, you've already answered.")).toBeTruthy();
    expect(hero().queryByRole("button", { name: "Next" })).toBeNull();
  });

  it("shows the server's answer when it refuses", async () => {
    reply = { ok: false, message: "That was quick!", fields: { q4: "Pick one" } };
    const user = userEvent.setup();
    renderSurvey();
    await user.click(bottom().getByRole("radio", { name: "No" }));
    await user.click(bottom().getByRole("radio", { name: "Only if it's free" }));
    await user.click(bottom().getByRole("button", { name: "Send my answers" }));
    expect((await screen.findByRole("alert")).textContent).toBe("That was quick!");
    expect(screen.getByText("Pick one")).toBeTruthy();
  });

  it("says so when the network fails", async () => {
    reply = new Error("offline");
    const user = userEvent.setup();
    renderSurvey();
    await user.click(bottom().getByRole("radio", { name: "No" }));
    await user.click(bottom().getByRole("radio", { name: "Only if it's free" }));
    await user.click(bottom().getByRole("button", { name: "Send my answers" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/couldn't reach the server/);
  });

  it("needs the bridge", () => {
    const Lonely = () => {
      useBridge();
      return null;
    };
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    expect(() => render(<Lonely />)).toThrow(/inside <SurveyBridge>/);
  });
});

describe("hero survey card", () => {
  const next = () => hero().getByRole("button", { name: "Next" });
  const progress = (text: string) => expect(hero().getByText(text, { exact: true })).toBeTruthy();
  const focusedId = () => (document.activeElement as HTMLElement | null)?.id;
  const heroBox = (name: string) => hero().getByRole("checkbox", { name: new RegExp(name) });
  const heroRadio = (name: string) => hero().getByRole("radio", { name });

  it("shows the worst-one step only once a document is ticked", () => {
    expect(stepsFor(0)).toEqual(["docs", "happened", "use", "pay", "email"]);
    expect(stepsFor(2)).toEqual(["docs", "happened", "use", "pay", "worst", "email"]);
  });

  it("ticks a document in place, shared with the bottom section, and scrolls nowhere", async () => {
    const scroll = vi.spyOn(Element.prototype, "scrollIntoView");
    const user = userEvent.setup();
    renderSurvey();
    progress("1 of 5");
    await user.click(heroBox("Tax forms"));
    expect((heroBox("Tax forms") as HTMLInputElement).checked).toBe(true);
    expect((q("Tax forms") as HTMLInputElement).checked).toBe(true); // one shared state
    progress("1 of 6");
    expect(scroll).not.toHaveBeenCalled();
    // The reverse: a tick in the bottom section shows in the card.
    await user.click(q("Legal papers"));
    expect((heroBox("Legal papers") as HTMLInputElement).checked).toBe(true);
  });

  it("moves one step at a time: focus goes to the question and the step is announced", async () => {
    const user = userEvent.setup();
    renderSurvey();
    expect(hero().queryByRole("button", { name: "Back" })).toBeNull();
    await user.click(next());
    expect(focusedId()).toBe("hero-happened-question");
    expect(hero().getByText("Question 2 of 5")).toBeTruthy();
    progress("2 of 5");
    // Steps not shown are out of reach.
    expect(hero().queryByRole("checkbox", { name: /Tax forms/ })).toBeNull();
    const docs = document.getElementById("hero-docs-question")?.closest("fieldset");
    expect(docs?.hasAttribute("inert")).toBe(true);
    await user.click(hero().getByRole("button", { name: "Back" }));
    expect(focusedId()).toBe("hero-docs-question");
    expect(hero().getByText("Question 1 of 5")).toBeTruthy();
  });

  it("moves on after one tap on a one-choice question, but not on arrow keys", async () => {
    const user = userEvent.setup();
    renderSurvey();
    await user.click(next());
    await user.click(next());
    expect(focusedId()).toBe("hero-use-question");
    await user.click(heroRadio("Maybe"));
    await waitFor(() => expect(focusedId()).toBe("hero-pay-question"));
    expect((bottom().getByRole("radio", { name: "Maybe" }) as HTMLInputElement).checked).toBe(true);

    // Back, then choose by keyboard: arrows move between the choices and stay on the step.
    await user.click(hero().getByRole("button", { name: "Back" }));
    heroRadio("Maybe").focus();
    await user.keyboard("{ArrowRight}");
    await new Promise((r) => setTimeout(r, ADVANCE_MS + 100));
    expect(
      document.getElementById("hero-use-question")?.closest("fieldset")?.hasAttribute("inert"),
    ).toBe(false);
    // Next (or Enter) moves on; tapping the answer already chosen does too.
    await user.click(next());
    expect(focusedId()).toBe("hero-pay-question");
    await user.click(hero().getByRole("button", { name: "Back" }));
    await user.click(hero().getByRole("radio", { checked: true }));
    await waitFor(() => expect(focusedId()).toBe("hero-pay-question"));
  });

  it("says what a required step needs instead of moving on", async () => {
    const user = userEvent.setup();
    renderSurvey();
    await user.click(next());
    await user.click(next());
    await user.click(next());
    expect(hero().getByText("Please choose yes, maybe or no.")).toBeTruthy();
    expect(document.activeElement).toBe(heroRadio("Yes"));
    expect(heroRadio("Yes").getAttribute("aria-invalid")).toBe("true");
    expect(focusedId()).not.toBe("hero-pay-question");
  });

  it("sends from the card with its placement, thanks there, and the bottom says it's done", async () => {
    const user = userEvent.setup();
    renderSurvey();
    await user.click(heroBox("Benefit notices"));
    await user.click(next());
    await user.click(heroBox("Missed a deadline"));
    await user.click(next());
    await user.click(heroRadio("Yes"));
    await waitFor(() => expect(focusedId()).toBe("hero-pay-question"));
    await user.click(heroRadio("About $5 a month"));
    await waitFor(() => expect(focusedId()).toBe("hero-worst-question"));
    progress("5 of 6");
    await user.type(hero().getByLabelText(/The worst one/), "Renewal form came late");
    await user.click(next());
    expect(focusedId()).toBe("hero-email-question");
    await user.type(hero().getByLabelText(/Email for early access/), "me@example.org");
    await user.click(hero().getByRole("button", { name: "Send my answers" }));

    expect(sent).toHaveLength(1);
    expect(sent[0]?.body).toMatchObject({
      q1: ["benefits"],
      q2: ["missed_deadline"],
      q3: "yes",
      q4: "about_5",
      worst: "Renewal form came late",
      email: "me@example.org",
      palette: "harbor_sage",
      website: "",
      placement: "hero",
    });
    expect(typeof sent[0]?.body.elapsedMs).toBe("number");
    const thanks = await hero().findByRole("status");
    expect(thanks.textContent).toMatch(/Thank you!.*email you when early access opens/);
    expect(document.activeElement).toBe(thanks);
    expect(hero().getByRole("link", { name: "See it read a letter" }).getAttribute("href")).toBe(
      "#xray",
    );
    expect(document.getElementById("survey-form")).toBeNull();
    expect(screen.getByText("Thanks, you've already answered.")).toBeTruthy();
  });

  it("skips the optional steps: Skip clears the worst one, and on the email step sends", async () => {
    const user = userEvent.setup();
    renderSurvey();
    await user.click(heroBox("Medical bills"));
    await user.click(next());
    await user.click(next());
    await user.click(heroRadio("No"));
    await waitFor(() => expect(focusedId()).toBe("hero-pay-question"));
    await user.click(heroRadio("Pay per use"));
    await waitFor(() => expect(focusedId()).toBe("hero-worst-question"));
    await user.type(hero().getByLabelText(/The worst one/), "Too long a story");
    await user.click(hero().getByRole("button", { name: "Skip" }));
    expect(focusedId()).toBe("hero-email-question");
    await user.type(hero().getByLabelText(/Email for early access/), "half@typed");
    const skip = hero().getByRole("button", { name: "Skip" });
    expect(skip.getAttribute("aria-describedby")).toBe("hero-skip-hint");
    await user.click(skip);
    expect(sent[0]?.body).toMatchObject({ worst: "", email: "", placement: "hero" });
    expect((await hero().findByRole("status")).textContent).not.toMatch(/email you/);
  });

  it("keeps the visitor on the email step when the address is refused", async () => {
    const user = userEvent.setup();
    renderSurvey();
    await user.click(next());
    await user.click(next());
    await user.click(heroRadio("Yes"));
    await waitFor(() => expect(focusedId()).toBe("hero-pay-question"));
    await user.click(heroRadio("A family plan"));
    await waitFor(() => expect(focusedId()).toBe("hero-email-question"));
    await user.type(hero().getByLabelText(/Email for early access/), "not-an-email");
    await user.keyboard("{Enter}");
    expect(sent).toEqual([]);
    expect(hero().getByText("That email address doesn't look right.")).toBeTruthy();
    expect(document.activeElement?.id).toBe("hero-email");
    expect(hero().getByRole("alert").textContent).toMatch(/check the highlighted/);
  });

  it("goes back to the step a server refusal names", async () => {
    reply = { ok: false, message: "That was quick!", fields: { q4: "Pick one" } };
    const user = userEvent.setup();
    renderSurvey();
    await user.click(next());
    await user.click(next());
    await user.click(heroRadio("Yes"));
    await waitFor(() => expect(focusedId()).toBe("hero-pay-question"));
    await user.click(heroRadio("About $3 a month"));
    await waitFor(() => expect(focusedId()).toBe("hero-email-question"));
    await user.click(hero().getByRole("button", { name: "Send my answers" }));
    await waitFor(() => expect(focusedId()).toBe("hero-pay-question"));
    expect(hero().getByText("Pick one")).toBeTruthy();
    expect(hero().getByRole("alert").textContent).toBe("That was quick!");
  });
});

describe("Letter X-ray", () => {
  it("has one highlight per note, each quoting the letter word for word", () => {
    const marks = marksInOrder();
    expect(marks.map((m) => m.card).sort()).toEqual(CARDS.map((c) => c.id).sort());
    expect(new Set(marks.map((m) => m.card)).size).toBe(marks.length);
    const text = letterText();
    for (const m of marks) expect(text).toContain(m.text);
    expect(text).toContain("30 days from the date of this notice");
    expect(text).toContain("we will assume you agree");
    expect(text).toContain("the enclosed Form HC-210");
  });

  it("reveals the notes, and works by keyboard alone", async () => {
    const user = userEvent.setup();
    renderXray();
    expect(screen.getByText(XRAY.placeholder)).toBeTruthy();
    const toggle = screen.getByRole("button", { name: XRAY.on });
    expect(toggle.getAttribute("aria-pressed")).toBe("false");

    toggle.focus();
    await user.keyboard("{Enter}");
    expect(toggle.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getAllByRole("article", { name: /^(?!Sample)/ })).toHaveLength(CARDS.length);

    // Tab reaches the highlights in reading order.
    await user.tab();
    const first = document.activeElement as HTMLButtonElement;
    expect(first.textContent).toMatch(/^we need a few more items/);
    await user.tab();
    expect((document.activeElement as HTMLElement).textContent).toMatch(
      /^the enclosed Form HC-210/,
    );

    // Enter opens its note; Escape goes back to the highlight.
    await user.keyboard("{Enter}");
    const note = document.getElementById("note-missing");
    expect(document.activeElement).toBe(note);
    const mark = screen.getByRole("button", { name: /the enclosed Form HC-210/ });
    expect(mark.getAttribute("aria-expanded")).toBe("true");
    await user.keyboard("{Escape}");
    expect(document.activeElement).toBe(mark);
    expect(mark.getAttribute("aria-expanded")).toBe("false");
    // Space opens it too, like any button; other keys do nothing.
    await user.keyboard("a");
    expect(document.activeElement).toBe(mark);
    await user.keyboard(" ");
    expect(document.activeElement).toBe(note);
    await user.keyboard("{Escape}");

    // "Show in letter" goes back too.
    await user.click(screen.getByRole("button", { name: /within 30 days/ }));
    const deadline = document.getElementById("note-deadline") as HTMLElement;
    await user.click(within(deadline).getByRole("button", { name: XRAY.showInLetter }));
    expect((document.activeElement as HTMLElement).textContent).toMatch(/^within 30 days/);

    // Escape elsewhere does nothing.
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: XRAY.off }));
    expect(screen.getByText(XRAY.placeholder)).toBeTruthy();
  });

  it("uses no motion when the visitor asks for less", async () => {
    window.matchMedia = vi.fn().mockReturnValue({ matches: true }) as never;
    const spy = vi.spyOn(Element.prototype, "scrollIntoView");
    const user = userEvent.setup();
    renderXray();
    await user.click(screen.getByRole("button", { name: XRAY.on }));
    await user.click(screen.getByRole("button", { name: /Your coverage could end/ }));
    expect(spy).toHaveBeenCalledWith({ behavior: "auto", block: "nearest" });
    window.matchMedia = vi.fn().mockReturnValue({ matches: false }) as never;
    await user.click(screen.getByRole("button", { name: /Your coverage could end/ }));
    expect(spy).toHaveBeenLastCalledWith({ behavior: "smooth", block: "nearest" });
  });
});

describe("the deadline math and the reminder", () => {
  it("works the deadline out from the letter's own date, step by step", () => {
    expect(LETTER.meta[0]).toEqual(["Date", "March 3, 2027"]);
    expect(letterText()).toContain("within 30 days from the date of this notice");
    expect(letterText()).toContain("postmarked by April 2, 2027");
    expect(monthDay(DUE)).toBe("April 2");
    expect(daysBetween(DEADLINE.reached, DUE)).toBe(24);
    expect(monthDay(addDays(DUE, -DEADLINE.remindBefore))).toBe("March 28");
    // Across a month end, and to the day.
    expect(monthDay(addDays(new Date(Date.UTC(2027, 0, 31)), 30))).toBe("March 2");
    const deadline = CARDS.find((c) => c.id === "deadline");
    expect(deadline?.steps).toEqual([
      "Notice dated March 3",
      "+ 30 days = April 2",
      "If it reached you March 9, you have 24 days.",
    ]);
    expect(`${deadline?.steps?.slice(0, 2).join(" ")}. ${deadline?.steps?.[2]}`).toBe(
      "Notice dated March 3 + 30 days = April 2. If it reached you March 9, you have 24 days.",
    );
    expect(REMIND_LABEL).toBe("Remind me 5 days before April 2");
  });

  it("shows the steps in the By when note, and Remind me opens early access", async () => {
    const user = userEvent.setup();
    renderXray();
    await user.click(screen.getByRole("button", { name: XRAY.on }));
    const note = within(document.getElementById("note-deadline") as HTMLElement);
    const steps = note.getByRole("list", { name: "The deadline, step by step" });
    expect(within(steps).getAllByRole("listitem")).toHaveLength(3);

    const remind = note.getByRole("button", { name: REMIND_LABEL });
    expect(remind.getAttribute("aria-expanded")).toBe("false");
    await user.click(remind);
    expect(remind.getAttribute("aria-expanded")).toBe("true");
    expect(document.activeElement?.textContent).toBe(XRAY.reminder.title);
    expect(document.activeElement?.tagName).toBe("H4");
    expect(sent).toEqual([{ url: "/api/click", body: { target: "reminder", review: false } }]);

    // Escape while typing stays in the box; elsewhere in the note it goes back.
    const email = note.getByLabelText(EARLY_ACCESS.label);
    await user.type(email, "not-an-email");
    await user.keyboard("{Escape}");
    expect(document.activeElement).toBe(email);

    await user.click(note.getByRole("button", { name: EARLY_ACCESS.submit }));
    expect(note.getByText("That email address doesn't look right.")).toBeTruthy();
    expect(document.activeElement).toBe(email);
    expect(sent).toHaveLength(1);

    await user.clear(email);
    await user.type(email, "dana@example.org");
    await user.click(note.getByRole("button", { name: EARLY_ACCESS.submit }));
    expect((await note.findByRole("status")).textContent).toBe(EARLY_ACCESS.thanks);
    expect(sent[1]?.url).toBe("/api/early-access");
    expect(sent[1]?.body).toMatchObject({ email: "dana@example.org", website: "" });
    expect(sent[1]?.body).not.toHaveProperty("target");

    // Closing and opening again is not counted twice in one page view.
    await user.click(remind);
    await user.click(remind);
    expect(sent.filter((s) => s.url === "/api/click")).toHaveLength(1);
    expect(note.getByRole("status").textContent).toBe(EARLY_ACCESS.thanks);
  });

  it("shows the server's refusal and keeps the form", async () => {
    reply = { ok: false, message: "You've sent a few of these already." };
    const user = userEvent.setup();
    renderXray();
    await user.click(screen.getByRole("button", { name: XRAY.on }));
    await user.click(screen.getByRole("button", { name: REMIND_LABEL }));
    await user.type(screen.getByLabelText(EARLY_ACCESS.label), "dana@example.org");
    await user.click(screen.getByRole("button", { name: EARLY_ACCESS.submit }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/sent a few/);
    expect(screen.getByLabelText(EARLY_ACCESS.label)).toBeTruthy();
  });
});

describe("the planned price", () => {
  it("shows the assigned option, counts a choice, and says payment isn't live", async () => {
    const user = userEvent.setup();
    renderPricing("case_pass");
    const section = within(document.getElementById("pricing") as HTMLElement);
    expect(section.getByText(PRICING.offers.case_pass.what)).toBeTruthy();
    expect(section.queryByText(/3-letter pack/)).toBeNull();
    const choose = section.getByRole("button", { name: "Choose Case pass" });
    await user.click(choose);
    expect(sent).toEqual([
      { url: "/api/click", body: { target: "offer_case_pass", review: false } },
    ]);
    expect(document.activeElement?.textContent).toBe("Payment isn't live yet");
    expect(section.getByText(/nothing to buy and nothing is charged/)).toBeTruthy();
    expect(section.getByLabelText(EARLY_ACCESS.label)).toBeTruthy();
  });

  it("tags a click made while reviewing", async () => {
    window.history.replaceState(null, "", "/?offer=pack_3");
    const user = userEvent.setup();
    renderPricing("pack_3");
    await user.click(screen.getByRole("button", { name: "Choose 3-letter pack" }));
    expect(sent).toEqual([{ url: "/api/click", body: { target: "offer_pack_3", review: true } }]);
  });

  it("knows an email already joined from the survey", async () => {
    const user = userEvent.setup();
    function Joined() {
      const { send } = useBridge();
      return (
        <button
          type="button"
          onClick={() =>
            void send("bottom", "", { q3: "yes", q4: "per_case", email: "a@example.org" })
          }
        >
          send survey
        </button>
      );
    }
    render(
      <SurveyBridge palette="slate_teal" offer="pack_3">
        <Joined />
        <Pricing offer="pack_3" />
      </SurveyBridge>,
    );
    await user.click(screen.getByText("send survey"));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]?.body).toMatchObject({ q4: "per_case" });
    await user.click(screen.getByRole("button", { name: "Choose 3-letter pack" }));
    expect(screen.getByRole("status").textContent).toBe(EARLY_ACCESS.already);
  });
});

describe("Talk to us", () => {
  const details = () => document.getElementById("talk-to-us") as HTMLDetailsElement;

  it("opens from any #talk-to-us link, and when the page opens there", async () => {
    const user = userEvent.setup();
    const { unmount } = render(
      <>
        <a href="#talk-to-us">Talk to us (nav)</a>
        <TalkToUs />
      </>,
    );
    expect(details().open).toBe(false);
    await user.click(screen.getByText("Talk to us (nav)"));
    expect(details().open).toBe(true);
    expect(window.location.hash).toBe("#talk-to-us");
    unmount();
    render(<TalkToUs />);
    expect(details().open).toBe(true);
  });

  it("requires who you are, a message, a name and an email", async () => {
    const user = userEvent.setup();
    render(<TalkToUs />);
    await user.click(screen.getByRole("button", { name: "Send message" }));
    expect(sent).toEqual([]);
    expect(screen.getByText("Please tell us who you are.")).toBeTruthy();
    expect(screen.getByText("Please write your question or message.")).toBeTruthy();
    expect(screen.getByText("Please tell us your name.")).toBeTruthy();
    expect(screen.getByText("Please give an email so we can reply.")).toBeTruthy();
    expect(document.activeElement?.id).toBe("contact-kind");
  });

  it("sends a message with the consent line in view, and thanks", async () => {
    const user = userEvent.setup();
    render(<TalkToUs />);
    expect(
      screen.getByText(/only use this to reply to you.*delete it through this same form/),
    ).toBeTruthy();
    await user.selectOptions(screen.getByLabelText("Who are you?"), "investor");
    await user.type(
      screen.getByLabelText("Your first question or message"),
      "What is your timeline?",
    );
    await user.type(screen.getByLabelText("Name"), "Pat Investor");
    await user.type(screen.getByLabelText("Email"), "pat@fund.example");
    await user.click(screen.getByRole("button", { name: "Send message" }));
    expect(sent[0]?.url).toBe("/api/contact");
    expect(sent[0]?.body).toMatchObject({
      kind: "investor",
      message: "What is your timeline?",
      name: "Pat Investor",
      email: "pat@fund.example",
      organization: "",
      website: "",
    });
    expect(sent[0]?.body).not.toHaveProperty("palette");
    expect((await screen.findByRole("status")).textContent).toMatch(/We'll reply/);
  });

  it("shows the server's refusal", async () => {
    reply = { ok: false, message: "You've sent a few of these already." };
    const user = userEvent.setup();
    render(<TalkToUs />);
    await user.selectOptions(screen.getByLabelText("Who are you?"), "other");
    await user.type(screen.getByLabelText("Your first question or message"), "Hi");
    await user.type(screen.getByLabelText("Name"), "A");
    await user.type(screen.getByLabelText("Email"), "a@b.co");
    await user.click(screen.getByRole("button", { name: "Send message" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/sent a few/);
  });
});

describe("the whole page", () => {
  it("renders every section in the visitor's palette, honestly labelled", () => {
    const { container } = render(<Landing palette="slate_teal" offer="pack_3" />);
    expect(container.querySelector('[data-palette="slate_teal"]')).toBeTruthy();
    expect(container.querySelector('[data-offer="pack_3"]')).toBeTruthy();
    for (const id of [
      "xray",
      "how",
      "catches",
      "privacy",
      "pricing",
      "hero-survey",
      "survey",
      "faq",
      "talk-to-us",
    ]) {
      expect(document.getElementById(id), id).toBeTruthy();
    }
    const text = container.textContent ?? "";
    expect(text).toContain("In development");
    expect(text).toContain("Planned pricing, not final");
    expect(text).toContain("not audited guarantees");
    expect(text).toContain("Sample letter, made up for this page");
    expect(text).not.toMatch(/never leaves? your phone|nothing leaves your phone|works offline/i);
    expect(text).not.toMatch(/trusted by|testimonial|\d[\d,]* (users|people use)/i);
    expect(text).not.toMatch(/mailto:|@[a-z]+\.[a-z]/i); // no contact email anywhere
    expect(screen.getAllByRole("link", { name: "Talk to us" }).length).toBeGreaterThanOrEqual(2);
    expect(text).toContain("Investor, partner or organization helping people with paperwork?");

    // The pricing story, and only the price this visitor was assigned.
    expect(text).toContain(
      "Checking a letter is free.If it needs action, get the full plan, deadline reminder and help with your reply.",
    );
    expect(text).toContain("3-letter pack");
    expect(text).not.toMatch(/Case pass|\$4 a month|First 5 forms/);

    // The trust lines sit with the main call to action.
    const promises = screen.getByRole("list", { name: "Privacy in short" });
    expect(
      within(promises)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual([
      "Never sent to an outside AI company",
      "Not kept by default",
      "You can cover your name and still get an answer",
    ]);
    const cta = within(document.getElementById("top") as HTMLElement).getByRole("link", {
      name: HERO.cta,
    });
    expect(cta.closest("div")?.nextElementSibling).toBe(promises);

    // The new FAQ entry, after the legal-advice one.
    const faq = within(document.getElementById("faq") as HTMLElement);
    const questions = faq.getAllByRole("group").map((d) => d.querySelector("summary")?.textContent);
    expect(questions.slice(0, 3)).toEqual([
      "Is this legal advice?+",
      "Why not just use ChatGPT?+",
      "Is my data safe?+",
    ]);
  });

  it("answers why not ChatGPT with each thing the founder listed", () => {
    const entry = FAQ.items.find((i) => i.q === "Why not just use ChatGPT?");
    for (const point of [
      /shows the line of your letter it comes from/,
      /deadline math is shown step by step/,
      /Traps.*are flagged/,
      /reminds you before the deadline/,
      /helps with your reply/,
      /never go to an outside AI company/,
      /checking a letter is free/,
    ])
      expect(entry?.a).toMatch(point);
  });
});

describe("motion helper", () => {
  it("is safe without a window", async () => {
    const { scrollBehaviour } = await import("@/components/motion");
    const original = window.matchMedia;
    // @ts-expect-error simulating a browser without matchMedia
    delete window.matchMedia;
    expect(scrollBehaviour()).toBe("auto");
    window.matchMedia = original;
    await act(async () => undefined);
  });
});
