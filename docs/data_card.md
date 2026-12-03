# Data card: noticewise notice dataset (Step 2)

- **Version:** split v1, augment v1, questions v1. Built 2026-12-02 by `dvc repro`
  ([dvc.yaml](../dvc.yaml)).
- **Plans:** [2A generator](plans/step2a_notice_generator.md),
  [2B photos](plans/step2b_photo_capture.md),
  [2C dataset](plans/step2c_dataset.md).
- **Measured ground-truth accuracy:** [data notes](data_notes.md).

Every number on this page comes from `noticewise data stats` and the build manifests. Read
the limitations first.

## What it is

Images of fake US benefit notices: one notice type, a request to renew health coverage.
Every printed field has exact ground truth, including where it is printed. There are three
kinds of image:

| Source | What | Ground-truth boxes |
|---|---|---|
| `clean` | the rendered page (PNG, 150 px/in) | exact, from the PDF text layer |
| `augmented` | a clean page photographed by the simulator: perspective, blur, noise, dim light, shadow, uneven light and tint, trifold, partial crop, quarter turns | exact; mapped through the same matrices as the pixels (max 0.042 px measured) |
| `real_photo` | an iPhone photo of a printed page | 1.1 pt median, 3.3 pt worst field; score at IoU ≥ 0.5 |

Each image comes with evaluation questions, each with an answer or "insufficient evidence",
the evidence boxes, and the distractors for that question.

## Sources and licences

- **Layouts.** Each of the six layouts borrows its *structure* from a public U.S.
  government sample notice or form: CMS model notices, the IRS CP14 sample, the CMS model
  renewal form, a Marketplace warning notice, and the Medicare Summary Notice guide. **All
  wording is original;** no agency sentence was copied. Sources, URLs and the date each was
  checked are in [data/templates/SOURCES.md](../data/templates/SOURCES.md).
- **Fonts.** Be Vietnam Pro, Noticia Text, IBM Plex Mono, Tajawal, and a subset of Noto
  Sans SC, all under the SIL Open Font License 1.1. They come from google/fonts at a recorded
  commit, with hashes in
  [data/templates/_fonts/FONTS.md](../data/templates/_fonts/FONTS.md).
- **Names.** Generated with Faker (`en_US`, `es_MX`, `pt_BR`, `fr_FR`, romanised
  `zh_CN`), plus curated Vietnamese and Haitian name lists in `configs/data.yaml`.
- **Photos.** The project author's own photos of the printed synthetic notices
  (`own_test_photos_of_synthetic_notices`). No real person's document appears anywhere.
- **Licence of the dataset:** MIT, like the repository. The fonts keep their OFL.

## How notices are generated

- **An invented jurisdiction, the "State of Westmark" (`WM`).** It has ten invented towns,
  three area codes and a "Westmark Department of Health Coverage". Nothing points at a real
  agency.
- **Fictional-range identifiers:**
  - SSN-like numbers use area 900–999 and group 01–49, which the SSA never issues and which
    are not ITINs either;
  - phone numbers are `555-0100`–`0199`;
  - ZIP codes are `00100`–`00499`, which are unassigned;
  - case numbers look like `WM-RN-` plus 8 digits.
- **Amounts are consistent.** Household size sets the income limit, income on file is
  always below the limit, and the premium follows a sliding-scale table. A consistency check
  runs on every notice.
- **Dates:**
  - the response deadline is 10–30 days after the notice date, never on a weekend;
  - the hearing-request deadline is 90 days after the notice date;
  - coverage ends at the end of a month after the deadline;
  - no other date equals the deadline.
- **Deadline wording:** each notice says "received by" or "postmarked by" (126 and 74 of the 200 notices; drawn with 35 % postmarked).
- **Six layouts:** a letter (A), a dense one-page notice with a summary box (B), a
  pre-filled form with the full SSN (C), an action table (D), two columns with a contact
  sidebar (E), and a per-item due-date table (F). Every layout carries a nondiscrimination
  statement, a rights paragraph, and taglines in seven languages.
- **Reproducible:** the same seed gives byte-identical output on one machine. Across
  machines, boxes agree within 0.5 pt (checked on the Ubuntu CI runner).

## Composition (2026-12-02)

**Splits.**
- Splits are by notice: every page, augmented image and photo of a notice is in the same
  split.
- `layout_e_two_column` is held out entirely as `test_unseen_layout`.
- The other notices are split by a salted hash of their id: train 70 %, val 10 %, test
  20 %.
- Adding data never moves an item, and the build refuses to.

| Split | Notices | Clean | Augmented | Real photos | Questions (answerable / insufficient evidence) |
|---|---:|---:|---:|---:|---|
| train | 123 | 220 | 660 | 10 | 4,835 / 3,952 |
| val | 14 | 25 | 0 | 2 | 144 / 115 |
| test | 30 | 55 | 0 | 2 | 319 / 258 |
| test_unseen_layout | 33 | 66 | 0 | 5 | 357 / 282 |
| calibration | — | 0 | 0 | 8 | 48 / 38 (never used for training or scoring) |

