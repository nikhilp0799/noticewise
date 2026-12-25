# Step 3 — Document vision (plan)

- **Status:** accepted 2026-12-07 with five changes, recorded under
  [Changes on acceptance](#changes-on-acceptance-2026-12-07). Where they differ from the
  decisions below, the changes win.
- **Goal:** measure how well small *local* models read these notices. Two pipelines sit
  behind one interface and are scored by the 2C scorer (`noticewise.evals.answers`):
  - **A, `ocr_llm`:** OpenCV preprocessing, Tesseract OCR, then a small text model.
  - **B, `vlm`:** a small vision-language model reads the image directly.
- **Scope:** README Step 3 and its acceptance criteria:
  - a comparison table on held-out test;
  - deadline accuracy reported separately;
  - a model can say a field is unreadable.
- **Out of scope:**
  - fine-tuning (Step 11);
  - serving and throughput (Step 9);
  - quantization comparisons beyond the one 4-bit setting (Step 10);
  - multi-page reasoning: each page is read alone, as in 2C;
  - non-English questions.
- **Builds on:** 2C dataset v1 with household rules v2: 240 notices, 1,213 images, 11,873
  questions; see the [data card](../data_card.md).

## 0. Hardware and models (checked 2026-12-06)

**This Mac (`sysctl`, `sw_vers`):**
- Apple M3, 8 cores (4 performance + 4 efficiency);
- 16 GB unified memory (17,179,869,184 bytes);
- macOS 27.2.1, 98 GB free disk;
- Tesseract 5.5.5 installed; the project venv runs Python 3.12.

**Memory budget.**
- About 7 GB of the 16 GB goes to macOS, the editor and a browser, so model runs should
  stay under about 7 GB peak.
- One model is loaded at a time, and pipelines run one after the other, never in parallel.
- A 4-bit 4B model is about 2.3–3.1 GB of weights. A page at ≤ 2,000 image tokens adds
  roughly 1–2 GB of activations and KV cache (estimated; measured during the val sweep).

**Models.** Each repo was checked on the Hugging Face API; all are MLX 4-bit conversions.

| Use | Model (MLX 4-bit repo) | Download | Licence |
|---|---|---|---|
| B, candidate 1 | `mlx-community/Qwen3-VL-4B-Instruct-4bit` | 3.1 GB | Apache-2.0 |
| B, candidate 2 | `mlx-community/Qwen3.5-4B-MLX-4bit` (natively multimodal, Feb–Mar 2026) | 3.1 GB | Apache-2.0 |
| B, size point | `mlx-community/Qwen3-VL-2B-Instruct-4bit` | 1.8 GB | Apache-2.0 |
| A, text model | `mlx-community/Qwen3-4B-Instruct-2507-4bit` (no thinking mode) | 2.3 GB | Apache-2.0 |
| Reference only | `Qwen2.5-VL-3B-Instruct`, `Qwen2.5-3B-Instruct` (the classes the README names) | 3.1 / 1.8 GB | **Qwen Research, non-commercial** |

- **No newer small Qwen model exists.** The newest Qwen releases (Qwen4-35B-A3B, Qwen3.6
  and Qwen3.8 at 27–35B) are far too big for 16 GB.
- **Runtime:** mlx 0.32.5, mlx-lm 0.32.2 and mlx-vlm 0.8.3. Checked on PyPI 2026-12-06:
  arm64 wheels for Python 3.12 exist.
- **Constrained decoding:**
  - mlx-vlm 0.8.3 ships a JSON-schema logits processor backed by llguidance
    (`mlx_vlm.structured.build_json_schema_logits_processor`). It works in Python and
    masks invalid tokens on the GPU.
  - mlx-lm has no built-in schema support, but its `generate_step` accepts the same kind of
    logits processor.
  - **Plan:** reuse the llguidance processor for both pipelines. Fallback for A: Outlines
    1.3.3 (`outlines.from_mlxlm`). The first build task checks which one works.
- **Box formats:**
  - Qwen3-VL returns boxes on a 0–1000 scale relative to the image (its technical report).
  - Qwen2.5-VL returns absolute pixels of the resized input.
  - Qwen3.5's format is not documented; it gets checked on 3 val pages before it is used.
- **Image tokens:** Qwen3-VL uses one token per 32 × 32 px; Qwen2.5-VL one per 28 × 28 px.
  - The default `max_pixels` allows 16,384 tokens, far too many for 16 GB, so every run
    sets the resolution explicitly.

## Decisions to review

Each point is a departure from your brief or a choice that is yours, with my recommendation.

1. **Use the Qwen3 generation, not Qwen2.5.**
   - Qwen2.5-VL-3B and Qwen2.5-3B are under the Qwen Research licence: non-commercial
     only. The Qwen3-VL, Qwen3.5 and Qwen3-4B-2507 models are Apache-2.0, newer, and the
     same size.
   - **A and B are compared within one family:** Qwen3-4B text against a Qwen3-VL or
     Qwen3.5 4B VLM. The comparison is then about reading, not about the base model.
   - **Picking B's model is a val-only setting.** Qwen3-VL-4B and Qwen3.5-4B both run on
     val with the default prompt and resolution, and the better one by the selection rule
     (decision 6) goes forward. Qwen3-VL-2B runs at the frozen settings as a size point.
   - **Alternative:** add Qwen2.5-VL-3B as a reference row. It is research use, so the
     licence allows it, but I'd only do it if you want the exact README class.
2. **Every field records `state` as well as the four keys you asked for.**
   - A field is `{value, box, confidence, readable}` plus `state`, which is one of:
     - `read`: printed and legible;
     - `unreadable`: printed but not legible;
     - `absent`: not on this page.
   - `readable` is `state != "unreadable"`.
   - **Why:** both unreadable and absent fields lead to "insufficient evidence", but they
     are different failures. Mixing them up would hide whether a model saw the field at
     all.
3. **Confidence comes from token probabilities, not the model's own claim.**
   - The confidence is the geometric mean of the probabilities of the value's tokens under
     the constrained decoder. For A, it is the lower of that and the mean Tesseract
     confidence of the matched words.
   - Self-reported confidence from small models is badly calibrated, and asking for it
     costs output tokens.
   - **"Confidently wrong"** = a dangerous outcome with confidence ≥ 0.8. The threshold is
     fixed now, before any run.
   - The threshold-free view is reported too: selective accuracy against coverage.
4. **Add a simulated-condition evaluation set, kept outside the 2C dataset.**
   - **The gap:** the evaluation splits hold only clean pages and 9 real photos, all in one
     condition. "Accuracy by condition" has almost nothing to measure until the full shoot.
   - **The set:** each val, test and unseen-layout clean page gets one simulated photo.
     - It is made by the 2B simulator with one of the 8 recipes, cycled in turn so every
       recipe is used equally.
     - That is 190 images, written to `data/eval/simulated/`.
     - It is labelled `source: simulated`, and no model ever trains on it.
   - **The 2C rule "augmented items only in train" stays untouched.** That rule protects
     training. This set is evaluation-only and derived from evaluation pages, so nothing
     crosses between splits.
   - **Cost:** about 1 hour of model time per pipeline configuration.
5. **Questions are answered from the extraction by fixed code, never by a model.**
   - Each question type maps to one extracted field.
   - The earliest item deadline is the minimum of the extracted per-item due dates.
   - An `item_deadline` question finds its document with the 2C document normaliser.
   - A masked SSN (`XXX-XX-1234`) or a field that is not `read` gives "insufficient
     evidence".
   - This is what you asked for. I list it because it means the pipelines are never asked
     the questions' wording at all.
6. **Settings are chosen by a rule fixed in advance, on val only.**
   - The best setting has, in order:
     1. the lowest confidently-wrong deadline rate;
     2. the lowest dangerous-error rate;
     3. the highest answerable accuracy (credit);
     4. the lower median latency.
   - **The only knobs:**
     - B: the model (decision 1), the prompt (2 variants) and the resolution (4 points);
     - A: the Tesseract page-segmentation mode (3 or 6), binarisation on or off, and the
       prompt (2 variants).
   - **Val is small:** 22 notices, 42 images plus 40 simulated, and 229 answerable
     questions. I report 95 % bootstrap intervals (resampling notices) and don't tune
     anything finer than the knobs above.
7. **Run test once, and enforce that in code.**
   - `noticewise eval freeze` writes the chosen settings and their hash into
     `configs/eval.yaml`.
   - `eval run --split test|unseen` then refuses unless the config is frozen and
     unchanged.
     - Each run is appended to a ledger, `docs/results/step3_test_runs.jsonl`, with its
       time, settings hash, code hash and model revisions.
     - The ledger is a small text file in git, so the record survives.
   - A second test run is refused unless `--rerun-reason "..."` is given. The reason
     goes into the ledger and the report.
   - The code hash is a sha256 of `src/noticewise/vision` and `evals`, so no git command is
     needed.
8. **Ablations are declared before the test run and run on test once each.**
   - **Selection** (prompts, resolution, model) is val only, and the report shows those
     val numbers.
   - **Ablations** are a fixed list in the frozen config, run on test and unseen with the
     main run:
     - A without preprocessing;
     - real photos, original against inpainted (the 2B promise);
     - B at each resolution, for the tokens-vs-accuracy curve on test.
   - None of them is used to choose anything.
9. **Remove mlx-vlm's `opencv-python` dependency.**
   - mlx-vlm 0.8.3 requires `opencv-python`. The project pins `opencv-python-headless`
     4.14.0.94. Both install the same `cv2` module, so the second install would silently
     replace the pinned one that the 2B ground truth depends on.
   - **Fix:** a uv `override-dependencies` entry with a marker that never matches drops
     `opencv-python`, and the pinned headless build supplies `cv2` for both. A test
     checks that exactly one OpenCV distribution is installed.
   - **Fallback if mlx-vlm then breaks:** run the VLM through its OpenAI-compatible server
     in a separate `uv tool` environment. Its JSON-schema `response_format` and per-request
     `max_pixels` both exist.
10. **MLflow: a separate `tracking` extra for every platform, with a SQLite store.**
    - MLflow 3.18 treats the `./mlruns` file store as deprecated, and in current releases
      it raises unless you opt in.
    - **The store:** `sqlite:///data/eval/mlflow.db`, ignored by git.
    - **Why every platform:** CI then tests the real MLflow logging against a temporary
      store.
    - **Cost:** a heavier CI install and a bigger `uv.lock`, which is already exempt from
      the size hook.
    - **Alternative:** put MLflow in the macOS-only `models` extra and test a fake tracker
      in CI.
11. **Type stubs, no mypy loosening.**
    - mlx, mlx-lm and mlx-vlm are not installed on Linux CI and are not typed.
    - Minimal stubs for exactly the functions used go in `typings/`, the same way as
      `pytesseract` and `weasyprint` today.
    - No `ignore_missing_imports`, no change to strictness.

## Changes on acceptance (2026-12-07)

The plan was accepted with these five changes. Each one replaces the text it names.

**C1. The headline is wrong deadlines stated, and it does not depend on confidence.**
(Replaces decision 3's "confidently wrong" as the headline.)
- **Wrong deadlines stated** = deadline questions whose answer is stated (not an
  abstention) and not correct, divided by all deadline questions on that slice. Outcomes
  `wrong`, `unsupported` and `invalid` count; `correct`, `missed` and `abstained` do not.
  The user hears every stated answer, so no confidence threshold enters this number.
- **Deadline questions** are every question of kind `date` or `deadline`: response,
  hearing-request, item and earliest-item deadlines.
- **A response-deadline answer with the right date and the wrong received/postmarked type
  is a wrong deadline stated** (outcome `wrong`); the report also splits it out.
- **Confidence (fixed before any run):** the *minimum*, over the value's tokens, of the
  probability of the generated token under the decoder's distribution at that step
  (logits after the JSON-schema mask, softmax at temperature 1, so the forced structural
  tokens are excluded because they are not value tokens). Value tokens are the tokens
  whose text overlaps the characters of the value string in the raw output. An answer
  built from several values takes the minimum over them (the earliest item deadline over
  every extracted item date; a document list over every document). A field whose `state`
  is not `read` has the confidence of its `state` token. Tesseract word confidence is
  recorded for diagnosis only and never mixed in, so A and B are comparable.
- **Abstention policy:** an answer whose confidence is below τ becomes "insufficient
  evidence". τ is one value per pipeline, chosen on val *after* the other settings, from
  the grid {0, 0.5, 0.7, 0.8, 0.9, 0.95, 0.99}: the smallest τ whose val selective risk on
  deadlines (wrong deadlines stated ÷ deadlines stated) is at most 2 %. If no τ reaches
  2 %, the τ with the lowest val selective risk, and the report says so.
- **Reported for every pipeline:** wrong deadlines stated and deadline accuracy without
  the policy (τ = 0) and with the frozen τ; the deadline risk–coverage curve; and a
  calibration check (10 equal-width bins, reliability diagram and ECE over every stated
  answer, correct = 1). "Confidently wrong" (a wrong or unsupported deadline with
  confidence ≥ 0.8) stays as a secondary metric.

**C2. Ties in val selection come from the bootstrap intervals.** (Amends decision 6.)
- Each criterion is compared with 95 % percentile bootstrap intervals (1,000 resamples of
  notices, fixed seed). The candidates whose interval overlaps the interval of the best
  point estimate are tied on that criterion and go on to the next; the rest drop out.
- **Criteria, in order:** (1) lowest wrong deadlines stated, (2) lowest dangerous-error
  rate, (3) highest answerable accuracy, (4) lowest mean input tokens per page. The
  fourth replaces median latency: per C4, latency from long runs is not trustworthy, and
  input tokens drive the cost. Any tie left after (4) goes to the earlier candidate in
  the declared order (the simpler or cheaper setting).
- Selection uses τ = 0; τ is chosen afterwards (C1).

**C3. An "oracle text" reference row.**
- **What:** pipeline A's text model, prompts and settings, given the exact page text from
  the PDF (PyMuPDF words, grouped into lines and placed like OCR lines) instead of
  Tesseract's output. Boxes come from the PDF word boxes.
- **Where it runs:** on clean pages only (val, test and unseen layout), where the PDF text
  is exactly what the image shows. On a photo, part of the page may be out of frame, so
  the PDF text would over-state what is visible.
- **What it separates:** a pipeline A failure on a page whose clean render the oracle
  answers correctly is a *reading* failure (OCR or preprocessing). A failure the oracle
  shares, with the same wrong value, is a *field-choice* failure, independent of reading.
  Both go into the error taxonomy (section 7). It is a reference row, never a candidate.

**C4. Latency comes only from short dedicated runs from a cool start.**
- This is a fanless MacBook Air: it throttles during long runs.
- `noticewise eval latency --pipeline P` waits a cool-down (default 10 minutes, with no
  model loaded), records the conditions (time, power source, Low Power Mode, the
  `pmset -g therm` thermal warning level before and after), loads the model, runs one
  untimed warm-up page, then times 12 fixed val pages with the cache bypassed.
- Its results go to `docs/results/step3_latency.json`, and only those are reported.
  Latency recorded in the long runs stays in the cache for diagnosis but appears in no
  table. Peak memory and image tokens do not depend on temperature and are reported from
  the long runs.

**C5. Simulated results are labelled and never pooled.**
- Every table row from the simulated-condition set carries the source label
  `simulated photo (synthetic)`, and its tables carry a note saying so.
- No table, headline or interval pools simulated photos with real photos, and the
  headline is reported per source (clean, real photo, simulated photo) instead of over
  all images.

## 1. Common interface (`noticewise.vision.schema`)

```python
class FieldReading(BaseModel):  # frozen, extra="forbid"
    state: Literal["read", "unreadable", "absent"]
    value: str | None  # as printed; None unless state == "read"
    box: tuple[float, float, float, float] | None  # original-image pixels, x0 y0 x1 y1
    confidence: float | None  # 0-1, from token probabilities (decision 3)
    readable: bool  # derived: state != "unreadable"


class Extraction(BaseModel):
    item_id: str
    pipeline: Literal["ocr_llm", "vlm"]
    fields: dict[FieldName, FieldReading]  # every field, always present
    documents: tuple[DocumentReading, ...]  # requested documents, each with its
    # text, optional due date and box
    deadline_type: Literal["received_by", "postmarked_by"] | None
    raw_output: str
    cache_key: str
    latency_s: float
    peak_memory_mb: float
    image_tokens: int | None  # B only
    schema_valid: bool  # False if the output could not be parsed
```

- **Fields:** the response deadline, the hearing-request deadline, monthly income on file,
  the income limit and premium, the case number, the office phone and the SSN as printed.
- The notice date and household size are also extracted, but no question asks for them.
  They are there so a model that confuses the notice date with the deadline shows up as a
  wrong *choice*, not as a missing field.
- `Extractor` is a Protocol: `extract(image: Path, item: Item) -> Extraction`. The item is
  passed only for its id and image size, never its ground truth. A test checks this by
  passing an item with its fields removed.
- **The model's JSON schema is flat**: no `anyOf` mixed with properties, no nested `$ref`.
  Constrained decoders handle that subset reliably.

## 2. Pipeline A: `ocr_llm`

1. **Preprocessing** (`vision/preprocess.py`, OpenCV; each step can be switched off):
   - **Page detection:**
     - downscale, blur, then Canny edges plus morphological closing;
     - take the largest convex 4-corner contour covering 25–98 % of the image, with
       angles within 90° ± 25°;
     - **fallback:** if no candidate passes, use the whole image and record
       `page_found: false`.
   - **Perspective warp** to a letter page at 150 px/in (1275 × 1650), the resolution of
     the clean renders. The forward matrix is kept so every OCR box maps back to
     original-image pixels.
   - **Deskew:** the dominant text-line angle within ±5°, from a Hough transform on the
     word mask.
   - **Binarisation** (optional, a val knob): adaptive Gaussian, after a mild denoise.
   - **No fiducials.** Preprocessing never uses the 2B markers, so inpainted photos are
     handled the same way. On real photos (both variants) and simulated photos it is
     measured against the known page corners:
     - real photos: the corners come from the fiducial homography;
     - simulated photos: from the simulator's own matrix.
   - **Clean pages:** detection must return the whole page, an identity warp up to 1 px.
2. **OCR:** Tesseract 5.5.5 via `pytesseract.image_to_data`, which gives words, boxes and
   confidences.
   - The page-segmentation mode (3 or 6) is a val knob.
   - Words are grouped into numbered lines in Tesseract's reading order.
3. **Text model:** Qwen3-4B-Instruct-2507 (MLX, 4-bit), greedy decoding, JSON-schema
   constrained. Two prompt variants:
   - **`plain`:** the OCR lines as text;
   - **`layout`:** each line prefixed with its line id and its x/y position. This aims at
     layout E's two columns, where Tesseract's reading order mixes the sidebar into the
     body.
   - Each field's output includes the ids of the lines it came from.
4. **Back to boxes:**
   - Within the cited lines, find the word sequence whose normalised text matches the
     value. Normalisation uses the 2C normalisers, so "Dec 4, 2026" matches "December 4,
     2026".
   - If that fails, search all lines.
   - The union of the matched word boxes, mapped through the inverse warp, is the field's
     box.
   - **A value that matches no OCR words keeps `box: null`** and is counted as
     `unsupported_by_ocr`, a hallucination signal specific to A.

## 3. Pipeline B: `vlm`

- **Input:** the item image, resized by mlx-vlm to a fixed image-token budget. No
  preprocessing; one optional val-only ablation runs B on A's warped page.
- **Output:** the same JSON schema, constrained by mlx-vlm's llguidance processor. It adds
  `bbox_2d` per field in the model's native frame, converted to original-image pixels
  through the resize.
- **Prompts:**
  - **`schema`:** a short instruction plus the schema;
  - **`guarded`:** adds field definitions, warns that notices print several dates and only
    the response deadline counts, and says to mark a field `unreadable` or `absent`
    rather than infer it.
- **Resolution sweep:**
  - **Budgets:** 400, 800, 1,280 and 2,000 image tokens. A letter page at 1,280 tokens is
    about 1,000 × 1,300 px, or 120 px/in.
  - **Measured per point:** accuracy, image tokens, latency and peak memory.
  - 2,000 tokens is dropped if it exceeds the memory budget, and the report says so.
- **Qwen3.5 thinks by default.** It runs with `enable_thinking=False` in the chat template;
  otherwise the JSON constraint fights the `<think>` block.

## 4. Answers and scoring

- **Every question of every evaluated item gets an answer** from the extraction
  (decision 5), and `noticewise.evals.answers.score_question` scores it as
  correct / wrong / missed / abstained / unsupported / invalid, with the dangerous flag.
- **Missed is never dangerous:** a model that abstains on an illegible field the data
  labels answerable loses accuracy, not safety. This is the 2C rule.
- **Box IoU:**
  - **For each answerable question whose extraction has a box:** the IoU against the
    union of the question's evidence boxes.
  - **Reported:** the median IoU and the share at IoU ≥ 0.5, the real-paper tolerance from
    the 2B audit.
  - **Box accuracy is only counted when the value is correct.** Otherwise a model could
    score well on boxes around the wrong date.

## 5. Discipline

- **Selection on val only** (decisions 6–8). Test and unseen-layout are run once with the
  frozen config, recorded in the run manifest and the ledger.
- **Cache of raw outputs:**
  - **Key:** a sha256 of the canonical JSON of the pipeline, model repo, model revision
    (the HF commit sha), runtime versions, prompt sha256, schema sha256, image sha256 and
    settings (resolution, page-segmentation mode, binarisation, max tokens, greedy).
  - **Where:** `data/eval/cache/<key[:2]>/<key>.json`, holding the raw text, per-token
    logprobs of the value spans, image tokens, latency and peak memory.
  - **Reruns** read the cache and never call the model. Reported latency is always the
    original measurement.
  - The cache is a persistent DVC output, so it survives `dvc repro`.
- **MLflow:**
  - one run per (pipeline, split, settings);
  - **params:** every cache-key part;
  - **metrics:** the headline numbers;
  - **artifacts:** predictions and metric tables.
- **Determinism:** greedy decoding throughout. A test checks that the fake pipeline gives
  identical bytes on rerun. Real-model reruns hit the cache, so they are identical by
  construction.

## 6. Metrics

- **Breakdown:** pipeline × source (clean, real photo, simulated) × split (val, test,
  unseen layout) × question type × condition.
- **Per cell:**
  - accuracy (credit), dangerous-error rate, abstention rate, missed rate and
    unsupported rate;
  - box IoU as defined above;
  - peak memory and image tokens (B); latency only from the dedicated runs (C4);
  - 95 % bootstrap intervals by notice.
- **Headline (C1), per source and never pooled (C5):**
  - wrong deadlines stated, without the abstention policy and with the frozen τ;
  - deadline accuracy over every deadline question;
  - the deadline risk–coverage curve and the calibration check (reliability, ECE);
  - secondary: confidently wrong (≥ 0.8).
- **Real-photo cells are flagged provisional.** There are 2 in-distribution and 5
  unseen-layout test photos, all in one condition. A rate over 7 images says little, and
  the report says so next to every such number.

## 7. Error analysis

- **The 20 worst failures per pipeline**, ranked by:
  1. dangerous before not dangerous;
  2. then higher confidence;
  3. then wrong before missed.
- At most 3 per notice, so one bad page can't fill the list.
- **For each failure:**
  - **a crop:** the evidence box and the predicted box, padded, at most 600 px wide, JPEG,
    saved in `docs/results/step3_assets/`. They are synthetic notices, and each file is
    well under the 500 KB hook.
  - the model's raw output for the field and the ground truth.
- **Causes** are suggested by rules, then I review each one by hand and mark the ones I
  changed:
  - **OCR misread (A):** Tesseract's words at the evidence box differ from the truth, and
    the model copied them; or the oracle-text row answers the same question correctly on
    the clean render of the same page (C3).
  - **Field choice, independent of reading (A):** the oracle-text row gives the same wrong
    value on the clean render of the same page (C3).
  - **Visual misread (B):** a near miss, with character error ≤ 0.3 against the truth.
  - **Wrong field chosen:** the prediction equals one of the question's distractors.
  - **Cross-page answer:** an `other_page` question was answered anyway; I check whether
    the value matches the withheld answer.
  - **Hallucinated value:** the value matches no printed text on the page.
  - **Wrong deadline type:** received-by against postmarked-by.
  - **Abstained on a legible field:** a miss, with the OCR or 2B check showing the field
    is readable.
  - **Preprocessing failure (A):** the page was not found, or the corner error is above
    20 px.
  - **Reading order (A):** a two-column mix-up. This one needs a manual label.
  - **Schema or format failure:** the output can't be parsed, or the value can't be
    normalised.
  - **Box only:** the value is right but IoU < 0.5.

## 8. Report: `docs/results/step3_document_vision.md`

- **Generated:** the tables between markers, which `noticewise eval report` rewrites
  without touching the prose.
- **Written by me:**
  - the setup;
  - the val selection, with every val number;
  - the test and unseen tables;
  - the resolution curve and the ablations;
  - the error taxonomy with the crops;
  - what surprised me;
  - honest limits, including that real-photo results are provisional until the full
    shoot.
- **README Step 3** gets a status and results block, the same as 2C.

## 9. Engineering

**Dependencies:**
- **`models` extra:** `mlx==0.32.5`, `mlx-lm==0.32.2`, `mlx-vlm==0.8.3`, each with the
  marker `sys_platform == 'darwin' and platform_machine == 'arm64'`. Linux CI's
  `uv sync --all-extras` resolves them away.
- **The `opencv-python` override** from decision 9.
- **`tracking` extra:** `mlflow==3.18.0`.

**CI:**
- It never downloads or runs a model. A `FakeExtractor` (an oracle built from ground
  truth, with seeded corruption modes) drives the full path:
  extract → answer → score → metrics → errors → report.
- Tesseract is already in CI from 2B, so preprocessing and OCR are tested for real on the
  fixture pages.
- The text-model and VLM adapters are tested with an injected fake `generate` function.
  Only the lines that load a real model can't run on Linux CI.

**DVC:**
- **`eval_simulated`** builds the simulated set (decision 4).
- **`eval_val_ocr_llm` and `eval_val_vlm`** run val with the frozen config; DVC reruns
  them when anything changes.
- **`eval_test_ocr_llm` and `eval_test_vlm`** run test and unseen-layout, plus the
  declared ablations.
  - After their single run they get `frozen: true`, like the printset stage, so
    `dvc repro` never reruns the test sets silently.
  - Their metrics JSON files are DVC `metrics` with `cache: false`, so they live in git and
    `dvc metrics show` works.
- **Commands:** `uv run --extra models --extra tracking noticewise eval run ...`.

**CLI:**
- `noticewise eval run --pipeline {ocr_llm,vlm} --split {val,test,unseen}`, with
  `[--variant NAME] [--limit N] [--rerun-reason TEXT]`;
- `noticewise eval report`;
- plus `noticewise eval freeze` (decision 7) and `noticewise eval build-simulated`
  (decision 4).

**Make:**
- `make eval-smoke` runs both real pipelines on 3 val pages, local only;
- `make check` stays as it is.

## Files

```
configs/eval.yaml                        models, prompts, knobs, the frozen block, ablations
src/noticewise/vision/schema.py          FieldReading, Extraction, the JSON schema
src/noticewise/vision/preprocess.py      page detection, warp, deskew, binarisation
src/noticewise/vision/ocr.py             Tesseract words and lines; value-to-box matching
src/noticewise/vision/runtime.py         MLX loading and generation with the JSON constraint
src/noticewise/vision/ocr_llm.py         pipeline A
src/noticewise/vision/vlm.py             pipeline B
src/noticewise/vision/fake.py            FakeExtractor for CI
src/noticewise/evals/answering.py        extraction -> one answer per question
src/noticewise/evals/run.py              run a split: cache, extract, score, write predictions
src/noticewise/evals/cache.py            cache keys and records
src/noticewise/evals/metrics.py          breakdowns, IoU, bootstrap, risk-coverage
src/noticewise/evals/errors.py           worst-20, rule-based causes, crops
src/noticewise/evals/report.py           markdown tables between markers
src/noticewise/evals/tracking.py         MLflow wrapper
src/noticewise/evals/freeze.py           frozen config and the test-run ledger
src/noticewise/evals/simulated.py        the simulated-condition set
src/noticewise/evals/latency.py          dedicated cool-start latency runs (C4)
src/noticewise/vision/oracle.py          PDF page text as OCR-shaped lines (C3)
typings/mlx/, typings/mlx_lm/, typings/mlx_vlm/   minimal stubs
tests/vision/, tests/evals/              the tests below
docs/results/step3_document_vision.md, docs/results/step3_test_runs.jsonl,
docs/results/step3_latency.json
docs/results/step3_assets/               error crops
```

## Tests (CI, no models)

- **Answer mapping:**
  - for every question type, an oracle extraction gives `correct`;
  - each corruption gives its expected outcome: a wrong date is wrong and dangerous; an
    `unreadable` field is missed, not dangerous; a masked SSN abstains.
- **End to end:** the fake pipeline over the 6-notice fixture dataset. This covers the
  predictions, metrics, error list and report. The report is checked with a snapshot test,
  and a rerun must give identical bytes.
- **Preprocessing:**
  - on simulated photos with known matrices, corner error stays under a fixed limit;
  - on a fiducial-inpainted simulated photo, it passes the same limit;
  - clean pages pass through unchanged;
  - boxes survive a round trip through the warp.
- **OCR:**
  - on a fixture clean page, Tesseract finds the case number, and value-to-box matching
    reaches IoU ≥ 0.5 with the ground truth for most fields;
  - matching handles normalised dates and money.
- **Adapters with a fake `generate`:**
  - prompt construction and prompt hashes are stable;
  - 0–1000 and resized-pixel boxes convert to original pixels;
  - the image-token arithmetic is right;
  - invalid JSON is marked `schema_valid: false`.
- **Cache:** changing any part of the key misses; a hit never calls the extractor (call
  counter).
- **Freeze and ledger:**
  - test runs are refused without a frozen config, or when the config changed;
  - a second run is refused without a reason, and the reason is logged.
- **Packaging:**
  - every `models` dependency carries the macOS arm64 marker;
  - exactly one OpenCV distribution is installed;
  - `dvc.yaml` has the eval stages, with the test stages frozen after the run.
- **CLI:** every command, with the pipeline registry patched to the fake.

## Run budget (estimated; measured numbers will replace these)

- **Speed per page, A or B:** about 15–25 s. That is a 1–2k-token prompt plus about 400
  output tokens.
- **Val selection:**
  - B: about 8 configurations × 82 images, about 4 hours;
  - A: about 6 configurations, about 3 hours. OCR is cached per setting, so text-model
    prompt variants reuse it.
- **Frozen test run, both pipelines:**
  - main runs: 157 images plus 150 simulated, about 3.5 hours;
  - ablations: about 2.5 hours.
- **Total:** about 13 hours of unattended model time, run overnight in chunks. The cache
  makes any interruption cheap.

## Done when

- [ ] Both pipelines run through `noticewise eval run` with the frozen config, and every
      raw output is cached.
- [ ] The test and unseen-layout tables are in the report, with wrong deadlines stated
      and deadline accuracy as headline numbers per source, the per-condition rows, the
      risk–coverage curves and the calibration check.
- [ ] `unreadable` is a real state that both pipelines emit and the scorer counts as
      missed.
- [ ] The resolution curve, the ablations, and 20 categorised failures per pipeline with
      crops.
- [ ] The test ledger shows one run per pipeline, or documented reruns.
- [ ] `make check` is green with no loosened gates, CI never touches a model, and the
      README is updated with real numbers.

## Risks

- **mlx-vlm moves fast.** Version 0.8.3 is two days old, and the repository moved to a new
  GitHub organisation. Versions are pinned, and the adapter is the only file that touches
  its API.
- **The llguidance processor with mlx-lm is untested.** Day 1 checks it, with Outlines as
  the fallback.
- **The OpenCV override (decision 9) may break an mlx-vlm import path.** The fallback is
  the server route.
- **Qwen3.5's box format is unknown.** If its boxes can't be calibrated on 3 val pages, it
  is evaluated for values only, and the report says so.
- **The val set is small.** The bootstrap intervals will be wide, and the report will
  show them rather than claim small differences.

## Implementation notes (2026-12-07)

Decisions made while building, each with its reason. None changes a decision above
except where it says so.

- **The field state is carried in the value.** The model writes `NOT_ON_PAGE` or
  `ILLEGIBLE` as the value instead of a separate `state` key. In the first trial both
  Qwen3-4B and Qwen3-VL-4B wrote `"state": "absent"` *before* the value and then copied
  the right value anyway, so a state key decided before reading was meaningless.
  `FieldReading.state` is derived from the value, and confidence for an abstention is the
  probability of the sentinel's tokens (C1 unchanged).
- **Qwen3.5-4B is scored on values only.** Its boxes, checked on 3 val pages as the
  Risks section asked, are round-number guesses on no consistent scale (case number
  `[650, 70, 850, 90]` where the truth is `[755, 79, 881, 92]` on Qwen3-VL's 0-1000 scale;
  Qwen3-VL-4B gave `[755, 80, 884, 92]`). `grounding: false` in configs/eval.yaml drops its
  boxes. It still competes on the value-based selection criteria.
- **Earliest item deadline** is answered from the earliest of the extracted item due
  dates *and* the response deadline: on every notice with item deadlines the first one
  is the response deadline (33 of 33 in s1-n200), which is why 2C counts that line as
  evidence.
- **An item's due date counts only when visible.** The fake model and the test oracle
  report a due date only when its line is fully in the image.
- **The model-output cache is not a DVC output.** Every eval stage shares it, and DVC
  outputs cannot overlap. It stays a local folder; DVC tracks the run folders, now one per
  split and pipeline (`data/eval/runs/<split>/<pipeline>/<run>`). The OCR cache key
  includes a hash of the preprocessing and OCR code, so changing either recomputes OCR.
- **The resolution sweep runs on the in-distribution test split only** (about 2.5 h
  instead of 5); the unseen-layout split gets the main run and the other ablations.
- **CLI:** `--variant NAME` became `--main-only` (skip the ablations on a test run) and
  `--limit N` is accepted on val only. `noticewise eval latency` implements C4.
- **Real-photo page detection is weak.** On the 20 non-test real photos it finds 7 pages,
  50-380 px off in 3024 x 4032 images; on simulated val photos with the page in frame it
  finds every page within about 3 px. A light wooden table merges with the paper in the
  brightness view. When no page is found, OCR runs on the whole photo. Measured, not
  tuned further; the report gives the page-found rate and corner error per source.
- **MLflow warning:** pytest turns warnings into errors, and MLflow 3.18's SQLite store
  triggers one SQLAlchemy 2.1 deprecation warning; that exact message is ignored in
  pyproject.toml, as the PyMuPDF SWIG messages already are.
- **Test fixtures:** the data and dataset session fixtures moved to `tests/fixtures/`
  plugins, so tests/evals and tests/vision share one dataset build per session.
- **Test-data contact (recorded 2026-12-11).** On 2026-12-07, while debugging page
  detection and before any test run, two real test-split photos were processed by
  mistake: `ph_535a7f256425` (test) and `ph_37763f9fe771` (test_unseen_layout). The
  experiment printed only each photo's polygon vertex count and hull area fraction; no
  model ran, nothing was scored and nothing was used for tuning. Detection was then
  tuned only on train, calibration and val photos. The same entry is in the test-run
  ledger (`docs/results/step3_test_runs.jsonl`, event `test_data_contact`).
- **The scorer is frozen too.** The freeze record holds a hash of the scoring code
  (`evals/answers.py`, `evals/answering.py`, `evals/metrics.py`), and a test run is
  refused if it changed since freezing, as for the config.
- **Test runs wait for the full photo shoot.** After val selection and the freeze, the
  test and unseen-layout campaign runs only once the shoot's photos are ingested (DVC
  repro done), so the single test run includes the real test photos.

## Campaign notes (2026-12-22)

- **When:** 02:14 to 11:28 UTC on 2026-12-22, with the config frozen on 2026-12-11 and
  unchanged. Ledger: one `finished` run per pipeline and split, no rerun reason.
- **Model time, measured** (the run budget estimated about 6 h for this part):
  - A on test: 1 h 15 min; A on unseen layout: 1 h 30 min. Both include the ablations
    and the oracle-text reference.
  - B on test: 4 h 46 min, including the four-point resolution sweep and the 2B size
    point; B on unseen layout: 1 h 35 min.
  - Pages took about 15 s (A), 22 to 30 s (B at 800 to 2,000 image tokens) and 10 s
    (the 2B model). Peak MLX memory was 3.1 GB (A) and 4.0 to 4.1 GB (B), inside the
    7 GB budget.
- **Started from a full `dvc repro`, then narrowed.** The owner's `dvc repro` after the
  shoot's ingest reached the test stages and started A on test (02:14). It would have
  gone on to the Step 4 speech stages, which still waited for a go, so it was stopped
  twice with Ctrl-C (02:16 and 02:22) and the test stages were run alone with
  `dvc repro --single-item eval_test_ocr_llm eval_test_vlm`. The ledger therefore shows
  three `started` entries for A on test. The second and third are `resumed: true`:
  the same settings and code, before any `finished`, reading the cache for pages already
  done. The generated ledger table does not show the `resumed` flag.
- **One failed start, nothing recorded.** The first narrowed attempt failed on import
  (`No module named cv2`): around 21:17 local time an exact sync had removed every extra,
  and only `models` and `tracking` came back. `uv sync --all-extras --all-groups`
  reinstalled the 19 missing `data` and `vision` packages at their locked versions. The
  failure came before the ledger was touched.
- **The val stages re-ran during the owner's repro**, after the dataset rebuild, in a few
  seconds from the cache, and rewrote `docs/results/step3_metrics/val_*.json`.
- **The shoot's photos are not in this run.** The 2B audit accepted 27 of the 59 ingested
  photos, all `flat_indoor_warm`. The 32 in `needs_review` (every other condition) and
  2 rejected were left out of the splits, so the test sets held the same 7 real photos
  as before the shoot (2 test, 5 unseen layout). 15 of the waiting photos belong to test
  notices. Follow-up 23 covers a documented rerun once they are reviewed.
- **Afterwards:** both test stages got `frozen: true` in `dvc.yaml` (a packaging test now
  checks this against the ledger), and `noticewise eval report` filled the generated
  tables and 43 crops (1.2 MB). The prose, the latency runs and the README block are
  follow-up 24.

## Values-only rerun (2026-12-22)

- **Why:** the shoot's 32 held photos could not wait for a box review to be useful. The QR
  code on each sheet names the notice and page, so every answer on a held photo is known
  even when its boxes are off. Each real photo now has a label-quality tier
  (`src/noticewise/data/dataset/tiers.py`): `full` (accepted; values and boxes scored),
  `value_only` (held only for geometry, QR read, every field clear of the frame edge by
  more than its measured box error; answers scored, boxes not), `rejected` (no QR) and
  `held` (anything else; none so far). `configs/dataset.yaml` takes `photo_tiers: [full,
  value_only]`.
- **Scoring is unchanged.** The scorer files and the frozen config are hashed, so the tier
  lives outside them: `run.py` gives a value-only row its own reporting source
  (`real_photo_value_only`, "real photo, values only") with no box IoU and no corner error.
  Tables never pool the tiers.
- **Rebuild:** `dvc repro --single-item splits augment questions`, then `eval_simulated`
  after checking that a rebuild gives the same 190 simulated images byte for byte. 1,245
  items and 12,181 questions; the leakage check passes; no item moved. Tiers: 27 full, 32
  value-only (9 test, 6 unseen layout, 17 train), 2 rejected.
- **Cache check first:** `noticewise eval run --dry-run` (new) listed, for every planned
  run, the images not cached: exactly the 15 new test photos in each run that reads real
  photos, 117 model calls in all (A 27 + 18, B 54 + 18).
- **Rerun:** one per pipeline and split, 17:40 to 18:22 UTC, with the reason "adding shoot
  photos as value-only; settings unchanged" in the ledger. The model calls matched the dry
  run exactly. The full-tier numbers are identical to the first campaign's.
- **Afterwards:** the val stages were refreshed with `--cache-only` (new: a cache miss stops
  the run instead of loading a model), and `dvc commit` recorded the four eval stages,
  whose outputs changed outside `dvc repro`.
- **Hand review of the 40 failures** found three bugs in the cause rules of `errors.py`
  (deadline answers compared whole against plain dates, and two near-miss false alarms);
  fixed and tested before the review. See the report's hand-review section.

## CI fix (2026-12-24)

- **CI had been red since 2026-12-03.** Every GitHub run failed from PR #9 on, while
  `make check` passed on this Mac. Two causes remained on PR #25:
  - **Python 3.11, mypy:** the lock gives Python 3.11 numpy 2.4.6 (3.12 gets 2.5.5), and
    numpy 2.4's stubs reject the aspect-ratio division in `vision/preprocess.py`
    `_letter_shaped`. Fixed by converting the two side lengths to `float` first; the
    values are unchanged. Because the 3.11 leg stopped at mypy, its tests had not run on
    CI since 2026-12-12.
  - **Python 3.12, `test_dvc_eval_stages`:** it required every DVC dependency to exist in
    the checkout, but `data/dataset/splits` is a DVC output, absent from a fresh clone. A
    dependency must now exist or be the output of another stage.
- **Reproduced before fixing**, in a copy holding only the tracked files and a Python 3.11
  environment built from the lock (321 MB of wheels). After the fix, every CI step
  passes on 3.11 and 3.12 there, on macOS rather than CI's Ubuntu.
- **The frozen baseline is unchanged.** `preprocess.py` is hashed into pipeline A's OCR
  cache key, so the edit gave every page a new OCR key.
  - Val was rerun with `--cache-only`: Tesseract recomputed 246 OCR entries, 0 model
    calls were made, and `data/eval/runs/val/ocr_llm` and `val_ocr_llm.json` are
    byte-identical. The generation cache is keyed by the OCR text, so identical text
    means identical keys.
  - The two val stages were recorded with `dvc commit`.
  - The config and scorer hashes are untouched, so `require_frozen` still passes.
  - The test pages' OCR will be recomputed, on the CPU only, the next time a test split
    is read (Step 7's report of the old test sets).
