# Step 7 (core) — Page-aware answering and the source verifier (plan)

- **Status:** draft 2026-12-23, waiting for your review. No code is written yet.
- **Goal:** stop the models from stating a date that belongs to another role. Two changes,
  measured against the frozen Step 3 baselines on fresh data:
  1. **Page-aware answering.** A letter is answered from every page the person provides.
     Each answer records which page and which box it came from. When the asked-for field
     is on none of the pages, the answer is "not on the pages provided", with the page
     that usually holds it ("check page 1"). A nearby date with another role is never
     given instead.
  2. **Source verifier.** Every date, amount or ID in an answer must be traced to a
     printed occurrence (page, box) whose *role* matches the question. A response-deadline
     answer backed by a hearing-deadline box is rejected. The verifier also checks the
     deadline type (received by or postmarked by). A rejected answer gets one corrective
     retry; if the retry is rejected too, the system abstains.
- **The finding this answers** (Step 3, clean test pages): 81 % of A's and 91 % of B's
  wrong deadlines answer a question whose answer is printed on the letter's other page,
  usually with the hearing deadline printed on page 2. Leaving those questions out, A
  would be at 4.5 % and B at 1.8 %. B also calls layout E's received-by deadline
  postmarked-by on 11 of 26 notices.
- **Scope:** follow-up 27, and the grounding-verifier item of README Step 7.
- **Out of scope:** the rest of Step 7, which stays logged when this is built:
  - the prompt-injection suite;
  - the escalation policy beyond the abstention message;
  - privacy controls.

  Also out of scope:
  - agents and tool calling (Step 6);
  - any change to the Step 3 pipelines, prompts, scorer or frozen settings;
  - follow-up 26 (decision 10).
- **Builds on:** the 2C dataset and the frozen Step 3 config (`configs/eval.yaml`,
  frozen 2026-12-11). The plan also uses Step 3's model-output cache and its
  test-discipline machinery (`evals/freeze.py`).

## Decisions to review

Each point is a choice that is yours or a departure from your brief, with my
recommendation.

1. **Pages are still read one at a time; the letter is assembled in code.**
   - Each provided page goes through the frozen Step 3 extraction, unchanged and cached.
     Page-aware answering and the verifier are a layer on top of those extractions.
   - **Why:**
     - The comparison then isolates exactly what you asked about: the baseline against the
       baseline plus page-aware answering and the verifier, on the same extractions.
     - The only new model calls are the retries.
     - A multi-image prompt would double the image tokens on a 16 GB machine and change
       the baseline.
   - **Cost:** a page that the model misreads stays misread. The verifier can reject the
     misread value, but cannot correct it beyond the one retry.

2. **Role evidence comes from the printed words around the value, not from the model.**
   - The model's own field name is the claim being checked, so it cannot be the evidence.
   - **The page's words:** pipeline A's frozen Tesseract OCR of each page, in
     original-image pixels. It is already cached for every val and test page, and costs
     no model call. It is used for both pipelines: B gets no OCR of its own.
   - **Role tagging:** each date, amount or ID occurrence in the OCR lines gets a role from
     a cue table, which maps label phrases to 2A roles. "Request a fair hearing", for
     example, maps to `hearing_request_deadline`.
     - The phrases searched are the text before the value on its line, then up to two
       lines above it in the same Tesseract block. The nearest cue wins.
     - An occurrence with no cue gets the role `unknown`.
   - **The cue table is written from train pages only** (layouts A–D and F), and checked
     there against the ground-truth boxes. Layout E's wording is never added, even though
     its failure motivated the deadline-type check. Adding it would be fitting on test.
   - **An unknown role is a rejection, not a pass.** The trade-off: correct answers are
     rejected when the label uses wording the cue table lacks (more abstentions, which
     are never dangerous).
   - **Alternative:** a text-model fallback that classifies an occurrence's context when
     no cue fires. Val holds only layouts A–D and F, where the cue table covers every
     label, so val cannot choose between the two. The fallback is therefore a declared
     ablation (decision 8). Its result on the unseen layout tells Steps 6 and 8 whether a
     cue table is enough.

