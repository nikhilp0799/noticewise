# Step 3: document vision results

<!-- Prose is written by hand. Tables between the GENERATED markers are rewritten by
`noticewise eval report` and must not be edited. -->

**Summary (2026-12-22).** Two local document readers, both run on a 16 GB fanless laptop,
answer eleven kinds of question about one page of a benefits letter: A reads OCR text with
a 4B text model, B reads the image with a 4B vision-language model.

- **Neither is safe with deadlines yet.** On clean in-distribution test pages A states a
  wrong deadline on 13.1 % of deadline questions and B on 11.2 %, against a 2 % target;
  with the frozen abstention policy, 9.2 % and 7.3 %. On a layout neither saw in training
  or val, 26.9 % and 34.6 %.
- **Most of those errors are a right date from the wrong place.** Asked about a deadline on
  a page that does not print it, both models usually answer with another date printed
  there. Leaving those questions out, the rates would be 4.5 % (A) and 1.8 % (B). Reading
  the whole letter at once is Step 6's job.
- **B reads better, A judges deadlines better.** B's deadline accuracy is 98.2 % against
  A's 89.2 %, but on layout E B confuses received-by with postmarked-by on 11 of 26
  notices; A never does. A loses about 8 points to OCR (oracle text: 4.9 %).
- **Real photos are provisional.** 22 test photos in two label tiers, never pooled: 7 with
  full labels and 15 scored on answers only, because the shoot's folded, tilted and dim
  photos have boxes the mapping could not place. On them A fails when it cannot flatten the
  page (tilted: 9 of 10 missed) and B is weaker in dim light.
- **Cost:** about 3.1 GB (A) and 4.0 GB (B) peak memory. From a cool start, a page takes 13.4 s (A) and
  20.3 s (B) median, almost all of it text generation.

## Setup

- **Machine:** a fanless MacBook Air, Apple M3 (4 performance and 4 efficiency cores),
  16 GB of unified memory, macOS 27.2. One model is loaded at a time, and pipelines run one
  after the other. Peak MLX memory stayed between 2.9 and 4.1 GB, inside the 7 GB budget.
- **Runtime:** MLX 4-bit models through mlx-lm and mlx-vlm, with JSON-schema constrained
  decoding (llguidance). Tesseract 5.5.5 for pipeline A's OCR. Every raw model output is
  cached by content (`data/eval/cache`), so a rerun calls a model only for an image it has
  never seen.
- **Pipeline A, OCR + text model:** OpenCV finds the page and flattens it, Tesseract reads
  it (page segmentation mode 3, no binarisation), and Qwen3-4B-Instruct-2507 turns the
  numbered OCR lines (the `plain` prompt) into the schema, with the field definitions. A
  value's box comes from finding the value back in the OCR lines; a value that cannot be
  found there is kept and counted as unsupported by the text.
- **Pipeline B, vision-language model:** Qwen3-VL-4B-Instruct reads the image directly at
  800 image tokens, with the `guarded` prompt: field definitions, a warning about the other
  dates on the page, and the rule to write NOT_ON_PAGE or ILLEGIBLE instead of guessing.
  Boxes come from the model, on a 0-1000 scale.
- **Every field is `{value, box, confidence, readable}`.** Confidence comes from the token
  probabilities of the value. An answer below the frozen threshold (A: τ = 0.9, B: τ = 0.8)
  becomes "insufficient evidence"; tables show results with and without that policy.
- **Discipline:** settings were chosen on val only and frozen on 2026-12-11 (config and
  scorer hashed). Every test run is in the ledger at the end. The first campaign ran on
  2026-12-22, 02:14 to 11:28 UTC. One documented rerun per pipeline and split followed the
  same day (17:40 to 18:22 UTC) to add the shoot's photos as a values-only tier, with the
  frozen settings unchanged.
- **Real photos come in two label tiers, never pooled.** *Full labels*: the 27 photos the
  2B gates accepted, all `flat_indoor_warm`, scored on values and boxes. *Values only*: 32
  photos held in review because their mapped boxes are off (curl, fold, alignment; box
  error up to 98 px). The QR code on each sheet still names the notice and page, so every
  answer is known, and these photos are scored on answers only. Two photos with no readable
  QR code are excluded. The test splits hold 2 + 9 real photos (in-distribution) and 5 + 6
  (unseen layout).

<!-- BEGIN GENERATED: setup -->
| key | repo | revision | kind | licence |
|---|---|---|---|---|
| qwen3_4b_2507 | `mlx-community/Qwen3-4B-Instruct-2507-4bit` | `50d427756c6b` | text | Apache-2.0 |
| qwen3_vl_4b | `mlx-community/Qwen3-VL-4B-Instruct-4bit` | `2fd8dacbdb8f` | vision | Apache-2.0 |
| qwen3_5_4b | `mlx-community/Qwen3.5-4B-MLX-4bit` | `32f3e8ecf654` | vision | Apache-2.0 |
| qwen3_vl_2b | `mlx-community/Qwen3-VL-2B-Instruct-4bit` | `9c4f5209e57b` | vision | Apache-2.0 |
<!-- END GENERATED: setup -->

## Val selection

<!-- BEGIN GENERATED: selection -->
#### A: OCR + text model

Stage `psm` (winner in bold):

| candidate | wrong deadlines stated | dangerous | accuracy | input tokens |
|---|---|---|---|---|
| **ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre** | 16.1 % [12.9, 19.0] | 14.5 % [11.0, 17.1] | 87.8 % [83.0, 92.2] | 980 |
| ocr_llm-qwen3_4b_2507-plain-psm6-bin0-pre | 17.7 % [13.7, 21.0] | 15.7 % [11.1, 19.2] | 91.5 % [89.1, 93.8] | 1,001 |

Stage `binarize` (winner in bold):

| candidate | wrong deadlines stated | dangerous | accuracy | input tokens |
|---|---|---|---|---|
| **ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre** | 16.1 % [12.9, 19.0] | 14.5 % [11.0, 17.1] | 87.8 % [83.0, 92.2] | 980 |
| ocr_llm-qwen3_4b_2507-plain-psm3-bin1-pre | 16.9 % [12.5, 20.7] | 16.5 % [12.3, 19.9] | 81.8 % [78.3, 84.9] | 991 |

Stage `prompt` (winner in bold):

| candidate | wrong deadlines stated | dangerous | accuracy | input tokens |
|---|---|---|---|---|
| **ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre** | 16.1 % [12.9, 19.0] | 14.5 % [11.0, 17.1] | 87.8 % [83.0, 92.2] | 980 |
| ocr_llm-qwen3_4b_2507-layout-psm3-bin0-pre | 10.1 % [6.0, 14.3] | 9.7 % [5.8, 13.9] | 89.0 % [84.7, 92.7] | 1,283 |

Abstention policy: tau = 0.9 (no tau reached the target 0.02; lowest val deadline selective risk 0.2385 at tau 0.9).

#### B: vision-language model

Stage `model` (winner in bold):

| candidate | wrong deadlines stated | dangerous | accuracy | input tokens |
|---|---|---|---|---|
| **vlm-qwen3_vl_4b-schema-t1280** | 21.8 % [16.7, 26.5] | 12.9 % [7.6, 18.1] | 85.6 % [82.0, 89.2] | 1,395 |
| vlm-qwen3_5_4b-schema-t1280 | 24.6 % [17.7, 31.4] | 16.5 % [11.4, 20.9] | 89.1 % [85.7, 91.9] | 1,399 |

Stage `prompt` (winner in bold):

| candidate | wrong deadlines stated | dangerous | accuracy | input tokens |
|---|---|---|---|---|
| vlm-qwen3_vl_4b-schema-t1280 | 21.8 % [16.7, 26.5] | 12.9 % [7.6, 18.1] | 85.6 % [82.0, 89.2] | 1,395 |
| **vlm-qwen3_vl_4b-guarded-t1280** | 11.7 % [7.5, 14.9] | 10.1 % [6.1, 13.6] | 94.1 % [91.1, 96.8] | 1,636 |

Stage `image_tokens` (winner in bold):

| candidate | wrong deadlines stated | dangerous | accuracy | input tokens |
|---|---|---|---|---|
| vlm-qwen3_vl_4b-guarded-t1280 | 11.7 % [7.5, 14.9] | 10.1 % [6.1, 13.6] | 94.1 % [91.1, 96.8] | 1,636 |
| vlm-qwen3_vl_4b-guarded-t400 | 18.9 % [14.5, 23.7] | 14.1 % [8.6, 19.6] | 73.8 % [68.4, 79.3] | 770 |
| **vlm-qwen3_vl_4b-guarded-t800** | 12.9 % [8.0, 16.5] | 11.7 % [7.0, 15.7] | 89.1 % [85.0, 92.8] | 1,163 |
| vlm-qwen3_vl_4b-guarded-t2000 | 12.9 % [8.5, 16.6] | 11.3 % [6.6, 15.1] | 92.9 % [90.4, 95.4] | 2,344 |

Abstention policy: tau = 0.8 (no tau reached the target 0.02; lowest val deadline selective risk 0.1151 at tau 0.8).

Val pools clean pages and simulated photos (synthetic); intervals are 95 % bootstrap over notices. Overlapping intervals count as a tie (change C2).
<!-- END GENERATED: selection -->

## Test results

<!-- BEGIN GENERATED: headline -->
#### Test (in-distribution layouts)

