# User research (Step 1)

Notes from conversations with people who help others deal with official letters: benefits
navigators, community health workers and legal-aid staff. Later steps cite these notes when
they make scope decisions (first notice type, first two languages, what counts as a
dangerous error).

## Rules for every note

1. **Consent first.** Ask before taking notes. Say what the project is, that notes are
   anonymised and may be quoted in this repository, and that they can stop at any time.
   Record only that consent was given, not how to reach the person.
2. **No personal data in this folder.** No names, employers, email addresses, phone numbers,
   street addresses or exact job titles that identify someone. Use a participant code
   (`P01`, `P02`, …) and a broad role (`benefits navigator`, `legal aid`, …).
3. **No client details.** If they describe a real case, write it as a generic pattern
   ("an elderly client missed a renewal because…"). Never copy case numbers, dates of
   birth or letter text that could identify a client.
4. **Region at state level at most** (e.g. "Northeast US, state Medicaid").
5. **Quotes are short and de-identified.** Keep a quote only if it cannot be traced back.
6. Raw recordings or handwritten notes are **not** stored in the repo.

## File naming

`research/interviews/P<NN>-<yyyy-mm>.md`, e.g. `research/interviews/P03-2026-12.md`.
Findings that combine several interviews go in `research/findings.md`.

## Interview notes template

Copy everything inside the block below into a new file.

```markdown
# P<NN> — <broad role>

- **Date (month):** yyyy-mm
- **Format:** in person / video / phone
- **Region (state level at most):**
- **Role, broad:** benefits navigator / community health worker / legal aid / other
- **Years in this work (range):** <2 / 2–5 / 5–10 / 10+
- **Programs they work with:** Medicaid / SNAP / housing / medical bills / other
- **Languages their clients speak (most common first):**
- **Consent to anonymised notes and quotes:** yes / no

## 1. Which letters cause the most harm when misunderstood?

## 2. Which deadlines are missed most, and why?

## 3. Which languages matter most for the people you serve?

## 4. What mistake by a tool like this would be dangerous?

## 5. What would make you trust it, and what would make you stop using it?

## Other observations
<!-- workflow, tools they already use, time pressure, phones clients have, literacy, vision -->

## Short de-identified quotes
-

## What this changes for the build
<!-- the concrete implication for scope, e.g. "renewal notices before bills", "Spanish + Vietnamese" -->
-
```

## Step 1 acceptance (from the README)

- At least 5 conversations recorded as notes in this folder.
- The first notice type and the first two languages chosen from them, with the reasoning
  written in `research/findings.md`.