**Real photos are thin.** There are 27 accepted photos, all in one condition,
`flat_indoor_warm`, of 15 notices:
- the in-distribution test split has **2**;
- the unseen-layout split has **5**;
- 8 are calibration photos, which tuned the ingest gates;
- 1 `needs_review` photo is excluded.

The full shoot will add the other 10 conditions. `noticewise data shoot-list` says which
printed pages to photograph so that each test split gets 3 accepted photos per condition.

**Questions.** There are 11 types:
- the response deadline, with its received-by or postmarked-by type;
- the hearing-request deadline;
- the requested documents;
- income on file, income limit and premium;
- case number and office phone;
- the SSN;
- the earliest item deadline, and each item's deadline (layout F).

Unanswerable questions have a reason:
- `other_page`: the answer is on another page of the notice;
- `ssn_masked`: only `XXX-XX-1234` is printed;
- `not_printed`: the notice prints no SSN;
- `out_of_frame` and `cut_off`: the field is outside or partly outside the image.

The scorer is in `noticewise.evals.answers`:
- dates normalise to ISO dates and money to decimals;
- abstaining on an answerable question counts as **missed**, not as dangerous;
- a wrong or unsupported date or deadline counts as **dangerous**.

## Ground-truth accuracy and how it was measured

- **Clean and augmented images:** exact. The boxes come from the PDF text layer, and
  augmented boxes are mapped through the simulator's own matrices. A test photographs one
  painted box at a time with every recipe and finds the warped pixels within 0.042 px of
  the mapped box.
- **Real photos:** one homography per photo, fitted to 14 printed margin markers.
  - `noticewise data audit-photos` aligns every field with the exact render of the printed
    page by phase correlation.
  - On 555 fields of the 28 pilot photos, the boxes are off by **1.1 pt median and 3.3 pt
    worst field**. IoU with the true position has median 0.863 and minimum 0.537, and every
    field reaches IoU ≥ 0.5.
  - The audit's own noise, measured on simulated photos, is 0.09 px median and 0.73 px
    max.
  - **Score box predictions at IoU ≥ 0.5.**
  - Each real-photo field also carries its own measured audit error and IoU.
- **Fiducials.** Real-photo items keep two images: the photo as taken (`original`) and a
  copy with markers, QR codes and the sheet footer inpainted (`inpainted`). Questions use
  the inpainted copy by default and name both, so results can be reported with and without
  masking.

## Known limitations

- **One notice type, English only.** Six layouts of one health-coverage renewal request.
  Questions are in English.
- **The taglines are unreviewed translations.** They were machine-written for this
  project, and no native speaker has reviewed them. Don't show them to real people.
- **Real photos cover one condition** (`flat_indoor_warm`). The pilot sheets lay on the
  printed stack, and their edges curled. There are no real dim, glare, tilted, shadowed,
  patterned, cropped, folded or crumpled photos yet.
- **No real cut-off test cases yet.** Every `cut_off` and `out_of_frame` question comes
  from augmented train images or the one excluded crop. The test splits have none until
  real `partial_crop` photos are taken.
- **No legibility labels.** A field that is in frame but unreadable (glare, blur) is
  labelled answerable. The 2B OCR error is attached to real-photo fields as a hint.
  Abstaining on such a field scores as missed, never as dangerous.
- **Answer values repeat across splits by design.** There are only 6 household sizes and 5
  premium tiers, so 100 % of test income-limit and premium answers also occur in train.
  Office phones come from 300 fictional numbers (41 % overlap in test); deadlines from a
  2-year window (19 %). Case numbers and income amounts never overlap. Read `income_limit`
  and `premium` accuracy with this in mind. Per-type overlap is in
  `questions_manifest.json`.
- **Calibration and model splits share 6 notices.** Calibration photos are chosen per
  photo, so other pages and photos of those notices can sit in train, val or test. Only the
  ingest gates were tuned on calibration photos, and no model sees them.
- **Distractors are rule-based**: a fixed list of roles per question type. They are not
  learned or validated against real reader errors.

## Intended use

- Training and evaluating document readers (OCR pipelines and small vision-language models)
  that extract dates, amounts, identifiers and requested documents from photos of benefit
  notices.
- Measuring abstention: whether a reader says "insufficient evidence" when the answer is not
  on the image.
- Comparing seen and unseen layouts, clean and photographed images, and results with and
  without fiducial masking.

## Out of scope

- Any claim about how well a system reads *real* agencies' notices. The layouts, wording and
  agency are invented, and real notices vary far more.
- Eligibility decisions, legal advice, or any use that affects a real person's benefits.
- Training a model meant to read real people's letters without validating it on consented
  real documents.
- Benchmarking OCR on scripts other than Latin. The non-English taglines are boilerplate
  and are not questioned.
- Re-identification or privacy research. The dataset contains no real personal data.