| pipeline | source | wrong deadlines stated | … with abstention policy | deadline accuracy | accuracy | dangerous | abstained (policy) | confidently wrong (≥ 0.8) | questions / notices |
|---|---|---|---|---|---|---|---|---|---|
| A: OCR + text model | clean | 13.1 % [9.8, 16.1] | 9.2 % [5.5, 12.4] | 89.2 % [84.9, 93.5] | 95.3 % [93.7, 96.8] | 11.7 % | 47.9 % | 9.2 % | 710 / 40 |
| A: OCR + text model | real photo, full labels (provisional: 2 images) | 0.0 % [0.0, 0.0] | 0.0 % [0.0, 0.0] | 57.1 % [0.0, 80.0] | 50.0 % [0.0, 85.7] | 0.0 % | 72.7 % | 0.0 % | 22 / 2 |
| A: OCR + text model | real photo, values only (provisional: 9 images) | 5.6 % [0.0, 15.0] | 5.6 % [0.0, 15.0] | 100.0 % [100.0, 100.0] | 84.8 % [75.5, 93.6] | 5.6 % | 46.9 % | 5.6 % | 81 / 6 |
| A: OCR + text model | simulated photo (synthetic) | 10.7 % [6.9, 14.0] | 7.8 % [4.2, 11.0] | 85.6 % [79.8, 91.1] | 85.5 % [79.8, 90.3] | 9.7 % | 54.2 % | 9.2 % | 710 / 40 |
| B: vision-language model | clean | 11.2 % [7.7, 13.8] | 7.3 % [3.7, 10.4] | 98.2 % [95.7, 100.0] | 93.8 % [92.1, 95.7] | 9.7 % | 48.4 % | 6.8 % | 710 / 40 |
| B: vision-language model | real photo, full labels (provisional: 2 images) | 0.0 % [0.0, 0.0] | 0.0 % [0.0, 0.0] | 100.0 % [100.0, 100.0] | 91.7 % [80.0, 100.0] | 0.0 % | 54.5 % | 0.0 % | 22 / 2 |
| B: vision-language model | real photo, values only (provisional: 9 images) | 27.8 % [5.6, 56.2] | 5.6 % [0.0, 15.0] | 90.0 % [70.0, 100.0] | 72.1 % [50.6, 91.1] | 22.2 % | 63.0 % | 5.6 % | 81 / 6 |
| B: vision-language model | simulated photo (synthetic) | 15.0 % [10.9, 19.2] | 7.8 % [4.1, 11.4] | 96.4 % [92.5, 99.2] | 86.6 % [81.2, 91.4] | 13.1 % | 52.5 % | 7.3 % | 710 / 40 |

#### Test (unseen layout E)

| pipeline | source | wrong deadlines stated | … with abstention policy | deadline accuracy | accuracy | dangerous | abstained (policy) | confidently wrong (≥ 0.8) | questions / notices |
|---|---|---|---|---|---|---|---|---|---|
| A: OCR + text model | clean | 26.9 % [23.7, 30.1] | 20.5 % [16.0, 24.4] | 89.7 % [83.3, 96.2] | 97.0 % [95.6, 98.4] | 20.5 % | 52.0 % | 16.7 % | 702 / 39 |
| A: OCR + text model | real photo, full labels (provisional: 5 images) | 20.0 % [0.0, 25.0] | 10.0 % [0.0, 25.0] | 100.0 % [100.0, 100.0] | 100.0 % [100.0, 100.0] | 20.0 % | 44.4 % | 10.0 % | 45 / 3 |
| A: OCR + text model | real photo, values only (provisional: 6 images) | 25.0 % [0.0, 50.0] | 16.7 % [0.0, 25.0] | 50.0 % [0.0, 83.3] | 59.2 % [0.0, 90.0] | 8.3 % | 70.4 % | 8.3 % | 54 / 3 |
| A: OCR + text model | simulated photo (synthetic) | 20.5 % [15.4, 25.6] | 15.4 % [10.3, 20.5] | 72.6 % [64.8, 79.7] | 86.5 % [82.5, 90.3] | 13.5 % | 56.5 % | 10.3 % | 702 / 39 |
| B: vision-language model | clean | 34.6 % [30.8, 38.5] | 30.8 % [27.6, 34.6] | 80.8 % [73.1, 88.5] | 86.9 % [84.9, 89.0] | 34.6 % | 49.7 % | 30.8 % | 702 / 39 |
| B: vision-language model | real photo, full labels (provisional: 5 images) | 20.0 % [0.0, 25.0] | 20.0 % [0.0, 25.0] | 100.0 % [100.0, 100.0] | 84.0 % [74.1, 96.7] | 20.0 % | 48.9 % | 20.0 % | 45 / 3 |
| B: vision-language model | real photo, values only (provisional: 6 images) | 33.3 % [25.0, 41.7] | 33.3 % [25.0, 41.7] | 50.0 % [50.0, 50.0] | 63.3 % [50.0, 80.0] | 33.3 % | 57.4 % | 33.3 % | 54 / 3 |
| B: vision-language model | simulated photo (synthetic) | 27.6 % [24.4, 30.8] | 24.4 % [22.4, 26.3] | 86.3 % [77.8, 93.2] | 77.0 % [72.1, 81.3] | 27.6 % | 57.3 % | 24.4 % | 702 / 39 |

Wrong deadlines stated: deadline questions answered with a wrong, unsupported or invalid answer, over all deadline questions (change C1). 95 % bootstrap intervals over notices in brackets. Rows labelled *simulated photo (synthetic)* come from the evaluation-only simulated set (decision 4). They are never pooled with real photos. Real photos are split by label tier: *full labels* (accepted photos, values and boxes scored) and *values only* (photos whose mapped boxes are off; answers scored, boxes not).
<!-- END GENERATED: headline -->

**Neither pipeline is safe to trust with a deadline yet.** The target was at most 2 % wrong
deadlines stated. On clean in-distribution pages, A states a wrong deadline on 13.1 % of
deadline questions and B on 11.2 %; the abstention policy brings them to 9.2 % and 7.3 %,
at the cost of abstaining on about half of all questions. On the unseen layout E both get
worse: A 26.9 %, B 34.6 %. Val had already shown this: no τ reached the target there.

### Where the wrong deadlines come from

Counted over every wrong deadline stated in the main runs, not just the 40 listed below
(clean pages, no abstention policy):

| split | pipeline | wrong deadlines stated | answer is on the other page | another printed date | a date printed in no field | right date, wrong received/postmarked |
|---|---|---|---|---|---|---|
| Test | A | 27 of 206 | 22 | 2 | 3 | 0 |
| Test | B | 23 of 206 | 21 | 0 | 2 | 0 |
| Unseen layout E | A | 42 of 156 | 34 | 0 | 8 | 0 |
| Unseen layout E | B | 54 of 156 | 39 | 4 | 0 | 11 |

- **Most wrong deadlines answer a question about the other page.** Each page is evaluated
  alone. Asked for the response deadline on page 2, where only the hearing deadline is
  printed, both models often give the hearing deadline instead of "not on this page": A on
  22 and B on 21 of the 95 such deadline questions on clean test pages. That is 81 % of A's
  and 91 % of B's wrong deadlines there. Leaving those 95 questions out (a decomposition
  after the fact, not a headline number), A states a wrong deadline on 4.5 % of the
  remaining 111 and B on 1.8 %; on layout E, 10.3 % and 19.2 % of 78. The fix belongs to
  how the assistant reads a letter: every page together, and an answer only from the page
  that prints it (Step 6).
- **Layout E's response deadline is where B breaks.** Its first page says "Please send us
  information by …" and, two lines later, "We go by the date the items reach us, not the
  date you mail them." B gets the date right but calls it postmarked-by on 11 of the 26
  received-by notices, and four times it answers with the coverage end date instead. A, reading the
  OCR text, never confuses the deadline type.
- **A's misreads on layout E are an OCR problem.** On page 2 the hearing date sits in a
  right-hand box. Tesseract merges it into the left column's line and garbles it ("01 ‘1
  1/2 027" for 01/11/2027), and the text model then writes a plausible date that is not
  printed anywhere. The oracle-text reference, which gets the exact text, states a wrong
  deadline on 4.9 % of clean test questions against A's 13.1 %, so reading costs A about 8
  points in-distribution. On layout E it barely helps (25.0 % against 26.9 %): there the
  cross-page answers dominate.

### Real photos by capture condition

The 2B gates held every non-flat photo of the shoot in review, so the conditions below come
from the values-only tier: answers scored, boxes not. Each row rests on one to three photos
of one or two notices. They show what breaks, not how often.

- **A cannot read a photo it cannot flatten.** A's page detector found the page in 4 of
  the 15 values-only photos and in none of the 7 full-label ones (it was built and tuned on
  simulated photos, where it finds 72 %). Without a page, Tesseract reads the whole photo
  as it is. On the two `tilted_30deg` photos that leaves nothing usable: A misses 9 of 10
  answerable questions. B, reading the image directly, gets half of them right.
- **B is the weaker reader in dim light.** On the two `dim` photos of one notice A answers
  91 % of the questions right and B 32 %, with 2 of 4 deadline answers wrong.
- **Folds and crumples were readable.** The `trifold_creases` and `crumpled_flattened`
  photos, held for measured box error of up to 54 px, gave both pipelines 60 to 100 %
  accuracy. The
  folds broke the box mapping far more than they broke reading.
- **No real photo tests the abstention on unreadable text yet.** A field in frame counts as
  answerable even when glare or dim light makes it unreadable, so abstaining on it scores as
  missed (follow-up 5).

<!-- BEGIN GENERATED: conditions -->
#### Test (in-distribution layouts)

| label tier | condition | photos | notices | answerable questions | A accuracy | A wrong deadlines stated | A missed | B accuracy | B wrong deadlines stated | B missed |
|---|---|---|---|---|---|---|---|---|---|---|
| real photo, full labels | flat_indoor_warm | 2 | 2 | 12 | 50.0 % | 0 / 8 | 41.7 % | 91.7 % | 0 / 8 | 0.0 % |
| real photo, values only | crumpled_flattened | 1 | 1 | 5 | 100.0 % | 0 / 2 | 0.0 % | 80.0 % | 0 / 2 | 0.0 % |
| real photo, values only | dim | 2 | 1 | 11 | 90.9 % | 1 / 4 | 0.0 % | 31.8 % | 2 / 4 | 9.1 % |
| real photo, values only | flash_glare | 2 | 1 | 9 | 88.9 % | 0 / 4 | 0.0 % | 77.8 % | 1 / 4 | 0.0 % |
| real photo, values only | flat_indoor_warm | 3 | 2 | 13 | 76.9 % | 0 / 6 | 0.0 % | 92.3 % | 2 / 6 | 0.0 % |
| real photo, values only | partial_crop | 1 | 1 | 8 | 75.0 % | 0 / 2 | 0.0 % | 83.3 % | 0 / 2 | 0.0 % |

#### Test (unseen layout E)

| label tier | condition | photos | notices | answerable questions | A accuracy | A wrong deadlines stated | A missed | B accuracy | B wrong deadlines stated | B missed |
|---|---|---|---|---|---|---|---|---|---|---|
| real photo, full labels | flat_indoor_warm | 5 | 3 | 27 | 100.0 % | 2 / 10 | 0.0 % | 84.0 % | 2 / 10 | 0.0 % |
| real photo, values only | flat_indoor_warm | 2 | 1 | 10 | 90.0 % | 2 / 4 | 0.0 % | 80.0 % | 1 / 4 | 10.0 % |
| real photo, values only | tilted_30deg | 2 | 1 | 10 | 0.0 % | 0 / 4 | 90.0 % | 50.0 % | 1 / 4 | 10.0 % |
| real photo, values only | trifold_creases | 2 | 1 | 10 | 87.5 % | 1 / 4 | 0.0 % | 60.0 % | 2 / 4 | 0.0 % |