3. **The verifier never supplies a value; it only accepts or rejects one.**
   - **Trace:** the answer's value must occur in the page's OCR text, compared after the
     2C normaliser for its kind. The occurrence's role must be one the question allows
     (for a response-deadline question, `response_deadline` only).
     - Several occurrences are fine if one has the right role. B's own box is recorded
       for provenance, but it does not decide.
   - **Deadline type:**
     - The verifier looks for received-by and postmarked-by cues, first in the supporting
       occurrence's block, then on that page.
     - A clear cue that disagrees with the model's type is a rejection.
     - No cue, or cues for both types, means the type cannot be verified. That is also a
       rejection.
   - **Retry:** one call per rejected (page, field), with the same model and frozen
     settings, and a narrowed schema (the one field, plus the deadline type for a
     response deadline). The feedback says what was given, where it was found and why
     it was rejected:

     > "The date you gave, 07/14/2026, is printed after 'request a fair hearing by'; that
     > is the hearing request deadline. Give the response deadline as printed on this
     > page, or NOT_ON_PAGE."

     The retry's answer is verified again. If it is rejected, the system abstains.
   - **Conflict:** two verified answers with different values on the provided pages give
     an abstention, and are counted.
   - **Abstention message:** the system says which check failed and asks for a clearer
     photo of that page. Escalation to a person is not built here.

4. **An unverifiable deadline type means abstaining, as your rule says.**
   - The alternative is to tell the person to make sure the response *arrives* by the
     date. That is the conservative reading, and the scorer does not count it as
     dangerous.
   - The alternative is measured as an ablation (no model calls), not used.

5. **"Not on the pages provided" and the page hint.**
   - **When:** no provided page gives an answer that passes verification, and no provided
     page's role map holds an occurrence of the asked-for role.
     - Otherwise the result is an "unverified" abstention, with its own message.
   - **Hint:**
     - The page index that most often holds the role, from train ground truth for the
       letter's page count.
     - Pages already provided are left out.
     - The provided pages are identified from the printed "Page 2 of 2" read by OCR, never
       from the dataset.
     - Unreadable page numbers give "check the first page of the letter".
   - **Scoring:** the frozen scorer sees an abstention, which is correct on an
     `other_page` question. The hint is scored on its own: right if it names a page in the
     question's `withheld_pages`.

6. **A fresh held-out set, `test_v2`.**
   - **Notices:** a new 2A run, seed 2: 140 notices, 20 per layout A–G. Seeds 0 and 1 are
     used, so every notice id is new.
     - Household rules version 2, as in `s1-n200`.
     - Value overlap with train is reported as in 2C. Office phones and document wordings
       repeat by construction.
   - **New unseen layout G** (decision 7): 3 pages.
     - Page 1: the letter with the response deadline and its type.
     - Page 2: the information on file and the amounts.
     - Page 3: hearing rights with the hearing deadline, plus a return slip that restates
       the response deadline and case number.
     - It is the first 3-page layout. It is also the first with one value printed on two
       pages in two places.
   - **Images:** the clean pages and one simulated photo per page, made with the Step 3
     simulator and its recipes.
     - About 280 clean pages and 280 simulated photos.
     - No real photos: they would need a new print and shoot. That becomes a follow-up.
   - **Split:** every notice of the run goes to the new split `test_v2`, by a new rule
     (`held_out_run`), outside the hash rule.
     - No existing item moves; the stability check enforces it.
     - The leakage check gains: `test_v2` notices appear in no other split, and layout G
       appears nowhere else.
   - **Reported apart within `test_v2`:**
     - layouts A–D and F: fresh notices, layouts seen in training;
     - layout E: fresh notices, but its failures shaped this design, so it is labelled
       "seen during design";
     - layout G: unseen by the models and by the verifier's design.
   - **The old Step 3 test sets** (test and unseen layout) are reported too, from the
     cache plus retries. They are labelled "seen during design" everywhere.

7. **Layout G is written after the verifier is frozen, by a separate agent.**
   - The cue table is frozen on val before layout G exists, so nothing can be tuned on
     G's wording.
   - A fresh subagent writes G's wording from a short brief, without reading
     `src/noticewise/verify` or `configs/verify.yaml`. The brief contains:
     - the structure above;
     - the 2A template conventions and required fields;
     - "write it like a real state renewal notice, in your own words".
   - I then check that it passes the 2A checks: every required field is located and the
     consistency check passes.
   - **Limit:** I will read G's wording during that check. The verifier is frozen by then,
     so it cannot change, but the wording is not hidden from me afterwards.
   - G is developed on a scratch seed that never enters the dataset. The `test_v2`
     notices are generated only after the freeze.

