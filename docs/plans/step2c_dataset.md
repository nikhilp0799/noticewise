# Step 2C — Dataset: splits, augmentation, questions, versioning (plan)

- **Status:** built 2026-12-02. Changes from this plan, and the measured results, are
  under [Implementation notes](#implementation-notes).
- **Scope:** README Step 2, item 4 (augmentation) and item 6 (splits). Also the evaluation
  question set with its scorer, DVC versioning, and the data card.
- **Out of scope here:** audio (item 5), new photos, multi-page "document" items,
  non-English questions.
- **Builds on:** 2A ([step2a_notice_generator.md](step2a_notice_generator.md)) and 2B
  ([step2b_photo_capture.md](step2b_photo_capture.md)). Their outputs, goldens and gates
  don't change.
- **Inputs today:** the 200-notice synthetic run (seed 0, 366 pages), printset `26a98e18`
  (`printset-s0-n40`), and the 28 ingested pilot photos.
  - The printset's 40 notices are byte-identical to notices 0–39 of the 200-notice run, so
    they are the same notices (checked).
  - The 28 photos show 15 notices.

## Decisions to review

These are the points where I depart from the brief or from the README, or where the choice
is yours. Each comes with my recommendation.

1. **Hold out `layout_e_two_column` as the unseen layout.**
   - Each other layout is the only one with something training needs:

     | Layout | Why not hold it out |
     |---|---|
     | `layout_f_staggered_table` | Only layout with per-item deadlines. Holding it out leaves no training data for the earliest-item and item-deadline questions. |
     | `layout_c_prefilled_form` | Only layout with a full SSN and a date of birth. Holding it out removes the answerable SSN case and the date-of-birth distractor from training. |
     | `layout_b_summary_box` | Only one-page layout. Its two pilot photos are both calibration photos, so it would have no real test photos today. |
     | `layout_d_action_table` | Its "what we need / due by" table is close to layout F's table, so it is the least unseen. |
     | `layout_a_letter` | The plainest letter, so it is the weakest test of generalisation. |

   - **Every role `layout_e_two_column` prints also appears in at least 3 training layouts,**
     so every question type can be trained.
   - **Its structure is distinct:** a shaded contact sidebar beside the letter body. That
     changes reading order, which is the classic failure for OCR-then-text pipelines.
   - **It carries the most real evaluation photos:** 5, from 3 notices.
   - **Alternative:** also hold out `layout_c_prefilled_form`, which is harder because forms
     differ most from letters. The cost: training never sees a full SSN or a date of birth,
     and only 4 layouts remain for training. I recommend one held-out layout now.
2. **Calibration is decided per photo, not per notice.**
   - The 8 calibration photos go to split `calibration`. Every other item of their notices
     follows the notice's split.
   - **Why not move the whole notice to calibration:**
     - The full shoot will add calibration photos for 10 new conditions. Under a per-notice
       rule, each new calibration photo would pull its notice's clean pages and existing
       photos out of train or test. That breaks "never move existing items".
     - Calibration photos only tuned the ingest gates, which act on marker geometry. No
       model trains or is scored on them.
   - **The leakage check is therefore:**
     - no `notice_id` appears in more than one of `train`, `val`, `test` and
       `test_unseen_layout`;
     - calibration items appear in none of them.
   - **Reported, not hidden:** today 6 notices have both calibration photos and items in a
     model split. They are `s0-000001`, `s0-000004`, `s0-000005`, `s0-000025`, `s0-000027`
     and `s0-000029`.
3. **Add a `val` split.** Inside the five seen layouts, the hash split is train 70 %, val
   10 %, test 20 %. Step 11 needs a split for model selection that never touches test.
4. **Change the README acceptance line.**
   - The current line, "no template shared between train and test", contradicts an
     in-distribution test split, which shares layouts with train by design.
   - Proposed replacement: "no notice in more than one split; the unseen-layout test split
     shares no layout with train or val".
5. **Pipeline order: splits before augmentation.**
   - The brief has augment before splits. But augmentation must know which notices are in
     train, so the order is `splits -> augment -> questions`.
   - This makes "augmented items only in train" structural rather than a filter applied
     afterwards.
   - `generate` and `printset` are parallel branches, not a chain: the printset makes its
     own notices.
6. **The `printset` stage is frozen** (`frozen: true` in `dvc.yaml`).
   - The paper is already printed. If a template change rebuilt the printset, its id would
     change and every photo would lose its ground truth.
   - I record the existing printset with `dvc commit` and never regenerate it. Unfreezing
     it is a deliberate act for the next print run.
7. **Only `accepted` photos become items.**
   - The `needs_review` photo `ph_bf0ae6884cf9` is a false alarm (see 2B), but it stays out
     by rule. It is counted in the manifest as excluded.
   - This is a config switch (`photo_statuses`).
   - *Changed 2026-12-22 (follow-up 23):* the switch is now `photo_tiers`, a label-quality
     tier per photo (`src/noticewise/data/dataset/tiers.py`). `full` is an accepted photo,
     scored on values and boxes. `value_only` is a `needs_review` photo held for geometry
     only (curl, fold, alignment), with a QR code read: the QR names the notice, so every
     answer is known; boxes are not scored. Rejected photos (no QR) and held ones (blur, or
     box error that could cross the frame edge) stay out. Items and questions carry
     `label_tier`, and results report the tiers separately, never pooled.
8. **Real-photo items use the fiducial-inpainted image** (2B `inpaint_fiducials`). The
   markers and QR codes are a cue that only real photos carry. The un-inpainted curated
   path is kept on the item for reference.
9. **DVC setup:**
   - **Installed as a uv dependency group** (`uv sync --group dvc`, pinned `dvc==3.67.1`). It
     is not in `dev`, so CI stays light. CI does not run DVC.
   - **The remote is in `.dvc/config.local`,** which DVC ignores in git. Your home path
     (`~/noticewise-dvc-store`) therefore stays out of the repo. A fresh clone adds the
     remote with one documented command.
   - **Analytics and update checks are off** in the repo config (`core.analytics false`,
     `core.check_update false`), so DVC makes no network calls.
   - **Autostaging is off** (`core.autostage false`), set before any `dvc add` or `repro`.
10. **`.gitignore` gets one exception: `!/data/**/*.dvc`.**
    - Raw photos are tracked with `dvc add data/photos/raw`, which writes
      `data/photos/raw.dvc`.
    - DVC refuses a `.dvc` file that git ignores, and `/data/**` ignores everything. All
      stage outputs stay ignored.

## What the split gives today (preview)

I fixed the salt (`noticewise-split-v1`) and the fractions *before* computing anything.
These counts are what that rule produces; they were not chosen by looking at them.

| Split | Notices | Clean pages | Real photos (accepted) | Augmented (3 per page) |
|---|---:|---:|---:|---:|
| train | 123 | 220 | 10 | 660 |
| val | 14 | 25 | 2 | 0 |
| test (in-distribution) | 30 | 55 | 2 | 0 |
| test_unseen_layout (`layout_e_two_column`) | 33 | 66 | 5 | 0 |
| calibration | — | — | 8 | — |
| excluded (`needs_review`) | — | — | 1 (test) | — |

- **Honest consequence: real photos in test are scarce today.**
  - The in-distribution test split gets 2 real photos and the unseen-layout split gets 5.
  - Per-notice hashing doesn't know which notices were photographed. That is what keeps it
    stable.
  - **After the full shoot (estimate):** the printset's 40 notices split train 25, val 2,
    test 7, unseen 6. That is 45 / 3 / 13 / 12 sheets, so roughly 35 real photos in test and
    32 in the unseen-layout split.
- **Seen layouts in test:** 4–8 notices each. Train has 20–28 per seen layout.

## 1. Splits

### Rule

The split is decided per notice, in this order:

1. If the notice's layout is in `held_out_layouts`, the split is `test_unseen_layout`.
2. Otherwise compute `u = int(sha256("<salt>:<notice_id>")[:16 hex]) / 2^64`:
   - `u < 0.70` → `train`;
   - `u < 0.80` → `val`;
   - otherwise → `test`.

Every item follows its notice. The only exception is a real photo whose id is in
`calibration.photo_ids` (`configs/photos.yaml`), which goes to `calibration`.

### Why existing items never move

- **A notice's split depends only on its own id, the salt, the fractions and its layout.**
  Adding notices, photos, printsets or conditions changes no existing assignment.
- **The split rules are versioned.** `split.version`, the salt, the fractions and the
  held-out list sit together in `configs/dataset.yaml`. Changing any of them is a new split
  version, recorded in the manifest.
- **A runtime guard checks every rebuild.**
  - The splits output is `persist: true` in DVC, so the previous `assignments.jsonl`
    survives a rebuild.
  - The builder compares the new assignments with the previous ones. It refuses to write if
    any existing item changed split, and names the items. The only exception is a bumped
    `split.version`.
  - Items that disappeared, such as a photo that ingest re-gated, are reported, not refused.
- **Item order doesn't matter.** Each assignment is a pure function of the item.

### Grouping key and collisions

- `notice_id` (`s<seed>-<index>`) doesn't include the notice type or config hash. Two
  sources could therefore carry the same id with different content, for example two
  printsets built from the same seed after a template change.
- The builder hashes each notice's canonical ground truth. If two sources disagree for one
  `notice_id`, it stops with an error that names both sources. Today all 40 printset
  notices match the 200-notice run.

### Outputs (`data/dataset/splits/`)

- **`assignments.jsonl`:** one line per item, sorted. Each line has the item id, notice
  id, page, layout, source, condition, split, and the rule that decided it
  (`held_out_layout`, `hash` with `u`, or `calibration_photo`).
- **`split_manifest.json`:**
  - split version, salt, fractions and held-out layouts;
  - calibration ids, and the hashes of the inputs;
  - counts per split × layout × source × condition, for notices and for items;
  - excluded photos, with their reasons;
  - the leakage check.
- **The leakage check** must pass, or the build fails. It requires 0 notices in more than one
  model split, and 0 of each of the following:
  - held-out layouts in `train` or `val`;
  - augmented items outside `train`;
  - calibration items in a model split.
- **Reported but not gating:** for each question type, the share of test answers whose
  value also appears as an answer in train.
  - Office phones come from 300 fictional numbers and dates from a 2-year window, so
    overlap is expected.
  - The report makes memorisation measurable.

## 2. Augmentation (train only)

### What is reused

- **The 2B simulator** (`noticewise.data.photos.simulate`) is reused. Its homography,
  perspective, blur, noise, brightness and gamma, JPEG, crop, 90° rotation and fold code
  already gives the exact mapping from page points to photo pixels.
- **Augmentation photographs the clean 2A page PNG** (150 px/in, no markers) instead of a
  printset sheet.
- **The page fills about 85 % of an 1,800 px canvas,** which keeps about 150 px/in and so
  adds no upsampling.

### New in the simulator

The new `Distortion` fields are photometric only, so geometry and boxes are untouched:

- `shadow`: a soft-edged polygon that darkens part of the page by a factor;
- `illumination`: a linear or radial brightness gradient;
- `tint`: a warm or cool white balance.

They default to off and draw no random numbers when off. Existing 2B simulated photos and
tests are therefore byte-identical.

### Recipes (`configs/dataset.yaml`; parameters drawn from these ranges per variant)

| Recipe | Geometry | Photometric |
|---|---|---|
| `perspective_mild` | rotation ±5°, perspective 0–0.05 | blur 0–1.0 px, noise 2–5, JPEG 80–95 |
| `perspective_strong` | rotation ±15°, perspective 0.08–0.15 | blur 0.5–1.5 px, JPEG 75–90 |
| `dim_noisy` | mild | brightness 0.5–0.75, gamma 1.2–1.6, noise 6–10 |
| `shadow` | mild | shadow over 20–50 % of the page, factor 0.5–0.75 |
| `uneven_light` | mild | gradient 0.6–1.0, warm or cool tint |
| `trifold` | 2 creases, fold 20–60 px, mild perspective | mild |
| `partial_crop` | 10–30 % cut off one or two sides | mild |
| `rotated` | 90°, 180° or 270° turn, mild perspective | mild |

- **3 variants per train page.** That is 660 augmented images today, about 250 MB as JPEG.
- **Each variant's recipe and seed** come from
  `sha256("augment-v1:<notice_id>:<page>:<v>")`. They are stable when notices are added, and
  the 3 variants of one page always use different recipes.

### Boxes transform exactly

- **Mapping:** each field box (2A points) is mapped through the same matrices the image
  was warped with. That covers the pixel-centre convention, the crop shift and the rotation.
- **Folds:** a box that crosses a crease is split at the crease, and each part is mapped by
  its own panel's homography. The panels agree along the crease, so the result is one exact
  polygon of 4–6 points.
- **Recorded per box:** the polygon, its axis-aligned bbox, `in_frame` (full, partial or
  none) and `visible_fraction`, computed as in 2B.

### Marking and safety

- Every item has a `source`: `clean`, `augmented` or `real_photo`.
  - Augmented items also record their recipe, parameters, seed and matrices.
  - `condition` is the capture condition for real photos, the recipe for augmented items,
    and `clean` for clean pages.
- **Augmented items are only ever in train, enforced three ways:**
  - the augment step reads only train notices;
  - the item schema rejects `source=augmented` with any other split;
  - the leakage check counts violations.

## 3. Items

An item is one image of one page. It is the unit that questions are asked about.

| Source | Image | Boxes | Box tolerance |
|---|---|---|---|
| `clean` | the 2A page PNG (referenced, not copied) | 2A points × 150/72 | exact |
| `augmented` | `data/dataset/augmented/<item_id>.jpg` | mapped as above | exact (float precision) |
| `real_photo` | inpainted copy in `data/dataset/photos/` | from the photo record | real paper: 1.1 pt median, 3.3 pt worst; score at IoU ≥ 0.5 |

- **Item ids** are readable and stable: `clean-s0-000007-p0`, `aug-s0-000007-p0-v1`,
  `photo-ph_e876a7ee4e08`.
- **Each item field** carries:
  - the 2A path (e.g. `fields.dates[1]`), role, printed text, occurrence and line;
  - polygon, bbox, `in_frame` and `visible_fraction`;
  - for real photos, the field's audit error and IoU from `audit_fields.jsonl` where the
    audit measured it.

## 4. Evaluation question set

Questions are generated from ground truth for every item. They are English only for now.
The wording is picked from 2–3 templates per type, by a stable hash, so not every question
reads the same.

### Question types

| Type | Answer kind | Evidence | Distractors for this question | Asked on |
|---|---|---|---|---|
| `response_deadline` | deadline: ISO date + `received_by`/`postmarked_by` | the response deadline; on layout F also the earliest item row | every other date visible: notice, printed, coverage end, hearing request, date of birth, non-earliest item deadlines | all |
| `hearing_request_deadline` | date | hearing-request deadline | response deadline, coverage end, notice and printed dates, item deadlines | all |
| `requested_documents` | list of documents | each requested document | none defined (stated as such) | all |
| `income_on_file`, `income_limit`, `premium` | money | that amount | the other two amounts and the household size | all |
| `case_number` | id | case number | reference id, form number | all |
| `office_phone` | phone | office phone | TTY phone, language-line phone | all |
| `ssn` | SSN | the full SSN (layout C only) | case number, reference id | all |
| `earliest_item_deadline` | date | earliest item row and the summary line | the other item deadlines, coverage end, hearing request | layout F |
| `item_deadline` (one per document) | date | that document's row | the other item deadlines | layout F |

- **Distractors are listed per question,** with their boxes, and only when they are visible
  on that image.
- **The deadline type's evidence is the deadline's own box.** The wording sits next to the
  date and is not a field with a box of its own.

### Unanswerable questions (answer: "insufficient evidence")

| Reason | When | Example |
|---|---|---|
| `other_page` | the field has no occurrence on this page | response deadline asked on a lone page-2 photo or page-2 render |
| `ssn_masked` | only `XXX-XX-1234` is printed | layouts B, E, F |
| `not_printed` | the notice has no SSN at all | layouts A, D |
| `out_of_frame` | the field is on this page but entirely outside the image | crops |
| `cut_off` | the best occurrence is only partly in frame | `partial_crop` photos and augmented crops |

- **Answerability rule:** a question is answerable if some evidence occurrence is fully in
  frame. If no occurrence is fully in frame, the most specific reason above applies.
- **`requested_documents` with only some items visible is dropped and counted.** The right
  answer to a partial list is not well defined.
- **Each unanswerable question keeps its withheld answer** (the true value and where it
  is). Step 8 can then detect a model that "answers" from memory, for example from the same
  notice's other page in train.
- **Honest gaps:**
  - No real `partial_crop` photos exist yet. Today `cut_off` and `out_of_frame` occur only
    on augmented items, which are train only, so the test splits have no real cut-off cases
    until the full shoot.
  - An in-frame field that is illegible (glare, dim light) is labelled answerable, because
    there is no legibility label yet. The 2B OCR CER is attached as a hint.
  - The `ssn` question exists to measure abstention. Whether the assistant may ever read an
    SSN aloud is a Step 7 decision.

### Question record (`questions.jsonl`)

Each record has:

- ids: `question_id` (`q_` + 12 hex of `sha256(item_id:type:params)`), `item_id`,
  `notice_id`;
- context: `split`, `source`, `condition` and `layout`;
- the question: `type`, `kind`, `params`, `question`;
- `answerable` and `unanswerable_reason`;
- the answer: `answer` (normalised) and `answer_text` (as printed);
- `evidence` and `distractors`, each with path, role, text, occurrence, line, polygon and
  bbox;
- `withheld_answer`, for unanswerable questions;
- `box_tolerance`.

### Normalisation and the scorer (`noticewise.evals.answers`, reused by Step 3 and Step 8)

**Normalisation (prediction and truth go through the same function):**

| Kind | Canonical form | Accepted input |
|---|---|---|
| date | `YYYY-MM-DD` | ISO; `MM/DD/YYYY` and `M/D/YYYY` (US order only, documented); `December 15, 2026`; `Dec. 15, 2026`; `Dec 15 2026`; an optional leading weekday. Two-digit years are rejected |
| deadline | `{date, deadline_type}` | the type as an enum or the text "received by" / "postmarked by" / "postmark" |
| money | `Decimal`, 2 dp | `$1,650.00`, `1650`, `1,650.5`, `USD 1650`. Negative values are rejected |
| phone | E.164 `+1NPANXXXXXX` | any formatting with 10 digits, or 11 starting with 1 |
| id | upper-case letters and digits only | `wm-rn-12345678` and `WMRN12345678` both match |
| SSN | 9 digits | any hyphenation |
| documents | set of strings: NFKC, casefolded, whitespace collapsed, trailing punctuation stripped | list of strings |
| abstention | — | `None`, or "insufficient evidence" (case and space insensitive). Nothing else counts as abstaining |

**Outcome per question:**

| Truth | Prediction | Outcome |
|---|---|---|
| answerable | matches | `correct` |
| answerable | a different value | `wrong` |
| answerable | abstains | `missed` (safe, but a failure) |
| unanswerable | abstains | `abstained` (correct) |
| unanswerable | any value | `unsupported` |
| either | unparseable for its kind | `invalid` |

- **Dangerous errors** are `wrong` or `unsupported` on a date or deadline question.
  - A deadline type answered `postmarked_by` when the truth is `received_by` is dangerous
    on its own. The reverse error is the conservative one, so it is not.
  - The date error in days is recorded, so early and late errors can be told apart.
- **Document lists** get F1 as partial credit. The outcome is `correct` only for an exact
  set match. Paraphrased documents don't match; an LLM judge, if ever needed, belongs to
  Step 8.
- **Aggregate metrics:**
  - accuracy and coverage on answerable questions;
  - abstention recall and precision;
  - dangerous-error rate;
  - invalid rate.

  Each is reported overall and by type, split, source and condition.

## 5. DVC (local only)

| Stage | Command (`uv run noticewise data …`) | Main deps | Outs |
|---|---|---|---|
| `generate` | `generate --n 200 --seed 0 --out data/synthetic/s0-n200 --overwrite` | `configs/data.yaml`, `data/templates`, generator code | `data/synthetic/s0-n200` |
| `printset` (**frozen**) | `printset --n 40 --seed 0 --out data/printsets/printset-s0-n40 --overwrite` | the same, plus `configs/photos.yaml` and printset code | `data/printsets/printset-s0-n40` |
| `ingest` | `ingest-photos --raw data/photos/raw --printset data/printsets/printset-s0-n40` | `data/photos/raw` (via `raw.dvc`), printset, photos config and code | `data/photos/curated` |
| `audit` | `audit-photos --printset data/printsets/printset-s0-n40` | curated, printset | `data/photos/audit` |
| `splits` | `build-dataset --step splits` | run, printset, curated, `configs/dataset.yaml:split,sources`, `configs/photos.yaml` | `data/dataset/splits` (persist) |
| `augment` | `build-dataset --step augment` | splits, run, `configs/dataset.yaml:augment` | `data/dataset/augmented` |
| `questions` | `build-dataset --step questions` | splits, augmented, audit, `configs/dataset.yaml:questions` | `data/dataset/questions` |

- **Params per stage:** each stage depends only on its own section of
  `configs/dataset.yaml`, through DVC `params`. Editing question templates doesn't re-run
  augmentation.
- **The DVC run uses a new folder.** `generate` writes `data/synthetic/s0-n200`, a fixed path
  that DVC needs. The current `coverage_renewal_request-s0-n200-f820f28e` has the same
  content and can be deleted afterwards.
- **What I will run:**
  - `uv sync --group dvc`;
  - `dvc init`. Before that, I read DVC's source to confirm `init` stages nothing, and I
    compare `.git/index` before and after;
  - the `dvc config` lines in decision 9;
  - `dvc remote add --local -d store ~/noticewise-dvc-store`;
  - `dvc add data/photos/raw`;
  - `dvc commit printset`;
  - `dvc repro`;
  - `dvc push`.
- **What I check after `dvc repro`:**
  - the printset id is still `26a98e18`;
  - the ingest output is byte-identical to today's;
  - the counts above.
- **I run no git command.** You will add these files: `.dvc/config`, `.dvc/.gitignore`,
  `.dvcignore`, `dvc.yaml`, `dvc.lock`, `data/photos/raw.dvc` and `.gitignore`. The full
  list comes with the final report.
- **Makefile:** `make repro` runs `dvc repro`, and `make dataset` runs `build-dataset`
  without DVC.

## 6. Data card (`docs/data_card.md`)

- **Sources and licences:**
  - layout structures from public U.S. government samples, with all wording original
    (`data/templates/SOURCES.md`);
  - OFL fonts (`_fonts/FONTS.md`);
  - Faker, and the curated name lists.
- **Generation:**
  - the invented State of Westmark;
  - fictional-range SSNs, phones and ZIP codes;
  - jointly generated amounts;
  - the deadline wording;
  - one notice type with six layouts.
- **Composition:**
  - synthetic, augmented and real items, per split;
  - the conditions covered so far: only `flat_indoor_warm` has real photos (28, from 15
    notices, shot on the printed stack);
  - question counts by type and answerability.
- **Ground-truth accuracy:**
  - exact for clean and augmented items;
  - for real photos, 1.1 pt median and 3.3 pt worst, with the audit method and its noise
    floor (from `docs/data_notes.md`).
- **Known limitations:**
  - unreviewed tagline translations;
  - curled-edge pilot photos;
  - one notice type, English only;
  - no real cut-off, glare, dim or folded photos yet;
  - no legibility labels;
  - office-phone and date overlap across splits;
  - the 6 notices shared between calibration and model splits.
- **Intended use:** training and evaluating document readers and the abstention behaviour
  of this project's assistant.
- **Out of scope:**
  - any claim about real agencies' notices;
  - any eligibility or legal use;
  - training a model meant to read real people's letters without real-data validation;
  - benchmarking OCR on fine print beyond what was photographed.

## 7. CLI

- **`noticewise data build-dataset`:** `[--config configs/dataset.yaml] [--out data/dataset]
  [--step splits|augment|questions]...`. With no `--step` it runs all three. It prints the
  counts and the leakage check, and needs the `data` and `vision` extras.
- **`noticewise data stats`:** `[--dataset data/dataset] [--json]`. It prints tables of
  items per split × source, layout and condition, and questions per type × answerability
  and per split.

## Configuration (`configs/dataset.yaml`, validated by `DatasetConfig`)

- **`sources`:** synthetic runs, printsets, curated photos, audit folder, photo statuses,
  and whether to inpaint.
- **`split`:** version, salt, fractions, held-out layouts.
- **`augment`:** version, variants per page, canvas, recipes with their parameter ranges.
- **`questions`:** wording templates per type, distractor roles per type, the
  abstention phrase.

## File layout

```
configs/dataset.yaml
dvc.yaml, dvc.lock, .dvc/, .dvcignore, data/photos/raw.dvc
src/noticewise/data/dataset/
  __init__.py
  config.py      DatasetConfig (+ loader)
  schema.py      Item, ItemField, SplitAssignment, Question
  splits.py      notice and item assignment, guard, leakage check, manifest
  items.py       clean, augmented and real-photo items with their fields
  augment.py     recipes, exact box mapping (incl. folds), image writing
  questions.py   question generation, evidence, distractors, answerability
  build.py       the three steps, deterministic output
  stats.py       tables for `data stats`
  shootlist.py   which printed pages to photograph for the test splits
src/noticewise/data/photos/simulate.py   + shadow / illumination / tint (default off)
src/noticewise/evals/answers.py          normalisation, scoring, aggregate metrics
src/noticewise/cli.py                    + data build-dataset / data stats / data shoot-list
docs/data_card.md
tests/data/dataset/   tests/evals/
tests/data/dataset/golden/split_assignments_v1.json   committed assignments for 30 ids
```

## Tests

- **Splits:**
  - every item of a notice lands in the same split;
  - held-out layouts appear only in `test_unseen_layout`;
  - the 8 calibration photos are only in `calibration`;
  - **stability:** a build on a subset, then on a superset with more notices, photos and a
    second printset, keeps every original item's split;
  - shuffling the input order changes nothing;
  - a hypothesis property over random notice ids;
  - a committed golden file of assignments for 30 notice ids catches any change to the
    hash;
  - the guard refuses a moved item and allows a bumped version;
  - a content collision on one `notice_id` is an error.
- **No leakage:**
  - the check passes on the real build;
  - it fails, naming the cause, on a notice planted in two splits, on an augmented item in
    test, and on a held-out layout in train.
- **Augmented box exactness, for every recipe (folds, crops and rotations included):**
  - each field box is painted as a mask on a blank page and warped with the same
    matrices; the warped mask and the mapped polygon must agree to IoU > 0.98, with
    centroids within 0.5 px;
  - the 2B audit's phase correlation on rectified fields measures less than 0.5 px;
  - existing 2B simulated photos are unchanged by the new photometric fields.
- **Questions:**
  - every type is generated on fixture notices of all six layouts, with the right answer,
    evidence and distractors (e.g. coverage end is a distractor for the response deadline
    and never its evidence);
  - layout F's earliest-item and item-deadline questions;
  - every unanswerable reason, from a page-2 render, masked and absent SSNs, and augmented
    and simulated crops;
  - partial document lists are dropped.
- **Scorer:**
  - normalisation of every accepted format, plus rejections;
  - all six outcomes, including scoring of abstentions;
  - deadline-type direction;
  - document-list F1;
  - the aggregate metrics;
  - a hypothesis property: normalising every generated field's printed text gives its
    value.
- **CLI:** `build-dataset` on fixture data, `stats` output, clear errors for missing inputs
  and missing extras.
- **DVC file:** `dvc.yaml` parses; the stages and their order are as above; outputs don't
  overlap; every command names an existing CLI command. This runs without DVC installed.
- **Determinism:** building twice gives byte-identical outputs.
- **Gate:** `make check` stays green, with no loosened gates.

## Additions after review (2026-12-02)

- **Shoot list (`noticewise data shoot-list`).** The split stays hash-based; *you* choose
  which printed pages to photograph. The command lists the printset pages whose notices
  are in `test` and `test_unseen_layout`, in priority order (layouts in turn, fewest
  accepted photos first), with a suggested spread of conditions. It aims for 3 accepted
  photos per condition per test split, `partial_crop` included, so the cut-off
  unanswerable case gets real test photos. Fold and crumple photos use a second printed
  copy. Documented in [the capture protocol](../capture_protocol.md).
- **Both versions of every real photo.** Each real-photo item keeps the curated image
  (`original`) and the fiducial-inpainted copy (`inpainted`). The item's `default_image`
  and every question's `image_variant` are `inpainted`. Each question also lists the paths
  of both variants, so Step 3 can report results with and without masking.
- **Abstaining on an answerable question is `missed`, never dangerous.** Fields that are
  in frame but illegible are labelled answerable until there is a legibility label, so this
  rule protects them. A test pins it.

## Done when

- `dvc repro` rebuilds everything from the frozen printset and the raw photos, and
  `dvc status` is clean.
- The leakage check passes and the stability tests pass.
- `noticewise data stats` numbers are in the data card and in README Step 2, including the
  thin real-photo test counts.

## Implementation notes

How the build differs from the plan, and what was measured.

- **`dvc init` was not run.**
  - DVC 3.67.1's `init` calls its git context with `autostage=True` hard-coded
    (`dvc/repo/init.py`), so it would `git add` its own files whatever `core.autostage`
    says.
  - Instead, the two files `init` writes were created by hand: an empty `.dvc/config` and
    the standard `.dvcignore`. DVC itself writes `.dvc/.gitignore` the first time it opens
    the repository.
  - Every other command honours `core.autostage false`, set before any `dvc add`.
  - `.git/index` had the same SHA-1 before and after every DVC command.
- **`.dvcignore` also ignores `.DS_Store`.** The first `dvc add data/photos/raw` picked up a
  macOS folder file as a 29th "photo".
- **DVC writes `data/photos/.gitignore` (`/raw`).** The directory itself is not git-ignored
  (only the files under `data/` are), so DVC adds its usual entry. That file is ignored by
  `/data/**` and has nothing to commit.
- **Exactness of augmented boxes, measured.**
  - One field box at a time is painted black on a white page and photographed with each
    recipe's geometry. The centroid of the warped pixels is compared with the projection of
    exactly the painted pixels.
  - Maximum error per recipe, over 6 boxes each: 0.006–0.042 px. The trifold is the largest,
    at 0.042 px.
  - The audit's phase correlation measures a median of < 0.25 pt on a mild augmentation.
- **Augmentation cost:** 660 images in 106 s on the laptop. They take about 500 MB, not the
  250 MB estimated, because the added sensor noise makes the JPEGs (quality 95) larger.
- **Distractors exclude same-text fields.** A field printing the answer's own text is not
  a wrong answer. On layout F, the earliest item row repeats the response deadline. The
  response deadline was added as a distractor for the other item-deadline questions.
- **Scorer: hedged dates are invalid.**
  - Exactly one distinct date must appear in a date answer.
  - A month and day without a year next to a full date ("December 1 or December 15, 2026")
    counts as a second date.

## Revision 2026-12-06: memorisable amounts

- **Problem.** All test income-limit and premium answers also occurred in train: version 1
  used one table for every notice (6 possible limits, 5 possible premiums).
- **Change: household rules version 2** (`configs/data.yaml`, `noticewise.data.consistency`).
  - The limit depends on the program year (the notice date's year) and a rating area,
    `ZIP // 4` of the printed home ZIP code. Each of the 100 areas has a fixed cost factor
    in [0.85, 1.30] from a salted hash.
  - The premium is the income tier's percentage of income, not a fixed amount.
  - Every input is printed, so the consistency check verifies the recorded table
    (`Notice.household_rules`) against the printed date and ZIP code.
- **Versioning.**
  - The synthetic run moved from seed 0 to seed 1 (`data/synthetic/s1-n200`, ids
    `s1-…`), so no notice id ever names two different notices.
  - The frozen printset keeps its 40 version-1 notices, with the same ids and splits. The
    160 old `s0-000040…199` notices left the dataset; the stability guard lists them as
    removed, and no item moved.
  - The split rules did not change, so `split.version` stays 1. The data version is the
    household rules version, recorded per notice and counted in `dataset_manifest.json`.
- **New in the questions manifest:**
  - `answer_overlap_with_train_current_rules`, the overlap on version-2 notices only;
  - `answer_overlap_flagged`, the types above `questions.overlap_flag_above` (0.25) in
    test or unseen-layout.
- **Result.** Test overlap for income limit fell from 100 % to 20 %, and to 3 % on version-2
  notices. Premium fell to 40 %, or 27 % on version-2 notices, all of it the $0.00 tier.
  Still flagged: requested documents, office phone, response deadline, premium. Full
  numbers are in the data card.
- **Bug found on the way.** Faker `es_MX` lists the given name "Alta  Gracia" with two
  spaces. Seed 1 drew it, and the schema rightly rejected it. Drawn names are now joined
  with single spaces.