Main runs, no abstention policy. Wrong deadlines stated is wrong, unsupported or invalid deadline answers over deadline questions, as counts: most rows rest on one to three photos of one or two notices, so they are examples, not estimates. A field that is in frame but unreadable (glare, dim light) still counts as answerable, so abstaining on it scores as missed (follow-up 5). Simulated photos per recipe are in the breakdowns above.
<!-- END GENERATED: conditions -->

### Breakdowns

<!-- BEGIN GENERATED: breakdowns -->
#### Test (in-distribution layouts), A: OCR + text model: by question type

| source | type | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | case_number | 98.2 % | - | 0.0 % | 0.0 % | 72 |
| clean | earliest_item_deadline | 100.0 % | 50.0 % | 0.0 % | 100.0 % | 16 |
| clean | hearing_request_deadline | 92.5 % | 4.2 % | 0.0 % | 0.0 % | 72 |
| clean | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| clean | income_on_file | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| clean | item_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 46 |
| clean | office_phone | 98.4 % | - | 0.0 % | 0.0 % | 72 |
| clean | premium | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| clean | requested_documents | 88.8 % | - | 0.0 % | 6.2 % | 72 |
| clean | response_deadline | 77.5 % | 22.2 % | 17.5 % | 43.8 % | 72 |
| clean | ssn | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| real photo, full labels (provisional: 2 images) | case_number | 50.0 % | - | 0.0 % | - | 2 |
| real photo, full labels (provisional: 2 images) | earliest_item_deadline | 100.0 % | 0.0 % | 0.0 % | - | 1 |
| real photo, full labels (provisional: 2 images) | hearing_request_deadline | 0.0 % | 0.0 % | 100.0 % | 0.0 % | 2 |
| real photo, full labels (provisional: 2 images) | income_limit | - | - | - | 0.0 % | 2 |
| real photo, full labels (provisional: 2 images) | income_on_file | - | - | - | 0.0 % | 2 |
| real photo, full labels (provisional: 2 images) | item_deadline | 100.0 % | 0.0 % | 0.0 % | - | 3 |
| real photo, full labels (provisional: 2 images) | office_phone | 0.0 % | - | 100.0 % | 0.0 % | 2 |
| real photo, full labels (provisional: 2 images) | premium | - | - | - | 0.0 % | 2 |
| real photo, full labels (provisional: 2 images) | requested_documents | 50.0 % | - | 50.0 % | - | 2 |
| real photo, full labels (provisional: 2 images) | response_deadline | 0.0 % | 0.0 % | 100.0 % | - | 2 |
| real photo, full labels (provisional: 2 images) | ssn | - | - | - | 0.0 % | 2 |
| real photo, values only (provisional: 9 images) | case_number | 83.3 % | - | 0.0 % | 0.0 % | 9 |
| real photo, values only (provisional: 9 images) | hearing_request_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 9 |
| real photo, values only (provisional: 9 images) | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 9 |
| real photo, values only (provisional: 9 images) | income_on_file | 60.0 % | - | 0.0 % | 0.0 % | 9 |
| real photo, values only (provisional: 9 images) | office_phone | 66.7 % | - | 0.0 % | - | 9 |
| real photo, values only (provisional: 9 images) | premium | 80.0 % | - | 0.0 % | 0.0 % | 9 |
| real photo, values only (provisional: 9 images) | requested_documents | 100.0 % | - | 0.0 % | 25.0 % | 9 |
| real photo, values only (provisional: 9 images) | response_deadline | 100.0 % | 11.1 % | 0.0 % | 25.0 % | 9 |
| real photo, values only (provisional: 9 images) | ssn | 100.0 % | - | 0.0 % | 0.0 % | 9 |
| simulated photo (synthetic) | case_number | 86.5 % | - | 7.7 % | 5.0 % | 72 |
| simulated photo (synthetic) | earliest_item_deadline | 100.0 % | 43.8 % | 0.0 % | 87.5 % | 16 |
| simulated photo (synthetic) | hearing_request_deadline | 87.5 % | 1.4 % | 10.0 % | 0.0 % | 72 |
| simulated photo (synthetic) | income_limit | 84.2 % | - | 15.8 % | 0.0 % | 72 |
| simulated photo (synthetic) | income_on_file | 86.5 % | - | 13.5 % | 0.0 % | 72 |
| simulated photo (synthetic) | item_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 46 |
| simulated photo (synthetic) | office_phone | 88.9 % | - | 6.3 % | 11.1 % | 72 |
| simulated photo (synthetic) | premium | 86.8 % | - | 13.2 % | 0.0 % | 72 |
| simulated photo (synthetic) | requested_documents | 79.8 % | - | 2.6 % | 17.6 % | 72 |
| simulated photo (synthetic) | response_deadline | 72.5 % | 19.4 % | 20.0 % | 34.4 % | 72 |
| simulated photo (synthetic) | ssn | 66.7 % | - | 33.3 % | 0.0 % | 72 |

#### Test (in-distribution layouts), A: OCR + text model: by condition

| source | condition | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | clean | 95.3 % | 13.1 % | 1.8 % | 7.6 % | 710 |
| real photo, full labels (provisional: 2 images) | flat_indoor_warm | 50.0 % | 0.0 % | 41.7 % | 0.0 % | 22 |
| real photo, values only (provisional: 9 images) | crumpled_flattened | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 9 |
| real photo, values only (provisional: 9 images) | dim | 90.9 % | 25.0 % | 0.0 % | 28.6 % | 18 |
| real photo, values only (provisional: 9 images) | flash_glare | 88.9 % | 0.0 % | 0.0 % | 0.0 % | 18 |
| real photo, values only (provisional: 9 images) | flat_indoor_warm | 76.9 % | 0.0 % | 0.0 % | 0.0 % | 27 |
| real photo, values only (provisional: 9 images) | partial_crop | 75.0 % | 0.0 % | 0.0 % | 0.0 % | 9 |
| simulated photo (synthetic) | dim_noisy | 95.8 % | 12.0 % | 2.1 % | 5.0 % | 88 |
| simulated photo (synthetic) | partial_crop | 89.2 % | 11.5 % | 5.4 % | 9.6 % | 89 |
| simulated photo (synthetic) | perspective_mild | 96.2 % | 6.7 % | 3.8 % | 5.0 % | 93 |
| simulated photo (synthetic) | perspective_strong | 51.2 % | 8.0 % | 34.9 % | 11.1 % | 88 |
| simulated photo (synthetic) | rotated | 98.9 % | 5.6 % | 0.0 % | 2.7 % | 81 |
| simulated photo (synthetic) | shadow | 61.6 % | 4.8 % | 32.1 % | 0.0 % | 84 |
| simulated photo (synthetic) | trifold | 97.5 % | 13.3 % | 1.9 % | 12.5 % | 93 |
| simulated photo (synthetic) | uneven_light | 91.3 % | 19.4 % | 1.9 % | 14.3 % | 94 |

#### Test (in-distribution layouts), B: vision-language model: by question type

| source | type | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | case_number | 96.3 % | - | 0.0 % | 0.0 % | 72 |
| clean | earliest_item_deadline | 100.0 % | 43.8 % | 0.0 % | 87.5 % | 16 |
| clean | hearing_request_deadline | 95.0 % | 2.8 % | 0.0 % | 0.0 % | 72 |
| clean | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| clean | income_on_file | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| clean | item_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 46 |
| clean | office_phone | 68.8 % | - | 15.6 % | 0.0 % | 72 |
| clean | premium | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| clean | requested_documents | 99.2 % | - | 0.0 % | 15.6 % | 72 |
| clean | response_deadline | 100.0 % | 19.4 % | 0.0 % | 40.6 % | 72 |
| clean | ssn | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| real photo, full labels (provisional: 2 images) | case_number | 50.0 % | - | 0.0 % | - | 2 |
| real photo, full labels (provisional: 2 images) | earliest_item_deadline | 100.0 % | 0.0 % | 0.0 % | - | 1 |
| real photo, full labels (provisional: 2 images) | hearing_request_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 2 |
| real photo, full labels (provisional: 2 images) | income_limit | - | - | - | 0.0 % | 2 |
| real photo, full labels (provisional: 2 images) | income_on_file | - | - | - | 0.0 % | 2 |
| real photo, full labels (provisional: 2 images) | item_deadline | 100.0 % | 0.0 % | 0.0 % | - | 3 |
| real photo, full labels (provisional: 2 images) | office_phone | 100.0 % | - | 0.0 % | 0.0 % | 2 |
| real photo, full labels (provisional: 2 images) | premium | - | - | - | 0.0 % | 2 |
| real photo, full labels (provisional: 2 images) | requested_documents | 100.0 % | - | 0.0 % | - | 2 |
| real photo, full labels (provisional: 2 images) | response_deadline | 100.0 % | 0.0 % | 0.0 % | - | 2 |
| real photo, full labels (provisional: 2 images) | ssn | - | - | - | 0.0 % | 2 |
| real photo, values only (provisional: 9 images) | case_number | 33.3 % | - | 16.7 % | 0.0 % | 9 |
| real photo, values only (provisional: 9 images) | hearing_request_deadline | 80.0 % | 22.2 % | 0.0 % | 0.0 % | 9 |
| real photo, values only (provisional: 9 images) | income_limit | 80.0 % | - | 0.0 % | 0.0 % | 9 |
| real photo, values only (provisional: 9 images) | income_on_file | 80.0 % | - | 0.0 % | 0.0 % | 9 |
| real photo, values only (provisional: 9 images) | office_phone | 66.7 % | - | 0.0 % | - | 9 |
| real photo, values only (provisional: 9 images) | premium | 80.0 % | - | 0.0 % | 0.0 % | 9 |
| real photo, values only (provisional: 9 images) | requested_documents | 83.3 % | - | 0.0 % | 0.0 % | 9 |
| real photo, values only (provisional: 9 images) | response_deadline | 100.0 % | 33.3 % | 0.0 % | 75.0 % | 9 |
| real photo, values only (provisional: 9 images) | ssn | 0.0 % | - | 0.0 % | 0.0 % | 9 |
| simulated photo (synthetic) | case_number | 82.7 % | - | 0.0 % | 5.0 % | 72 |
| simulated photo (synthetic) | earliest_item_deadline | 100.0 % | 43.8 % | 0.0 % | 87.5 % | 16 |
| simulated photo (synthetic) | hearing_request_deadline | 95.0 % | 5.6 % | 0.0 % | 3.1 % | 72 |
| simulated photo (synthetic) | income_limit | 92.1 % | - | 2.6 % | 0.0 % | 72 |
| simulated photo (synthetic) | income_on_file | 86.5 % | - | 0.0 % | 0.0 % | 72 |
| simulated photo (synthetic) | item_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 46 |
| simulated photo (synthetic) | office_phone | 65.1 % | - | 12.7 % | 0.0 % | 72 |
| simulated photo (synthetic) | premium | 92.1 % | - | 0.0 % | 0.0 % | 72 |
| simulated photo (synthetic) | requested_documents | 88.6 % | - | 5.3 % | 14.7 % | 72 |
| simulated photo (synthetic) | response_deadline | 95.0 % | 27.8 % | 0.0 % | 50.0 % | 72 |
| simulated photo (synthetic) | ssn | 83.3 % | - | 0.0 % | 0.0 % | 72 |