8. **Selection on val, and ablations declared now.**
   - **Val stays as it is:** 22 notices, 40 clean pages, 40 simulated and 2 real photos.
     Its extractions at the frozen settings are all cached, so val costs only retries.
   - **The only knobs**, chosen by the Step 3 selection rule (`select.py`, unchanged):
     1. trace matching: exact after normalisation, or fuzzy (one character edit on a
        date's or number's digit string, for OCR slips);
     2. tau for the verified system, from the Step 3 grid, by the same rule: the smallest
        tau whose val deadline selective risk is at most 2 %.
   - **Option, not recommended now:** enlarging val with fresh notices, at about 1.5 h of
     model time for 40 notices. The knobs above are too few to need it. A larger val
     would only narrow the tau intervals.
   - **Ablations, declared before any test run and run once on `test_v2`:**
     - verifier without the retry (no model calls);
     - oracle roles: each occurrence's role from the ground-truth boxes instead of the cue
       table. This is the upper bound of the role check (no model calls);
     - the text-model fallback for unknown roles and missing type cues (model calls);
     - the conservative deadline type (decision 4; no model calls).

9. **Own config, freeze and ledger; Step 3's are untouched.**
   - **Config:** `configs/verify.yaml` holds the cue table, knobs, ablations and paths.
   - **Freeze:** `noticewise verify freeze` writes its frozen block, which hashes:
     - its own hand-written part;
     - `src/noticewise/verify`;
     - the Step 3 scorer files.
   - **Ledger:** `docs/results/step7_test_runs.jsonl`. `verify run` on `test_v2`, `test`
     or `unseen` refuses unless frozen and unchanged. A second run needs `--rerun-reason`.
     Old-test entries carry `seen_during_design: true`.
   - **Step 3 stays untouched:**
     - `configs/eval.yaml` is not edited. Even the simulated split list sits in its hashed
       part, so `test_v2`'s simulated photos are configured in `configs/verify.yaml`.
     - The scorer files are not edited, so Step 3's `require_frozen` still passes.
     - The frozen `eval_test_*` stages stay frozen.
   - **One small change in `src/noticewise/vision`:** a public accessor for a page's
     cached OCR lines. It changes no cache key. It makes the Step 3 val stages stale, and
     they are refreshed from the cache with `--cache-only`, as on 2026-12-22.

10. **Follow-up 26 stays logged.**
    - Pipeline A's page detector lives in `vision/preprocess.py`. That file's hash is part
      of the OCR cache key (`ocr_code_sha256`), so any detector fix changes A's OCR and
      therefore the frozen A baseline. Your point 4 rules that out.
    - It can come back later as a separate variant ("A with a new detector") with its own
      val selection. The item gets this reason added.

11. **Your go for the model runs.**
    - I suggest that accepting this plan counts as the go for the run budget below:
      about 7 hours, overnight, in cache-safe chunks.
    - A run that goes over its estimate by half stops and asks.
    - Nothing runs on `test_v2` before the freeze.

## 1. Letters and letter questions (`verify/letters.py`)

- **A letter** is (notice, source, provided pages). Each notice gets:
  - **one single-page set per page.** These are Step 3's per-page questions, unchanged;
  - **the all-pages set.**

  Clean letters use clean pages. Simulated letters use each page's simulated photo, so
  the recipes are mixed within a letter. On the old test sets, real photos are scored
  per page only: few notices there have every page photographed.
- **Truth comes from the 2C per-page questions; no new labels.**
  - Questions are grouped by (notice, source, type, params). A letter question is
    answerable when the group is answerable on some provided page, with that page's
    answer and evidence.
  - Otherwise the reason is:
    - `cut_off` or `out_of_frame` if a provided page has one;
    - else `other_page` if the answer is printed only on pages not provided;
    - else `not_printed` or `ssn_masked`, as in 2C.
- **Baseline answers:**
  - On a single page: Step 3's own answer, so its numbers must equal the Step 3 results.
    The build checks this on the old test sets from the cache and stops if they differ.
  - On several pages: a merge declared now. Take the highest-confidence answer that is
    not an abstention; ties go to the earlier page. This is what answering from all pages
    looks like without page awareness.
  - Baselines keep their frozen tau (A 0.9, B 0.8).

## 2. Page-aware answering and the verifier (`verify/`)

For each letter question:

1. **Candidates:** for each provided page, Step 3's `answering.answer` on that page's
   cached extraction gives (page, value, box, confidence). The code is imported
   unchanged.
2. **Verify each candidate** (decision 3): trace, role, and the deadline type where it
   applies.
   - Values without a role check:
     - requested documents are traced only, by fuzzy text match;
     - a masked SSN is an abstention, as in Step 3.
3. **Accepted:** the answer, with its page, the supporting occurrence's box, its role and
   the label words that decided it. Several accepted candidates with one value merge;
   different values are a conflict, so the system abstains.
4. **Rejected:** one corrective retry on that page, which is then verified again. If it
   is rejected, the system abstains as "unverified", with the reason.