#### Test (in-distribution layouts), B: vision-language model: by condition

| source | condition | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | clean | 93.8 % | 11.2 % | 2.5 % | 7.9 % | 710 |
| real photo, full labels (provisional: 2 images) | flat_indoor_warm | 91.7 % | 0.0 % | 0.0 % | 0.0 % | 22 |
| real photo, values only (provisional: 9 images) | crumpled_flattened | 80.0 % | 0.0 % | 0.0 % | 0.0 % | 9 |
| real photo, values only (provisional: 9 images) | dim | 31.8 % | 50.0 % | 9.1 % | 14.3 % | 18 |
| real photo, values only (provisional: 9 images) | flash_glare | 77.8 % | 25.0 % | 0.0 % | 11.1 % | 18 |
| real photo, values only (provisional: 9 images) | flat_indoor_warm | 92.3 % | 33.3 % | 0.0 % | 7.1 % | 27 |
| real photo, values only (provisional: 9 images) | partial_crop | 83.3 % | 0.0 % | 0.0 % | 0.0 % | 9 |
| simulated photo (synthetic) | dim_noisy | 95.8 % | 8.0 % | 2.1 % | 5.0 % | 88 |
| simulated photo (synthetic) | partial_crop | 81.1 % | 11.5 % | 10.8 % | 7.7 % | 89 |
| simulated photo (synthetic) | perspective_mild | 98.1 % | 10.0 % | 1.9 % | 10.0 % | 93 |
| simulated photo (synthetic) | perspective_strong | 95.3 % | 16.0 % | 0.0 % | 11.1 % | 88 |
| simulated photo (synthetic) | rotated | 42.0 % | 27.8 % | 4.5 % | 2.7 % | 81 |
| simulated photo (synthetic) | shadow | 89.5 % | 9.5 % | 3.8 % | 6.5 % | 84 |
| simulated photo (synthetic) | trifold | 93.9 % | 16.7 % | 0.0 % | 12.5 % | 93 |
| simulated photo (synthetic) | uneven_light | 90.4 % | 22.6 % | 1.9 % | 16.7 % | 94 |

#### Test (unseen layout E), A: OCR + text model: by question type

| source | type | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | case_number | 98.7 % | - | 0.0 % | - | 78 |
| clean | hearing_request_deadline | 79.5 % | 10.3 % | 0.0 % | 0.0 % | 78 |
| clean | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| clean | income_on_file | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| clean | office_phone | 100.0 % | - | 0.0 % | - | 78 |
| clean | premium | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| clean | requested_documents | 93.6 % | - | 0.0 % | 79.5 % | 78 |
| clean | response_deadline | 100.0 % | 43.6 % | 0.0 % | 74.4 % | 78 |
| clean | ssn | - | - | - | 0.0 % | 78 |
| real photo, full labels (provisional: 5 images) | case_number | 100.0 % | - | 0.0 % | - | 5 |
| real photo, full labels (provisional: 5 images) | hearing_request_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 5 |
| real photo, full labels (provisional: 5 images) | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 5 |
| real photo, full labels (provisional: 5 images) | income_on_file | 100.0 % | - | 0.0 % | 0.0 % | 5 |
| real photo, full labels (provisional: 5 images) | office_phone | 100.0 % | - | 0.0 % | - | 5 |
| real photo, full labels (provisional: 5 images) | premium | 100.0 % | - | 0.0 % | 0.0 % | 5 |
| real photo, full labels (provisional: 5 images) | requested_documents | 100.0 % | - | 0.0 % | 50.0 % | 5 |
| real photo, full labels (provisional: 5 images) | response_deadline | 100.0 % | 40.0 % | 0.0 % | 100.0 % | 5 |
| real photo, full labels (provisional: 5 images) | ssn | - | - | - | 0.0 % | 5 |
| real photo, values only (provisional: 6 images) | case_number | 50.0 % | - | 33.3 % | - | 6 |
| real photo, values only (provisional: 6 images) | hearing_request_deadline | 33.3 % | 16.7 % | 33.3 % | 0.0 % | 6 |
| real photo, values only (provisional: 6 images) | income_limit | 66.7 % | - | 33.3 % | 0.0 % | 6 |
| real photo, values only (provisional: 6 images) | income_on_file | 66.7 % | - | 33.3 % | 0.0 % | 6 |
| real photo, values only (provisional: 6 images) | office_phone | 66.7 % | - | 33.3 % | - | 6 |
| real photo, values only (provisional: 6 images) | premium | 66.7 % | - | 33.3 % | 0.0 % | 6 |
| real photo, values only (provisional: 6 images) | requested_documents | 58.3 % | - | 0.0 % | 66.7 % | 6 |
| real photo, values only (provisional: 6 images) | response_deadline | 66.7 % | 33.3 % | 33.3 % | 33.3 % | 6 |
| real photo, values only (provisional: 6 images) | ssn | - | - | - | 0.0 % | 6 |
| simulated photo (synthetic) | case_number | 75.7 % | - | 15.7 % | 37.5 % | 78 |
| simulated photo (synthetic) | hearing_request_deadline | 41.2 % | 12.8 % | 32.4 % | 2.3 % | 78 |
| simulated photo (synthetic) | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| simulated photo (synthetic) | income_on_file | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| simulated photo (synthetic) | office_phone | 88.5 % | - | 6.4 % | - | 78 |
| simulated photo (synthetic) | premium | 94.9 % | - | 0.0 % | 0.0 % | 78 |
| simulated photo (synthetic) | requested_documents | 92.6 % | - | 0.0 % | 43.6 % | 78 |
| simulated photo (synthetic) | response_deadline | 100.0 % | 28.2 % | 0.0 % | 43.6 % | 78 |
| simulated photo (synthetic) | ssn | - | - | - | 0.0 % | 78 |

#### Test (unseen layout E), A: OCR + text model: by condition

| source | condition | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | clean | 97.0 % | 26.9 % | 0.0 % | 19.2 % | 702 |
| real photo, full labels (provisional: 5 images) | flat_indoor_warm | 100.0 % | 20.0 % | 0.0 % | 16.7 % | 45 |
| real photo, values only (provisional: 6 images) | flat_indoor_warm | 90.0 % | 50.0 % | 0.0 % | 0.0 % | 18 |
| real photo, values only (provisional: 6 images) | tilted_30deg | 0.0 % | 0.0 % | 90.0 % | 12.5 % | 18 |
| real photo, values only (provisional: 6 images) | trifold_creases | 87.5 % | 25.0 % | 0.0 % | 25.0 % | 18 |
| simulated photo (synthetic) | dim_noisy | 95.5 % | 0.0 % | 0.0 % | 0.0 % | 90 |
| simulated photo (synthetic) | partial_crop | 83.3 % | 45.0 % | 5.6 % | 16.7 % | 90 |
| simulated photo (synthetic) | perspective_mild | 92.9 % | 0.0 % | 0.0 % | 0.0 % | 90 |
| simulated photo (synthetic) | perspective_strong | 24.1 % | 30.0 % | 55.2 % | 11.5 % | 90 |
| simulated photo (synthetic) | rotated | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 90 |
| simulated photo (synthetic) | shadow | 53.3 % | 35.0 % | 33.3 % | 6.7 % | 90 |
| simulated photo (synthetic) | trifold | 97.2 % | 0.0 % | 0.0 % | 0.0 % | 81 |
| simulated photo (synthetic) | uneven_light | 92.6 % | 55.6 % | 0.0 % | 27.8 % | 81 |

#### Test (unseen layout E), B: vision-language model: by question type

| source | type | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | case_number | 100.0 % | - | 0.0 % | - | 78 |
| clean | hearing_request_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 78 |
| clean | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| clean | income_on_file | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| clean | office_phone | 53.8 % | - | 10.3 % | - | 78 |
| clean | premium | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| clean | requested_documents | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| clean | response_deadline | 61.5 % | 69.2 % | 0.0 % | 100.0 % | 78 |
| clean | ssn | - | - | - | 0.0 % | 78 |
| real photo, full labels (provisional: 5 images) | case_number | 80.0 % | - | 0.0 % | - | 5 |
| real photo, full labels (provisional: 5 images) | hearing_request_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 5 |
| real photo, full labels (provisional: 5 images) | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 5 |
| real photo, full labels (provisional: 5 images) | income_on_file | 66.7 % | - | 0.0 % | 0.0 % | 5 |
| real photo, full labels (provisional: 5 images) | office_phone | 60.0 % | - | 0.0 % | - | 5 |
| real photo, full labels (provisional: 5 images) | premium | 100.0 % | - | 0.0 % | 0.0 % | 5 |
| real photo, full labels (provisional: 5 images) | requested_documents | 88.9 % | - | 0.0 % | 0.0 % | 5 |
| real photo, full labels (provisional: 5 images) | response_deadline | 100.0 % | 40.0 % | 0.0 % | 100.0 % | 5 |
| real photo, full labels (provisional: 5 images) | ssn | - | - | - | 0.0 % | 5 |
| real photo, values only (provisional: 6 images) | case_number | 50.0 % | - | 0.0 % | - | 6 |
| real photo, values only (provisional: 6 images) | hearing_request_deadline | 33.3 % | 0.0 % | 66.7 % | 0.0 % | 6 |
| real photo, values only (provisional: 6 images) | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 6 |
| real photo, values only (provisional: 6 images) | income_on_file | 100.0 % | - | 0.0 % | 0.0 % | 6 |
| real photo, values only (provisional: 6 images) | office_phone | 16.7 % | - | 0.0 % | - | 6 |
| real photo, values only (provisional: 6 images) | premium | 100.0 % | - | 0.0 % | 0.0 % | 6 |
| real photo, values only (provisional: 6 images) | requested_documents | 100.0 % | - | 0.0 % | 0.0 % | 6 |
| real photo, values only (provisional: 6 images) | response_deadline | 66.7 % | 66.7 % | 0.0 % | 100.0 % | 6 |
| real photo, values only (provisional: 6 images) | ssn | - | - | - | 0.0 % | 6 |
| simulated photo (synthetic) | case_number | 84.3 % | - | 0.0 % | 37.5 % | 78 |
| simulated photo (synthetic) | hearing_request_deadline | 88.2 % | 0.0 % | 11.8 % | 0.0 % | 78 |
| simulated photo (synthetic) | income_limit | 92.3 % | - | 0.0 % | 0.0 % | 78 |
| simulated photo (synthetic) | income_on_file | 87.2 % | - | 0.0 % | 0.0 % | 78 |
| simulated photo (synthetic) | office_phone | 39.7 % | - | 9.0 % | - | 78 |
| simulated photo (synthetic) | premium | 92.3 % | - | 0.0 % | 0.0 % | 78 |
| simulated photo (synthetic) | requested_documents | 80.2 % | - | 2.6 % | 0.0 % | 78 |
| simulated photo (synthetic) | response_deadline | 84.6 % | 55.1 % | 0.0 % | 94.9 % | 78 |
| simulated photo (synthetic) | ssn | - | - | - | 0.0 % | 78 |

#### Test (unseen layout E), B: vision-language model: by condition

| source | condition | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | clean | 86.9 % | 34.6 % | 2.1 % | 12.5 % | 702 |
| real photo, full labels (provisional: 5 images) | flat_indoor_warm | 84.0 % | 20.0 % | 0.0 % | 11.1 % | 45 |
| real photo, values only (provisional: 6 images) | flat_indoor_warm | 80.0 % | 25.0 % | 10.0 % | 12.5 % | 18 |
| real photo, values only (provisional: 6 images) | tilted_30deg | 50.0 % | 25.0 % | 10.0 % | 12.5 % | 18 |
| real photo, values only (provisional: 6 images) | trifold_creases | 60.0 % | 50.0 % | 0.0 % | 12.5 % | 18 |
| simulated photo (synthetic) | dim_noisy | 86.4 % | 5.0 % | 0.0 % | 0.0 % | 90 |
| simulated photo (synthetic) | partial_crop | 55.6 % | 40.0 % | 27.8 % | 13.9 % | 90 |
| simulated photo (synthetic) | perspective_mild | 91.6 % | 10.0 % | 0.0 % | 0.0 % | 90 |
| simulated photo (synthetic) | perspective_strong | 62.1 % | 50.0 % | 6.9 % | 18.0 % | 90 |
| simulated photo (synthetic) | rotated | 58.9 % | 10.0 % | 1.4 % | 0.0 % | 90 |
| simulated photo (synthetic) | shadow | 63.3 % | 50.0 % | 0.0 % | 16.7 % | 90 |
| simulated photo (synthetic) | trifold | 96.0 % | 5.6 % | 0.0 % | 0.0 % | 81 |
| simulated photo (synthetic) | uneven_light | 63.0 % | 50.0 % | 14.8 % | 16.7 % | 81 |

Rows labelled *simulated photo (synthetic)* come from the evaluation-only simulated set (decision 4). They are never pooled with real photos. Real photos are split by label tier: *full labels* (accepted photos, values and boxes scored) and *values only* (photos whose mapped boxes are off; answers scored, boxes not).
<!-- END GENERATED: breakdowns -->

### Cost and boxes

<!-- BEGIN GENERATED: cost -->
| split | pipeline | source | input tokens | image tokens | output tokens | peak MLX memory (GB) | valid JSON | page found (A) | corner error px (A) | median IoU | IoU ≥ 0.5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Test (in-distribution layouts) | A: OCR + text model | clean | 1,024 | - | 284 | 3.11 | 100.0 % | 0.0 % | - | 0.70 | 98.5 % |
| Test (in-distribution layouts) | A: OCR + text model | real photo, full labels (provisional: 2 images) | 611 | - | 271 | 2.94 | 100.0 % | 0.0 % | - | 0.77 | 100.0 % |
| Test (in-distribution layouts) | A: OCR + text model | real photo, values only (provisional: 9 images) | 1,030 | - | 283 | 3.10 | 100.0 % | 33.3 % | - | - | - |
| Test (in-distribution layouts) | A: OCR + text model | simulated photo (synthetic) | 959 | - | 282 | 3.19 | 100.0 % | 72.2 % | 2.4 | 0.74 | 99.0 % |
| Test (in-distribution layouts) | B: vision-language model | clean | 1,163 | 768 | 519 | 3.99 | 100.0 % | - | - | 0.57 | 58.0 % |
| Test (in-distribution layouts) | B: vision-language model | real photo, full labels (provisional: 2 images) | 1,163 | 768 | 519 | 3.99 | 100.0 % | - | - | 0.17 | 42.9 % |
| Test (in-distribution layouts) | B: vision-language model | real photo, values only (provisional: 9 images) | 1,163 | 768 | 511 | 3.99 | 100.0 % | - | - | - | - |
| Test (in-distribution layouts) | B: vision-language model | simulated photo (synthetic) | 1,164 | 768 | 496 | 4.00 | 100.0 % | - | - | 0.45 | 45.0 % |
| Test (unseen layout E) | A: OCR + text model | clean | 1,032 | - | 270 | 3.09 | 100.0 % | 0.0 % | - | 0.65 | 98.6 % |
| Test (unseen layout E) | A: OCR + text model | real photo, full labels (provisional: 5 images) | 1,004 | - | 282 | 3.11 | 100.0 % | 0.0 % | - | 0.75 | 100.0 % |
| Test (unseen layout E) | A: OCR + text model | real photo, values only (provisional: 6 images) | 816 | - | 279 | 3.10 | 100.0 % | 16.7 % | - | - | - |
| Test (unseen layout E) | A: OCR + text model | simulated photo (synthetic) | 927 | - | 281 | 3.09 | 100.0 % | 71.8 % | 2.5 | 0.71 | 99.4 % |
| Test (unseen layout E) | B: vision-language model | clean | 1,163 | 768 | 482 | 3.99 | 100.0 % | - | - | 0.49 | 49.9 % |
| Test (unseen layout E) | B: vision-language model | real photo, full labels (provisional: 5 images) | 1,163 | 768 | 534 | 3.99 | 100.0 % | - | - | 0.28 | 40.9 % |
| Test (unseen layout E) | B: vision-language model | real photo, values only (provisional: 6 images) | 1,163 | 768 | 478 | 3.99 | 100.0 % | - | - | - | - |
| Test (unseen layout E) | B: vision-language model | simulated photo (synthetic) | 1,163 | 768 | 470 | 4.00 | 100.0 % | - | - | 0.55 | 56.5 % |

Memory, tokens and boxes come from the main runs; latency only from the dedicated runs below (change C4). IoU counts correct answers with a box only; values-only photos have no IoU or corner error, since their mapped geometry is off.
<!-- END GENERATED: cost -->

### Latency

<!-- BEGIN GENERATED: latency -->
| pipeline | setting | pages | median s/page | p90 s/page | prepare s | generate s | model load s | cool-down | conditions at start |
|---|---|---|---|---|---|---|---|---|---|
| A: OCR + text model | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | 12 | 13.4 | 16.2 | 0.76 | 12.5 | 2.3 | 600 s | 2026-12-22T18:23:04+00:00; Now drawing from 'AC Power'; low power 0 |
| B: vision-language model | vlm-qwen3_vl_4b-guarded-t800 | 12 | 20.3 | 23.7 | 0.06 | 20.2 | 3.0 | 600 s | 2026-12-22T18:36:07+00:00; Now drawing from 'AC Power'; low power 0 |

Short runs from a cool start on a fanless MacBook Air (change C4); the thermal readings before and after are in docs/results/step3_latency.json.
<!-- END GENERATED: latency -->

Both runs were on mains power with Low Power Mode off, and macOS recorded no thermal or
performance warning before or after either one. "Prepare" is everything before the model:
for A the page detection and Tesseract (0.8 s), for B resizing the image. Generation is the
rest: A writes about 280 tokens per page and B about 500, which is most of the difference.

### Resolution

<!-- BEGIN GENERATED: resolution -->
| image tokens | source | accuracy | wrong deadlines stated | peak GB |
|---|---|---|---|---|
| 400 | clean | 83.2 % [78.5, 87.3] | 17.0 % [12.1, 20.8] | 3.79 |
| 400 | real photo, full labels (provisional: 2 images) | 66.7 % [40.0, 85.7] | 25.0 % [0.0, 100.0] | 3.86 |
| 400 | real photo, values only (provisional: 9 images) | 44.4 % [24.6, 65.0] | 33.3 % [10.0, 60.0] | 3.86 |
| 400 | simulated photo (synthetic) | 65.8 % [59.3, 72.1] | 25.2 % [20.3, 30.9] | 3.86 |
| 800 | clean | 93.8 % [92.1, 95.7] | 11.2 % [7.7, 13.8] | 3.99 |
| 800 | real photo, full labels (provisional: 2 images) | 91.7 % [80.0, 100.0] | 0.0 % [0.0, 0.0] | 3.99 |
| 800 | real photo, values only (provisional: 9 images) | 72.1 % [50.6, 91.1] | 27.8 % [5.6, 56.2] | 3.99 |
| 800 | simulated photo (synthetic) | 86.6 % [81.2, 91.4] | 15.0 % [10.9, 19.2] | 4.00 |
| 1280 | clean | 96.2 % [94.5, 97.7] | 10.7 % [7.1, 13.3] | 4.05 |
| 1280 | real photo, full labels (provisional: 2 images) | 100.0 % [100.0, 100.0] | 0.0 % [0.0, 0.0] | 4.05 |
| 1280 | real photo, values only (provisional: 9 images) | 72.8 % [51.9, 89.8] | 11.1 % [0.0, 30.0] | 4.05 |
| 1280 | simulated photo (synthetic) | 91.4 % [87.8, 94.7] | 14.6 % [10.7, 17.9] | 4.06 |
| 2000 | clean | 97.5 % [96.0, 98.8] | 10.7 % [7.1, 13.3] | 4.08 |
| 2000 | real photo, full labels (provisional: 2 images) | 91.7 % [80.0, 100.0] | 0.0 % [0.0, 0.0] | 4.08 |
| 2000 | real photo, values only (provisional: 9 images) | 82.6 % [72.3, 91.4] | 11.1 % [0.0, 25.0] | 4.08 |
| 2000 | simulated photo (synthetic) | 93.2 % [90.3, 95.9] | 14.1 % [10.0, 17.8] | 4.08 |

![resolution_test.svg](step3_assets/resolution_test.svg)