5. **Nothing on any page:** "not on the pages provided", with the hint (decision 5).
6. **Abstention by tau** applies last, to accepted answers.

**Answer record** (`verify/schema.py`, frozen pydantic models like Step 3's). Each answer
records:
- the prediction, in the scorer's form;
- its status: `answered`, `not_on_pages`, `unverified`, `conflict` or `low_confidence`;
- the source (page, box, role, label words);
- the hint page;
- whether a retry ran, and what it returned;
- every check and its outcome.

## 3. Retries (`verify/retry.py`)

- **The same model and settings** as the frozen extraction: A gets the OCR lines, B the
  image at 800 tokens. Retries use their own prompt and schema; changing either text
  changes its hash, as in Step 3.
- **Cached** in the shared cache. The key is the Step 3 key parts plus the prompt hash and
  the feedback text, so reruns cost no model calls.
- **At most one retry per (page, field) per letter.**
  - The same (page, field, rejected value) recurs across the letters that share a page.
    It is retried once and reused, because the key is identical.

## 4. Metrics and report

**Report:** `docs/results/step7_page_aware_verifier.md`, with generated tables like
Step 3's.

**Rows are kept apart, never pooled:**
- pipeline (A, B);
- source (clean, simulated; real photos only on the old test sets, by label tier);
- set: `test_v2` layouts A–D and F, `test_v2` layout E (seen during design), `test_v2`
  layout G (unseen), the old Step 3 test sets (seen during design);
- page set: single page or all pages.

Every table compares **baseline** and **verified**.

**Columns:**
- **Headline:**
  - wrong deadlines stated, as a rate and k/n, with a 95 % bootstrap interval that
    resamples notices;
  - confidently wrong deadlines (the README Step 7 acceptance: zero on test);
  - deadline accuracy and overall accuracy.
- **Cross-role answers:** a stated value that equals a printed value of another role. This
  is the error the work targets, counted from the questions' distractors and withheld
  values.
- **Missed rate,** and the share of `other_page` questions correctly answered "not on the
  pages provided"; also the hint accuracy.
- **Verifier counts:**
  - rejections by check;
  - retries, and what they gave: fixed, abstained, still wrong;
  - false rejections: a correct answer rejected, the verifier's cost;
  - conflicts.
- **Cost:** retries per letter, and the seconds they add.

**The cue table's own accuracy:** role tagging against the ground-truth boxes, on train
(where it was written), val, and `test_v2` after the run, per layout.

**Ablations:** the four of decision 8, each as one row against the verified system.

**Also in the report:**
- 20 failures per pipeline from `test_v2`, with crops, using the Step 3 error code. Each
  crop shows the supporting box and its label words.
- A plain section on what the verifier cannot catch: a value misread by both the model
  and OCR the same way, and a cue phrase that means something else on an unseen layout.

## 5. Data changes

- **Layout G** in `data/templates/coverage_renewal_request/`, after the freeze (decision
  7).
- **Generation:**
  - `noticewise data generate` gains `--layouts`. The existing `generate` stage names
    layouts A–F explicitly, so the new layout never enters `s1-n200`.
  - Regenerating `s1-n200` must give byte-identical output. This is checked before
    anything downstream runs, like the simulated rebuild on 2026-12-22.
- **New DVC stages:**
  - `generate_v2`: seed 2, 140 notices, layouts A–G;
  - `verify_simulated`: `test_v2` photos into `data/eval/simulated_test_v2`;
  - `verify_val_{ocr_llm,vlm}`;
  - `verify_test_v2_{ocr_llm,vlm}`, frozen after their one run, like Step 3's.
- **Dataset config:** `sources.held_out_runs` maps `data/synthetic/s2-n140` to `test_v2`.
  `split.version` stays 1, because no item moves.
- **Schema:**
  - `SplitName` gains `test_v2`, `Rule` gains `held_out_run`, and `EVAL_SPLITS` gains
    `test_v2`.
  - The splits, augment and questions stages rebuild. Existing items and question ids
    must be unchanged, which the build checks.
- **Test-data contact:** anything looked at in `test_v2` before its run is recorded in
  the Step 7 ledger, as Step 3 did. Build checks only print counts.

## Files

- `src/noticewise/verify/`:
  - `schema.py`, `letters.py`, `cues.py` (cue table loading and role tagging),
    `verifier.py`, `retry.py`, `hints.py`;
  - `metrics.py`, `campaign.py` (val selection, freeze, test runs, ledger), `report.py`.
- `src/noticewise/verify_cli.py`: `noticewise verify build-simulated | run | freeze |
  report`, with `--dry-run` and `--cache-only` as in `eval`.
- `configs/verify.yaml`.
- `data/templates/coverage_renewal_request/layout_g_*/`.
- **Small edits:**
  - `data/generate.py` and `cli.py` (`--layouts`);
  - `data/dataset/{config,schema,splits,build}.py` (`test_v2`);
  - `vision/ocr_llm.py` (the OCR accessor);
  - `dvc.yaml`.
- **Docs:**
  - this plan;
  - the results report;
  - README Step 7 status: in progress, since the injection suite and privacy remain;
  - `docs/followups.md`: 27 done when the results land; 26 gets decision 10's reason;
    new items for the injection suite, escalation, privacy and a `test_v2` print and
    shoot;
  - the data card (`test_v2`, layout G).

## Tests (CI, no models)

- **Cue tagging:** OCR lines built in the tests give the right role for each train
  layout's labels; an unlabelled date gives `unknown`; the nearest cue wins.
- **Trace:** exact and fuzzy matching; a value printed nowhere is rejected; a value
  printed twice passes on the right-role occurrence.
- **Verifier flow**, with the fake generator from `vision/fake.py`:
  - a hearing date given as the response deadline is rejected, retried once, then
    accepted or abstained;
  - a type mismatch is rejected;
  - a missing type cue is rejected;
  - two verified values that disagree give a conflict;
  - at most one retry per (page, field), served from the cache on rerun.
- **Letters:**
  - truth for a single page equals the 2C question;
  - the all-pages truth and reasons follow section 1;
  - the hint is chosen from printed page numbers, with the first-page fallback.
- **Baselines:** per-page baseline rows equal Step 3's rows on a fixture; the declared
  merge picks the highest confidence, with ties to the earlier page.
- **Discipline:**
  - `verify run` on `test_v2` is refused before the freeze and after an edit to `verify/`
    or `configs/verify.yaml`;
  - a second run without a reason is refused;
  - `configs/eval.yaml` and the scorer files are byte-identical to their frozen hashes.
- **Data:**
  - `--layouts` is deterministic;
  - layout G renders with every required field located;
  - no item moves;
  - the leakage check catches a `test_v2` notice or a layout G page in another split.

## Run budget (estimated from Step 3's measured 15 s per page for A, 22 s for B)

| Run | Model calls | Time |
|---|---|---|
| Val, both pipelines, 2 trace settings | retries only (extractions cached) | about 10 min |
| `test_v2` baseline extraction, 560 images | A and B on every page | about 5.8 h |
| `test_v2` retries | about 10 % of pages, 3–5 s each | about 20 min |
| Fallback ablation on `test_v2` | short text-model calls | about 20 min |
| Old test sets, verified | retries only | about 15 min |
| **Total** | | **about 7 h** |

Tesseract OCR of the `test_v2` pages runs inside A's extraction and is reused for B.

## Done when

- [ ] On the old test sets, the per-page baseline reproduces the Step 3 headline numbers
      exactly from the cache.
- [ ] The cue table is written from train pages only, and its tagging accuracy is reported
      on train and val.
- [ ] The verify config was frozen on val, before layout G existed and before `test_v2`
      was generated.
- [ ] Both pipelines ran once on `test_v2`. The ledger shows one finished run per
      pipeline, or documented reruns.
- [ ] The report gives baseline against verified per pipeline, source, set and page set,
      never pooled; plus the ablations, the failures with crops, and the old test sets
      labelled "seen during design".
- [ ] The Step 3 frozen config, scorer and test stages are unchanged: `require_frozen`
      still passes, and the `eval_test_*` stages are still frozen.
- [ ] `make check` is green with no loosened gates; README, data card and follow-ups are
      updated with measured numbers.

## Risks

- **OCR is weak on photos**, especially for pages A cannot flatten (follow-up 26). The
  verifier will then reject correct answers on photos, and B's missed rate will rise.
  That cost is reported as false rejections; it is never hidden by loosening the check.
- **The cue table may not transfer to layout G.** Unknown roles mean abstentions on G,
  and that would be a real finding, not a failure of the evaluation. The fallback
  ablation measures the alternative.
- **The retry can return the same wrong value.** It is verified again, so this costs only
  time. The count is reported.
- **Layout G is new 2A work:** a template, the CSS, and 3-page rendering, which no layout
  has used yet. If rendering 3 pages breaks a 2A assumption, the fix is in 2A code, and
  the existing runs must still regenerate byte for byte.
- **Val is small and holds no unseen layout.** It can choose only the trace setting and
  tau. Everything about generalisation is learned on `test_v2`, once.