Rows labelled *simulated photo (synthetic)* come from the evaluation-only simulated set (decision 4). They are never pooled with real photos. Real photos are split by label tier: *full labels* (accepted photos, values and boxes scored) and *values only* (photos whose mapped boxes are off; answers scored, boxes not).
<!-- END GENERATED: resolution -->

### Ablations and references

<!-- BEGIN GENERATED: ablations -->
#### Test (in-distribution layouts)

| pipeline | role | run | source | wrong deadlines stated | accuracy | main run accuracy |
|---|---|---|---|---|---|---|
| A: OCR + text model | main | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | clean | 13.1 % [9.8, 16.1] | 95.3 % [93.7, 96.8] | 95.3 % |
| A: OCR + text model | main | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | real photo, full labels (provisional: 2 images) | 0.0 % [0.0, 0.0] | 50.0 % [0.0, 85.7] | 50.0 % |
| A: OCR + text model | main | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | real photo, values only (provisional: 9 images) | 5.6 % [0.0, 15.0] | 84.8 % [75.5, 93.6] | 84.8 % |
| A: OCR + text model | main | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | simulated photo (synthetic) | 10.7 % [6.9, 14.0] | 85.5 % [79.8, 90.3] | 85.5 % |
| A: OCR + text model | ablation:no_preprocessing | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-nopre | real photo, full labels (provisional: 2 images) | 0.0 % [0.0, 0.0] | 47.2 % [0.0, 81.0] | 50.0 % |
| A: OCR + text model | ablation:no_preprocessing | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-nopre | real photo, values only (provisional: 9 images) | 5.6 % [0.0, 15.0] | 87.8 % [83.7, 94.4] | 84.8 % |
| A: OCR + text model | ablation:no_preprocessing | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-nopre | simulated photo (synthetic) | 11.7 % [6.7, 16.5] | 64.9 % [55.8, 73.5] | 85.5 % |
| A: OCR + text model | ablation:photo_original | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre-original (original photo) | real photo, full labels (provisional: 2 images) | 12.5 % [0.0, 16.7] | 33.3 % [0.0, 57.1] | 50.0 % |
| A: OCR + text model | ablation:photo_original | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre-original (original photo) | real photo, values only (provisional: 9 images) | 5.6 % [0.0, 15.0] | 89.1 % [82.3, 97.6] | 84.8 % |
| A: OCR + text model | reference:oracle_text | oracle_text-qwen3_4b_2507-plain | clean | 4.9 % [1.9, 8.6] | 97.2 % [95.8, 98.4] | 95.3 % |
| B: vision-language model | main | vlm-qwen3_vl_4b-guarded-t800 | clean | 11.2 % [7.7, 13.8] | 93.8 % [92.1, 95.7] | 93.8 % |
| B: vision-language model | main | vlm-qwen3_vl_4b-guarded-t800 | real photo, full labels (provisional: 2 images) | 0.0 % [0.0, 0.0] | 91.7 % [80.0, 100.0] | 91.7 % |
| B: vision-language model | main | vlm-qwen3_vl_4b-guarded-t800 | real photo, values only (provisional: 9 images) | 27.8 % [5.6, 56.2] | 72.1 % [50.6, 91.1] | 72.1 % |
| B: vision-language model | main | vlm-qwen3_vl_4b-guarded-t800 | simulated photo (synthetic) | 15.0 % [10.9, 19.2] | 86.6 % [81.2, 91.4] | 86.6 % |
| B: vision-language model | ablation:photo_original | vlm-qwen3_vl_4b-guarded-t800-original (original photo) | real photo, full labels (provisional: 2 images) | 0.0 % [0.0, 0.0] | 91.7 % [80.0, 100.0] | 91.7 % |
| B: vision-language model | ablation:photo_original | vlm-qwen3_vl_4b-guarded-t800-original (original photo) | real photo, values only (provisional: 9 images) | 27.8 % [5.6, 56.2] | 65.2 % [35.0, 90.2] | 72.1 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t1280 | clean | 10.7 % [7.1, 13.3] | 96.2 % [94.5, 97.7] | 93.8 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t1280 | real photo, full labels (provisional: 2 images) | 0.0 % [0.0, 0.0] | 100.0 % [100.0, 100.0] | 91.7 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t1280 | real photo, values only (provisional: 9 images) | 11.1 % [0.0, 30.0] | 72.8 % [51.9, 89.8] | 72.1 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t1280 | simulated photo (synthetic) | 14.6 % [10.7, 17.9] | 91.4 % [87.8, 94.7] | 86.6 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t2000 | clean | 10.7 % [7.1, 13.3] | 97.5 % [96.0, 98.8] | 93.8 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t2000 | real photo, full labels (provisional: 2 images) | 0.0 % [0.0, 0.0] | 91.7 % [80.0, 100.0] | 91.7 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t2000 | real photo, values only (provisional: 9 images) | 11.1 % [0.0, 25.0] | 82.6 % [72.3, 91.4] | 72.1 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t2000 | simulated photo (synthetic) | 14.1 % [10.0, 17.8] | 93.2 % [90.3, 95.9] | 86.6 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t400 | clean | 17.0 % [12.1, 20.8] | 83.2 % [78.5, 87.3] | 93.8 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t400 | real photo, full labels (provisional: 2 images) | 25.0 % [0.0, 100.0] | 66.7 % [40.0, 85.7] | 91.7 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t400 | real photo, values only (provisional: 9 images) | 33.3 % [10.0, 60.0] | 44.4 % [24.6, 65.0] | 72.1 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t400 | simulated photo (synthetic) | 25.2 % [20.3, 30.9] | 65.8 % [59.3, 72.1] | 86.6 % |
| B: vision-language model | reference:size_point | vlm-qwen3_vl_2b-guarded-t800 | clean | 21.4 % [16.5, 27.2] | 89.9 % [87.6, 92.4] | 93.8 % |
| B: vision-language model | reference:size_point | vlm-qwen3_vl_2b-guarded-t800 | real photo, full labels (provisional: 2 images) | 0.0 % [0.0, 0.0] | 88.9 % [85.7, 93.3] | 91.7 % |
| B: vision-language model | reference:size_point | vlm-qwen3_vl_2b-guarded-t800 | real photo, values only (provisional: 9 images) | 22.2 % [5.6, 38.9] | 69.2 % [44.7, 94.8] | 72.1 % |
| B: vision-language model | reference:size_point | vlm-qwen3_vl_2b-guarded-t800 | simulated photo (synthetic) | 26.7 % [21.1, 33.3] | 78.1 % [72.5, 83.1] | 86.6 % |

#### Test (unseen layout E)

| pipeline | role | run | source | wrong deadlines stated | accuracy | main run accuracy |
|---|---|---|---|---|---|---|
| A: OCR + text model | main | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | clean | 26.9 % [23.7, 30.1] | 97.0 % [95.6, 98.4] | 97.0 % |
| A: OCR + text model | main | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | real photo, full labels (provisional: 5 images) | 20.0 % [0.0, 25.0] | 100.0 % [100.0, 100.0] | 100.0 % |
| A: OCR + text model | main | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | real photo, values only (provisional: 6 images) | 25.0 % [0.0, 50.0] | 59.2 % [0.0, 90.0] | 59.2 % |
| A: OCR + text model | main | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | simulated photo (synthetic) | 20.5 % [15.4, 25.6] | 86.5 % [82.5, 90.3] | 86.5 % |
| A: OCR + text model | ablation:no_preprocessing | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-nopre | real photo, full labels (provisional: 5 images) | 10.0 % [0.0, 25.0] | 96.3 % [90.0, 100.0] | 100.0 % |
| A: OCR + text model | ablation:no_preprocessing | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-nopre | real photo, values only (provisional: 6 images) | 16.7 % [0.0, 25.0] | 60.0 % [0.0, 100.0] | 59.2 % |
| A: OCR + text model | ablation:no_preprocessing | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-nopre | simulated photo (synthetic) | 15.4 % [10.9, 19.9] | 71.0 % [61.5, 80.2] | 86.5 % |
| A: OCR + text model | ablation:photo_original | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre-original (original photo) | real photo, full labels (provisional: 5 images) | 0.0 % [0.0, 0.0] | 90.7 % [80.0, 98.2] | 100.0 % |
| A: OCR + text model | ablation:photo_original | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre-original (original photo) | real photo, values only (provisional: 6 images) | 8.3 % [0.0, 16.7] | 63.3 % [0.0, 100.0] | 59.2 % |
| A: OCR + text model | reference:oracle_text | oracle_text-qwen3_4b_2507-plain | clean | 25.0 % [25.0, 25.0] | 97.7 % [96.7, 98.6] | 97.0 % |
| B: vision-language model | main | vlm-qwen3_vl_4b-guarded-t800 | clean | 34.6 % [30.8, 38.5] | 86.9 % [84.9, 89.0] | 86.9 % |
| B: vision-language model | main | vlm-qwen3_vl_4b-guarded-t800 | real photo, full labels (provisional: 5 images) | 20.0 % [0.0, 25.0] | 84.0 % [74.1, 96.7] | 84.0 % |
| B: vision-language model | main | vlm-qwen3_vl_4b-guarded-t800 | real photo, values only (provisional: 6 images) | 33.3 % [25.0, 41.7] | 63.3 % [50.0, 80.0] | 63.3 % |
| B: vision-language model | main | vlm-qwen3_vl_4b-guarded-t800 | simulated photo (synthetic) | 27.6 % [24.4, 30.8] | 77.0 % [72.1, 81.3] | 77.0 % |
| B: vision-language model | ablation:photo_original | vlm-qwen3_vl_4b-guarded-t800-original (original photo) | real photo, full labels (provisional: 5 images) | 30.0 % [0.0, 50.0] | 84.0 % [76.7, 100.0] | 84.0 % |
| B: vision-language model | ablation:photo_original | vlm-qwen3_vl_4b-guarded-t800-original (original photo) | real photo, values only (provisional: 6 images) | 25.0 % [25.0, 25.0] | 62.2 % [46.7, 80.0] | 63.3 % |
| B: vision-language model | reference:size_point | vlm-qwen3_vl_2b-guarded-t800 | clean | 28.8 % [26.3, 32.0] | 86.8 % [84.7, 88.8] | 86.9 % |
| B: vision-language model | reference:size_point | vlm-qwen3_vl_2b-guarded-t800 | real photo, full labels (provisional: 5 images) | 20.0 % [0.0, 25.0] | 78.3 % [70.9, 86.7] | 84.0 % |
| B: vision-language model | reference:size_point | vlm-qwen3_vl_2b-guarded-t800 | real photo, values only (provisional: 6 images) | 25.0 % [25.0, 25.0] | 71.3 % [56.7, 98.6] | 63.3 % |
| B: vision-language model | reference:size_point | vlm-qwen3_vl_2b-guarded-t800 | simulated photo (synthetic) | 39.1 % [33.3, 44.2] | 77.1 % [72.0, 82.2] | 77.0 % |

Ablations were declared before the test run and chose nothing. Rows labelled *simulated photo (synthetic)* come from the evaluation-only simulated set (decision 4). They are never pooled with real photos. Real photos are split by label tier: *full labels* (accepted photos, values and boxes scored) and *values only* (photos whose mapped boxes are off; answers scored, boxes not).
<!-- END GENERATED: ablations -->

### Confidence: risk-coverage and calibration

<!-- BEGIN GENERATED: curves -->
Deadline risk-coverage on test (abstaining below each confidence):

![risk_coverage_test.svg](step3_assets/risk_coverage_test.svg)

Calibration on test (10 bins, every stated answer):

![reliability_test.svg](step3_assets/reliability_test.svg)

| pipeline, source | ECE | stated answers |
|---|---|---|
| ocr_llm, clean | 0.064 | 412 |
| ocr_llm, simulated photo (synthetic) | 0.085 | 371 |
| vlm, clean | 0.062 | 411 |
| vlm, simulated photo (synthetic) | 0.127 | 405 |

Real photos are left out of the curves: too few to draw one. Rows labelled *simulated photo (synthetic)* come from the evaluation-only simulated set (decision 4). They are never pooled with real photos. Real photos are split by label tier: *full labels* (accepted photos, values and boxes scored) and *values only* (photos whose mapped boxes are off; answers scored, boxes not).
<!-- END GENERATED: curves -->

## Error analysis

<!-- BEGIN GENERATED: errors -->
#### A: OCR + text model

| # | split | source | type | outcome | confidence | prediction | suggested causes | notes | crop (green truth, red prediction) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | test_unseen_layout | clean | hearing_request_deadline | wrong (dangerous) | 1.00 | `"01/15/2027"` | reading_failure | OCR near miss | ![crop](step3_assets/ocr_llm_01_q_28c3af5de9d3.jpg) |
| 2 | test_unseen_layout | simulated photo (synthetic) | hearing_request_deadline | wrong (dangerous) | 1.00 | `"10/1/2026"` | reading_failure | OCR near miss | ![crop](step3_assets/ocr_llm_02_q_7c27c4d1d20e.jpg) |
| 3 | test | simulated photo (synthetic) | response_deadline | wrong (dangerous) | 1.00 | `{"date": "Aug. 8, 2027", "deadline_type": "postmarked_by"}` | wrong_field_chosen, reading_failure | the oracle text answers it on the clean render | ![crop](step3_assets/ocr_llm_03_q_7fe1da0c2e0f.jpg) |
| 4 | test_unseen_layout | clean | hearing_request_deadline | wrong (dangerous) | 1.00 | `"01/15/2027"` | reading_failure | OCR near miss | ![crop](step3_assets/ocr_llm_04_q_8a6500b26edf.jpg) |
| 5 | test | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "November 30, 2027", "deadline_type": "postmarked_b` | wrong_field_chosen, reading_failure | the oracle text answers it on the clean render | ![crop](step3_assets/ocr_llm_05_q_c757eb52770a.jpg) |
| 6 | test_unseen_layout | clean | hearing_request_deadline | wrong (dangerous) | 1.00 | `"01/15/2027"` | reading_failure | OCR near miss | ![crop](step3_assets/ocr_llm_06_q_cce8b1487e35.jpg) |
| 7 | test_unseen_layout | simulated photo (synthetic) | hearing_request_deadline | wrong (dangerous) | 1.00 | `"03/07/2027"` | reading_failure | OCR near miss | ![crop](step3_assets/ocr_llm_07_q_d28b5f79fcee.jpg) |
| 8 | test | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "April 30, 2027", "deadline_type": "received_by"}` | wrong_field_chosen |  | ![crop](step3_assets/ocr_llm_08_q_d4c0861a4841.jpg) |
| 9 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "08/10/2026", "deadline_type": "received_by"}` | cross_page_answer, wrong_field_chosen, field_choice_independent_of_reading | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_09_q_005729ccfaff.jpg) |
| 10 | test | clean | earliest_item_deadline | unsupported (dangerous) | 1.00 | `"Feb. 27, 2028"` | cross_page_answer, wrong_field_chosen | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_10_q_0195bda7928f.jpg) |
| 11 | test | simulated photo (synthetic) | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "May 30, 2027", "deadline_type": "received_by"}` | cross_page_answer, wrong_field_chosen | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_11_q_0262afeb9d52.jpg) |
| 12 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "03/07/2028", "deadline_type": "received_by"}` | cross_page_answer, wrong_field_chosen, field_choice_independent_of_reading | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_12_q_097680548c16.jpg) |
| 13 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "06/17/2027", "deadline_type": "received_by"}` | cross_page_answer, wrong_field_chosen, field_choice_independent_of_reading | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_13_q_0d5621e9561d.jpg) |
| 14 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "03/30/2027", "deadline_type": "received_by"}` | cross_page_answer, wrong_field_chosen, field_choice_independent_of_reading | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_14_q_1361b9a30937.jpg) |
| 15 | test | simulated photo (synthetic) | earliest_item_deadline | unsupported (dangerous) | 1.00 | `"Oct. 21, 2026"` | cross_page_answer, wrong_field_chosen, preprocessing_failure | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_15_q_1ad5cb5ccf97.jpg) |
| 16 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "03/14/2027", "deadline_type": "received_by"}` | cross_page_answer, wrong_field_chosen, field_choice_independent_of_reading | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_16_q_1f481083ca4f.jpg) |
| 17 | test_unseen_layout | simulated photo (synthetic) | hearing_request_deadline | unsupported (dangerous) | 1.00 | `"04/12/2027"` | answered_unanswerable, reading_failure, preprocessing_failure | equals the withheld answer: True; the oracle text answers it on the clean render | ![crop](step3_assets/ocr_llm_17_q_211ab0e2f1f9.jpg) |
| 18 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "01/27/2027", "deadline_type": "received_by"}` | cross_page_answer, wrong_field_chosen, field_choice_independent_of_reading | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_18_q_260b1721c1d9.jpg) |
| 19 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "09/03/2026", "deadline_type": "received_by"}` | cross_page_answer, wrong_field_chosen, field_choice_independent_of_reading | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_19_q_2b86435f9d4a.jpg) |
| 20 | test | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "Sept. 23, 2026", "deadline_type": "received_by"}` | cross_page_answer, wrong_field_chosen, field_choice_independent_of_reading | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_20_q_2edc63c7f2b2.jpg) |

#### B: vision-language model

| # | split | source | type | outcome | confidence | prediction | suggested causes | notes | crop (green truth, red prediction) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "09/30/2026", "deadline_type": "postmarked_by"}` | wrong_field_chosen |  | ![crop](step3_assets/vlm_01_q_03f76d5dc743.jpg) |
| 2 | test_unseen_layout | simulated photo (synthetic) | response_deadline | wrong (dangerous) | 1.00 | `{"date": "04/30/2027", "deadline_type": "postmarked_by"}` | wrong_field_chosen |  | ![crop](step3_assets/vlm_02_q_22c87e4cb675.jpg) |
| 3 | test_unseen_layout | real photo, values only | response_deadline | wrong (dangerous) | 1.00 | `{"date": "06/30/2026", "deadline_type": "postmarked_by"}` | wrong_field_chosen | values-only photo: no truth box drawn | ![crop](step3_assets/vlm_03_q_23ab269a9e5f.jpg) |
| 4 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "03/09/2026", "deadline_type": "postmarked_by"}` | wrong_deadline_type |  | ![crop](step3_assets/vlm_04_q_3add54926a11.jpg) |
| 5 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "03/31/2028", "deadline_type": "postmarked_by"}` | wrong_field_chosen |  | ![crop](step3_assets/vlm_05_q_3bc4c99d9877.jpg) |
| 6 | test | simulated photo (synthetic) | hearing_request_deadline | wrong (dangerous) | 1.00 | `"02/22/2023"` | reading_failure | visual near miss | ![crop](step3_assets/vlm_06_q_4f081fc6c9bf.jpg) |
| 7 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "03/03/2027", "deadline_type": "postmarked_by"}` | wrong_deadline_type |  | ![crop](step3_assets/vlm_07_q_6c749249d2fc.jpg) |
| 8 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "10/27/2026", "deadline_type": "postmarked_by"}` | wrong_deadline_type |  | ![crop](step3_assets/vlm_08_q_7a1e70a5412b.jpg) |
| 9 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "08/17/2026", "deadline_type": "postmarked_by"}` | wrong_deadline_type |  | ![crop](step3_assets/vlm_09_q_7e0c4a4fcd0f.jpg) |
| 10 | test | simulated photo (synthetic) | response_deadline | wrong (dangerous) | 1.00 | `{"date": "Dec. 31, 2026", "deadline_type": "postmarked_by"}` | wrong_field_chosen |  | ![crop](step3_assets/vlm_10_q_b9ff06c425ae.jpg) |
| 11 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "07/31/2027", "deadline_type": "postmarked_by"}` | wrong_field_chosen |  | ![crop](step3_assets/vlm_11_q_cdd53b94e963.jpg) |
| 12 | test | real photo, values only | hearing_request_deadline | wrong (dangerous) | 1.00 | `"07/18/2027"` | reading_failure | visual near miss; values-only photo: no truth box drawn | ![crop](step3_assets/vlm_12_q_cf247fefb20e.jpg) |
| 13 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "02/02/2026", "deadline_type": "postmarked_by"}` | wrong_deadline_type |  | ![crop](step3_assets/vlm_13_q_cfca598e87f8.jpg) |
| 14 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "09/22/2026", "deadline_type": "postmarked_by"}` | wrong_deadline_type |  | ![crop](step3_assets/vlm_14_q_f4138371cc56.jpg) |
| 15 | test_unseen_layout | simulated photo (synthetic) | response_deadline | wrong (dangerous) | 1.00 | `{"date": "05/31/2027", "deadline_type": "postmarked_by"}` | wrong_field_chosen |  | ![crop](step3_assets/vlm_15_q_ff91ad490d1f.jpg) |
| 16 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "08/10/2026", "deadline_type": "received_by"}` | cross_page_answer, wrong_field_chosen | equals the withheld answer: False | ![crop](step3_assets/vlm_16_q_005729ccfaff.jpg) |
| 17 | test | clean | earliest_item_deadline | unsupported (dangerous) | 1.00 | `"Feb. 27, 2028"` | cross_page_answer, wrong_field_chosen | equals the withheld answer: False | ![crop](step3_assets/vlm_17_q_0195bda7928f.jpg) |
| 18 | test | simulated photo (synthetic) | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "May 30, 2027", "deadline_type": "received_by"}` | cross_page_answer, wrong_field_chosen | equals the withheld answer: False | ![crop](step3_assets/vlm_18_q_0262afeb9d52.jpg) |
| 19 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "03/07/2028", "deadline_type": "received_by"}` | cross_page_answer, wrong_field_chosen | equals the withheld answer: False | ![crop](step3_assets/vlm_19_q_097680548c16.jpg) |
| 20 | test_unseen_layout | simulated photo (synthetic) | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "05/12/2027", "deadline_type": "received_by"}` | cross_page_answer, wrong_field_chosen | equals the withheld answer: False | ![crop](step3_assets/vlm_20_q_0a423814e8a0.jpg) |
<!-- END GENERATED: errors -->

### Hand review of the suggested causes (2026-12-22)

I checked each of the 40 rows against the page text, the cached OCR lines (A) and the crop.

**The review first found three bugs in the cause rules, now fixed in
`src/noticewise/evals/errors.py` and covered by `tests/evals/test_errors.py`.** The tables
above are generated with the fixed rules.

1. A response-deadline answer (date plus received/postmarked) was compared whole with plain
   printed dates, so it never matched. Every such answer was called `hallucinated_value`
   (15 rows) and never `wrong_field_chosen`, although in most of them the date is printed
   on the page: the hearing deadline or the coverage end date. Answers are now compared by
   their date.
2. The near-miss rule fired when the date was exactly right, so 6 of B's
   wrong-deadline-type rows also carried `reading_failure`. It now needs a real
   difference.
3. The near-miss rule also fired when the "near" value was another printed field
   (November 30 against September 7), which is a wrong choice, not a misread.

The fixes changed the suggested causes of 29 of the 40 rows. After them, the hand review
changed 8 rows, all of pipeline A:

| row | suggested by the rules | after review | evidence |
|---|---|---|---|
| A 1, 4, 6 | reading_failure | reading_failure, **reading_order** | OCR line 4 merges both columns: "… you can 01 ‘1 1/2 027" |
| A 2 | reading_failure | reading_failure, **reading_order** | "… you can 10 /1 2 /2026", read as 10/1/2026 |
| A 7 | reading_failure | reading_failure, **reading_order** | "… you can 03 /07, /20 >": the year is cut, the model wrote 2027 |
| A 5 | wrong_field_chosen, reading_failure | wrong_field_chosen, **reading_order** | Tesseract read every date right; the table rows came out flattened, and the oracle text, in PDF order, gets it right |
| A 15 | cross_page_answer, wrong_field_chosen, preprocessing_failure | cross_page_answer, wrong_field_chosen | the page was not found, but the OCR is clean and the same answer occurs on clean pages |
| A 17 | answered_unanswerable, reading_failure, preprocessing_failure | **label artefact** | the date's box touches the frame edge, so it is labelled `cut_off`, but every character is in frame and the answer equals the true value |

Confirmed as suggested:

- **A 3, 8, 9 to 14, 16, 18 to 20** and **B 16 to 20**: the response deadline (or the
  earliest item date) answered with another printed date, almost always the hearing
  deadline on page 2. Where A's oracle text gives the same wrong value, the choice does not
  depend on reading.
- **B 1, 2, 3, 5, 10, 11, 15**: the coverage end date given as the response deadline, six
  of them on layout E. Row 3 is a values-only real photo.
- **B 4, 7, 8, 9, 13, 14**: right date, postmarked-by instead of received-by, all on layout
  E. The page states "We go by the date the items reach us, not the date you mail them."
- **B 6 and 12**: visual misreads, 2028 as 2023 and 07/13 as 07/18. Row 12 is a sideways
  real photo.

`reading_order` (a two-column or table mix-up) is the one cause the rules cannot assign; it
needs the OCR lines. The `cut_off` artefact in A 17 marks a label rule, judged by box
rather than by characters, that can score a correct reading as a dangerous answer; it is
follow-up 25.

## Test-run ledger

<!-- BEGIN GENERATED: ledger -->
| time (UTC) | event | pipeline | split | settings | code | reason or note |
|---|---|---|---|---|---|---|
| 2026-12-11T19:22:05+00:00 | test_data_contact | - | test,test_unseen_layout |  |  | Contact on 2026-12-07 (US Eastern, evening) during page-detection debugging, before any test run: both real test photos went through a saliency/colour page-detection experiment that printed only the number of polygon vertices and the hull area fraction (5 vertices, 0.763; 5 vertices, 0.704). No model ran on them, no answer or score was computed, and nothing was used for tuning; the detector was then tuned only on train, calibration and val photos. Recorded 2026-12-11. |
| 2026-12-22T02:14:49+00:00 | started | ocr_llm | test | c29533364e62 | 2bf7eb64bf60 |  |
| 2026-12-22T02:16:39+00:00 | started | ocr_llm | test | c29533364e62 | 2bf7eb64bf60 |  |
| 2026-12-22T02:22:52+00:00 | started | ocr_llm | test | c29533364e62 | 2bf7eb64bf60 |  |
| 2026-12-22T03:37:11+00:00 | finished | ocr_llm | test | c29533364e62 |  |  |
| 2026-12-22T03:37:16+00:00 | started | ocr_llm | test_unseen_layout | c29533364e62 | 2bf7eb64bf60 |  |
| 2026-12-22T05:07:00+00:00 | finished | ocr_llm | test_unseen_layout | c29533364e62 |  |  |
| 2026-12-22T05:07:06+00:00 | started | vlm | test | 8c0073815136 | 2bf7eb64bf60 |  |
| 2026-12-22T09:52:57+00:00 | finished | vlm | test | 8c0073815136 |  |  |
| 2026-12-22T09:53:01+00:00 | started | vlm | test_unseen_layout | fcfa750bac0e | 2bf7eb64bf60 |  |
| 2026-12-22T11:28:29+00:00 | finished | vlm | test_unseen_layout | fcfa750bac0e |  |  |
| 2026-12-22T17:40:18+00:00 | started | ocr_llm | test | c29533364e62 | 8c0e2cab8ac1 | adding shoot photos as value-only; settings unchanged |
| 2026-12-22T17:46:55+00:00 | finished | ocr_llm | test | c29533364e62 |  |  |
| 2026-12-22T17:46:58+00:00 | started | ocr_llm | test_unseen_layout | c29533364e62 | 8c0e2cab8ac1 | adding shoot photos as value-only; settings unchanged |
| 2026-12-22T17:51:25+00:00 | finished | ocr_llm | test_unseen_layout | c29533364e62 |  |  |
| 2026-12-22T17:51:28+00:00 | started | vlm | test | 8c0073815136 | 8c0e2cab8ac1 | adding shoot photos as value-only; settings unchanged |
| 2026-12-22T18:15:34+00:00 | finished | vlm | test | 8c0073815136 |  |  |
| 2026-12-22T18:15:38+00:00 | started | vlm | test_unseen_layout | fcfa750bac0e | 8c0e2cab8ac1 | adding shoot photos as value-only; settings unchanged |
| 2026-12-22T18:22:28+00:00 | finished | vlm | test_unseen_layout | fcfa750bac0e |  |  |
<!-- END GENERATED: ledger -->

## What surprised me

- **The worst errors were not misreads.** I expected small print and bad photos to
  dominate. Instead, most wrong deadlines are real dates read correctly but taken from the
  wrong field, above all a deadline asked about page 2 answered with the hearing deadline
  printed there. Reading is solved better than knowing which date is meant.
- **B understands the page less than it reads it.** On layout E it copies the right date
  and misses a plain sentence that says the items must reach the office by then. A, given
  only OCR text, never made that mistake.
- **The tie rule kept the plain prompt for A.** On val the `layout` prompt stated fewer
  wrong deadlines (10.1 % against 16.1 %), but the intervals overlapped, so the
  pre-registered rule kept the simpler `plain` prompt. That was the rule working as meant,
  and the result is on the record either way.
- **The 2B model beat the 4B one on layout E.** Qwen3-VL-2B stated fewer wrong deadlines on
  unseen clean pages than the frozen 4B (28.8 % against 34.6 %) at the same accuracy, while
  doing much worse in-distribution (21.4 % against 11.2 %). With one unseen layout, I read
  that as noise in what each model latches on to, not as a size effect.
- **A's page detector never fired on a real flat photo.** It finds 72 % of simulated pages
  and none of the 7 accepted real ones; skipping preprocessing altogether changed real-photo
  accuracy by at most 4 points. The simulator's backgrounds are easier than a real table.
- **Image resolution bought reading, not judgement.** Going from 800 to 2,000 image tokens
  raised B's clean accuracy from 93.8 % to 97.5 % but left wrong deadlines stated at
  10.7 to 11.2 %, because the wrong-field and cross-page errors do not depend on pixels. On
  the values-only photos it did help (wrong deadlines from 5 of 18 to 2 of 18).

## Limits

- **Real photos are still few.** 11 in-distribution and 11 unseen-layout real test photos
  in all, of 7 and 6 notices. Every real-photo row is marked provisional, and the condition
  rows are examples, not estimates. The two tiers are never pooled; the values-only tier
  says nothing about boxes.
- **The values-only tier rests on mapped answerability.** Whether a field is visible is
  judged from boxes that may be off by up to 98 px. A values-only photo therefore needs
  every field fully in frame by more than its measured box error (the 2B audit). All 32
  met it; the tightest was a field 59 px from the edge against 38 px of measured error. The
  audit cannot measure shifts beyond about 8 pt, so the true error of the worst fields may
  be larger.
- **Unreadable fields count as answerable.** A field in frame but lost to glare or dark is
  scored as missed when a model abstains on it (follow-up 5). The dim and glare rows
  therefore understate how often abstaining was the right call.
- **`cut_off` is judged by box, not by characters** (follow-up 25). A correct reading of a
  field whose box just touches the frame edge scores as answering an unanswerable question.
- **Pages are evaluated one at a time.** Most wrong deadlines come from that setting; the
  same models given the whole letter may do much better or differently. Nothing here
  measures that yet.
- **One machine, one run.** Every number comes from one pass on one fanless laptop. Latency
  comes only from the short dedicated runs, which say little about sustained use; long runs
  throttle.
- **Synthetic notices.** The letters are generated from six layouts of one notice type. The
  unseen-layout split shows how much a new layout costs (B's wrong deadlines triple), and
  real agency letters will vary far more.
