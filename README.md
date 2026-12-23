# noticewise

**A voice-first, multilingual assistant that helps people understand official letters and act on them before the deadline — built on small vision, speech and language models, tool-calling agents, and reinforcement learning.**

A person photographs a letter (a benefits renewal notice, a request for documents, a medical bill), asks in their own language *"What is this? What do I need to do?"*, and gets a spoken, plain-language answer: what the letter says, the deadline, what to send, a reminder, a checklist, a draft response — and a hand-off to a human navigator when the case is beyond it. Every date, amount and case number it states must point back to the place in the photo it came from, or it is not said.

Built to mirror the full working stack of an AI engineer: *data → vision → speech → retrieval → agents → evals → serving → quantization → training → scaling → product.*

---

## Current build status (updated 2026-12-22)

**This README doubles as the build plan.** It explains *why* each step matters and what "done" looks like. Each step section is tagged with its real status, and every result reported here will be a measured number from a real run — including the ones that come out badly.

| Status | Steps |
|---|---|
| **Done** | 0 (environment), 3 (document vision) |
| **In progress** | 1 (user research), 2 (dataset: 2A generator, 2B photo pipeline and 2C splits, augmentation, questions and DVC built; shoot of 59 photos ingested, 27 accepted and 32 used for values only; audio not started), 4 (speech: built, model runs wait for a go) |
| **Not started** | 5–15 |

**Findings so far** (real results only, the same standard as [eqd-risk-engine](https://github.com/nikhilp0799/eqd-risk-engine): honest numbers, wrong first guesses kept on the record next to their corrections):
- **Step 3:** two small local document readers both miss the 2 % target for wrong deadlines stated: 13.1 % (OCR + text model) and 11.2 % (vision-language model) on clean test pages. Most of those errors are a correct date taken from the wrong place, usually another page's question answered from this page, not a misread. Details in the Step 3 section.

---

## Table of contents

- [The problem](#the-problem)
- [What it does](#what-it-does)
- [Design principles](#design-principles)
- [AI-engineering coverage map](#ai-engineering-coverage-map)
- [Architecture](#architecture)
- [Repository layout](#repository-layout)
- [Compute plan (no paid cloud yet)](#compute-plan-no-paid-cloud-yet)
- [Step 0 — Environment setup](#step-0--environment-setup)
- [Step 1 — User research](#step-1--user-research)
- [Step 2 — Notice dataset and ground truth](#step-2--notice-dataset-and-ground-truth)
- [Step 3 — Document vision](#step-3--document-vision)
- [Step 4 — Speech in and out](#step-4--speech-in-and-out)
- [Step 5 — Retrieval over program rules](#step-5--retrieval-over-program-rules)
- [Step 6 — Agents and tool calling](#step-6--agents-and-tool-calling)
- [Step 7 — Verifier, safety and privacy](#step-7--verifier-safety-and-privacy)
- [Step 8 — Evaluation harness](#step-8--evaluation-harness)
- [Step 9 — Serving and inference](#step-9--serving-and-inference)
- [Step 10 — Quantization](#step-10--quantization)
- [Step 11 — Training: SFT, GRPO, multi-turn RL](#step-11--training-sft-grpo-multi-turn-rl)
- [Step 12 — Scaling and observability](#step-12--scaling-and-observability)
- [Step 13 — The app and the pilot](#step-13--the-app-and-the-pilot)
- [Step 14 — Documentation: model card, data card, incidents](#step-14--documentation-model-card-data-card-incidents)
- [Step 15 — Engineering polish](#step-15--engineering-polish)
- [Timeline](#timeline)
- [Acceptance criteria](#acceptance-criteria)
- [Interview preparation](#interview-preparation)
- [References](#references)

---

## The problem

People lose benefits they still qualify for because of paperwork, not eligibility.

During the Medicaid "unwinding" (2023–2024), when states re-checked eligibility after the pandemic-era continuous enrollment ended, over 25 million people were disenrolled, and **69% of them were terminated for paperwork or procedural reasons** rather than being found ineligible ([KFF](https://www.kff.org/medicaid/issue-brief/an-examination-of-medicaid-renewal-outcomes-and-enrollment-changes-at-the-end-of-the-unwinding)). Many of them were likely still eligible ([KFF](https://www.kff.org/policy-watch/understanding-medicaid-procedural-disenrollment-rates/)). In a KFF survey, 23% of adults who said they were disenrolled were uninsured, and nearly 1 in 3 found out they had lost coverage only when they went to a doctor or pharmacy ([KFF Health News](https://kffhealthnews.org/republish/health-care-costs/quarter-medicaid-disenrolled-uninsured-kff-survey/)).

The root cause is not a missing website. It is a dense official letter, a short deadline, and a request for specific documents, landing on someone who is elderly, has limited English, limited literacy, a vision impairment, or simply no time. The same failure repeats across food assistance, housing notices and medical bills.

**Who this is for:** the person holding the letter, and the benefits navigators, community health workers and legal-aid staff who help them and do not have enough hours.

**What this is not:** legal advice, an eligibility decision, or a replacement for a caseworker. It reads, explains, reminds, prepares — and hands off.

---

## What it does

1. **Reads** a phone photo of a letter (folded, skewed, shadowed, multi-page) and extracts what matters: deadline, case number, amounts, requested documents, program, office contact — each with the image region it came from.
2. **Explains** it out loud, in plain language, in the user's language.
3. **Plans**: a calendar reminder for the deadline, a checklist of what to send, and a draft response or pre-filled form. Nothing is ever submitted on the user's behalf.
4. **Checks supporting documents**: "is this pay stub what they asked for?"
5. **Escalates**: builds a consent-based summary packet for a human navigator when the case is out of its depth, ambiguous, or high-risk.
6. **Refuses to guess**: if a field cannot be read, it says so and asks for a better photo instead of inventing a value.

---

## Design principles

- **Small models, for a real reason.** These letters carry Social Security numbers, income and health details. Small models run locally or on hardware we control, so nothing is sent to an outside AI service. Cost and latency are the second reason, not the first.
- **Every number has a source.** No date, amount or case number reaches the user unless the verifier can tie it to a region of the photo.
- **The worst error is a confidently wrong deadline.** It is the headline metric, and the target is zero.
- **People stay in control.** The assistant recommends and prepares; people decide and send.
- **Measured, not assumed.** Every design choice in this README is tested against an alternative and reported with numbers, including choices that turn out wrong.
- **Built with the people who do this work.** Scope comes from navigators and legal-aid staff, not from guesses (Step 1).

---

## AI-engineering coverage map

| Skill | Where it lives | Artifact that proves it |
|---|---|---|
| Data engineering, synthetic data, versioning | Step 2 | Versioned benchmark with real photographic noise, data card |
| Computer vision for documents | Step 3 | OCR-vs-VLM comparison, field accuracy by condition |
| Speech recognition and synthesis | Step 4 | Cascade vs end-to-end study, WER by language and noise |
| Retrieval-augmented generation | Step 5 | Hybrid search + reranker, recall@k report |
| Multi-agent systems, tool calling, MCP | Step 6 | Agent loop, MCP tool server, trajectory traces |
| Grounding, guardrails, prompt-injection defence | Step 7 | Verifier, injection test suite, privacy controls |
| Evaluation harness engineering | Step 8 | One-command eval, CI regression gate, calibrated judge |
| LLM serving and inference | Step 9 | vLLM vs llama.cpp/MLX throughput and latency curves |
| Quantization | Step 10 | Accuracy-vs-cost table on this task's own eval |
| Fine-tuning and RL (SFT, LoRA, GRPO, multi-turn RL) | Step 11 | Base vs SFT vs GRPO vs teacher, reward-hacking write-up |
| Backend scaling, queues, Kubernetes | Step 12 | Load test before/after, autoscaling on queue depth |
| Observability | Step 12 | OpenTelemetry traces, Prometheus/Grafana dashboards, LLM traces |
| Product and user research | Steps 1, 13 | Interview notes, PWA, navigator pilot results |
| Responsible AI documentation | Step 14 | Model card, data card, incident reports |
| Strong Python, testing, CI | Everywhere | Typed, tested, `ruff`/`mypy` clean, reproducible |

---

## Architecture

```
            ┌─────────────────────────── USER (phone, PWA) ───────────────────────────┐
            │        camera: photo of letter / documents        mic: question          │
            └───────────────┬───────────────────────────────────────┬─────────────────┘
                            ▼                                       ▼
                 ┌────────────────────┐                 ┌────────────────────────┐
                 │  API GATEWAY       │◄───────────────►│  SPEECH                │
                 │  FastAPI · auth ·  │                 │  VAD → ASR → (text)    │
                 │  rate limits       │                 │  TTS ← (text)          │
                 └─────────┬──────────┘                 └────────────────────────┘
                           ▼
                 ┌────────────────────┐   job queue (Redis), separate worker pools
                 │  ORCHESTRATOR      │   per model: speech · vision · language
                 │  agent loop ·      │
                 │  state · retries   │
                 └─────────┬──────────┘
          ┌────────────────┼─────────────────┬──────────────────┬──────────────────┐
          ▼                ▼                 ▼                  ▼                  ▼
 ┌────────────────┐ ┌──────────────┐ ┌───────────────┐ ┌────────────────┐ ┌───────────────┐
 │ DOCUMENT       │ │ RULES        │ │ ACTION        │ │ VERIFIER       │ │ ESCALATION    │
 │ READER         │ │ retrieval    │ │ PLANNER       │ │ every number   │ │ navigator     │
 │ preprocess →   │ │ over program │ │ reminders ·   │ │ ↔ image region │ │ summary       │
 │ VLM extraction │ │ handbooks    │ │ checklists ·  │ │ · injection    │ │ packet (with  │
 │ + evidence box │ │ (pgvector +  │ │ draft forms   │ │   checks       │ │ consent)      │
 └────────────────┘ │  BM25)       │ └───────────────┘ └────────────────┘ └───────────────┘
                    └──────────────┘        tools exposed over MCP
                           │
                           ▼
   ┌──────────────────────────────────────────────────────────────────────────────────┐
   │  SERVING     vLLM (NVIDIA)  ·  llama.cpp / MLX (Apple Silicon)  ·  quantized     │
   │  EVALS       golden sets · trajectory scoring · CI gate                          │
   │  TRAINING    SFT → GRPO (reader) → multi-turn RL (orchestrator)                   │
   │  OBSERVE     OpenTelemetry · Prometheus · Grafana · LLM traces                    │
   └──────────────────────────────────────────────────────────────────────────────────┘
```

---

## Repository layout

```
noticewise/
├── README.md
├── pyproject.toml
├── Makefile
├── .github/workflows/ci.yml
├── configs/                       # pydantic-validated YAML: models, agents, evals, serving
├── data/
│   ├── templates/                 # public notice templates (source + licence recorded)
│   ├── synthetic/                 # generated notices + exact ground truth
│   ├── photos/                    # real phone photos of printed notices
│   ├── audio/                     # recorded questions, by language
│   └── rules/                     # official program handbooks for retrieval
├── src/noticewise/
│   ├── data/                      # generator, augmentation, dataset builders
│   ├── vision/                    # preprocessing, OCR baseline, VLM extraction
│   ├── speech/                    # VAD, ASR, TTS, cascade + end-to-end
│   ├── retrieval/                 # chunking, embeddings, hybrid search, rerank
│   ├── agents/                    # orchestrator loop, agent definitions, state
│   ├── tools/                     # MCP server + tool implementations
│   ├── verify/                    # grounding verifier, injection checks
│   ├── evals/                     # harness, metrics, judges, golden sets
│   ├── serving/                   # model clients, vLLM / llama.cpp / MLX backends
│   ├── training/                  # SFT, GRPO, multi-turn RL environment
│   ├── api/                       # FastAPI gateway
│   ├── workers/                   # queue workers per model type
│   ├── observability/             # tracing, metrics
│   └── cli.py                     # typer entrypoint
├── app/                           # PWA: camera + mic front end
├── deploy/
│   ├── compose/                   # docker-compose stack
│   └── k8s/                       # local cluster manifests (kind / k3d)
├── tests/                         # unit · property · regression · integration
├── research/                      # user interviews (anonymised), findings
└── docs/
    ├── model_card.md
    ├── data_card.md
    └── incidents/
```

**Rule (same as EQD):** notebooks are scratch. Everything reproducible lives in `src/` and runs from the CLI.

---

## Compute plan (no paid cloud yet)

| Where | Used for |
|---|---|
| Apple Silicon laptop | Development, local inference (MLX, llama.cpp, Ollama, whisper.cpp), the full Docker Compose / local Kubernetes stack |
| Free NVIDIA GPU notebooks (Kaggle, Colab) | Learning and benchmarking vLLM, quantization runs, small training jobs |
| Modal free monthly credits | Short, bounded training and RL runs that need a bigger GPU |

Everything is configuration-driven so that moving to a cloud provider later is a deployment change, not a rewrite. Free-tier limits change; check them before planning a run.

---

## Step 0 — Environment setup

**Status: done (2026-11-29).**

- `uv` for environments, `ruff`, `mypy`, `pytest`, `hypothesis`, `pre-commit`.
- CI (GitHub Actions) green from the first commit.
- Every run parameter in YAML, validated by pydantic. No magic numbers in code.
- `noticewise --help` prints.

**Acceptance:** `make test` passes, CI runs, CLI scaffold works.

**Result:** `make check` (ruff lint + format check, `mypy --strict`, pytest with an 80% coverage gate) passes locally and in CI on Python 3.11 and 3.12: 97 tests, 99.22% line+branch coverage. The CLI has `version`, `config show` and `doctor`. `configs/base.yaml` is validated by frozen pydantic models that reject unknown keys. Logs go through a PII-redacting formatter. Its known gaps (7-digit local phone numbers, IDs under 9 digits) are recorded in [docs/decisions/0001-tooling.md](docs/decisions/0001-tooling.md).

---

## Step 1 — User research

**Status: in progress.**

Before building, talk to 5–10 people who do this work: benefits navigators, community health workers, legal-aid staff.

Questions:
- Which letters cause the most harm when misunderstood?
- Which deadlines are missed most, and why?
- Which languages matter most for the people you serve?
- What mistake by a tool like this would be dangerous?
- What would make you trust it, and what would make you stop using it?

Notes are stored anonymised in `research/`. Scope decisions in later steps cite them.

A public landing page (`web/landing/`, [plan and results](docs/plans/landing_page.md)) adds a demand survey: which letters stress people, what it cost them, and what they would pay. It also A/B tests three palettes and has a "Talk to us" form. It is labelled as in development and stores no IP addresses.

**Acceptance:** at least 5 conversations recorded as notes; the first notice type and the first two languages chosen from them, with the reasoning written down.

---

## Step 2 — Notice dataset and ground truth

**Status: in progress.**
- Part 2A (items 1–2: templates and synthetic fill) is built.
- Part 2B (item 3: real photos linked to exact ground truth) has its pipeline built and a 28-photo pilot on real paper done; the full shoot (200 photos, 11 conditions) is next.
- Part 2C (items 4 and 6: augmentation and splits, plus the evaluation question set, DVC and the data card) is built.
- Audio (item 5) is not started.

Plans: [2A](docs/plans/step2a_notice_generator.md), [2B](docs/plans/step2b_photo_capture.md), [2C](docs/plans/step2c_dataset.md). Capture protocol: [docs/capture_protocol.md](docs/capture_protocol.md). Ground-truth accuracy: [docs/data_notes.md](docs/data_notes.md). Data card: [docs/data_card.md](docs/data_card.md).

There is no public dataset of real people's benefit letters, and there should not be. So:

1. **Templates.** Public sample notices and blank forms from agency websites, with source and licence recorded.
2. **Synthetic fill.** A generator fills them with fake names, addresses, case numbers, dates and amounts, storing exact ground truth for every field.
3. **Real photographic noise.** Print a few hundred, photograph them with a real phone: bad light, shadows, folds, angles, partial crops, multi-page. The noise is real; the ground truth is exact.
4. **Augmentation** on top, kept separate so results can be reported with and without it.
5. **Audio.** Scripted questions recorded by volunteers in the chosen languages, plus public multilingual speech data and recorded background noise for robustness.
6. **Splits by notice**, never by image, with one whole layout held out, so one test split contains a layout the models never saw.

**Acceptance:**
- Versioned dataset (DVC) with a data card.
- Every field of every test image has ground truth and a bounding box.
- Split leakage check passes: no notice in more than one split, and the unseen-layout test split shares no layout with train or val. (Revised in 2C: an in-distribution test split shares layouts with train by design.)

**2A result (2026-11-30, measured; revision 2 after the first sample review):**
- **Speed:** `noticewise data generate --n 200 --seed 0` wrote 200 notices (366 pages, 1.83 pages per notice) in 62.3 s, about 0.31 s per notice, with 216 MB peak memory, on an Apple Silicon laptop at 150 DPI.
  - Before revision 2 the same command took 33.7 s for 280 pages (1.40 per notice). The added boilerplate, extra page and multi-script fonts roughly doubled the time.
- **Layouts:** six (one notice type, `coverage_renewal_request`). One is a dense single page. One gives every requested item its own due date (`item_deadline`), with the earliest also printed as `response_deadline`.
- **Ground truth:** 5,554 labelled fields (27.8 per notice) and 7,597 boxes. 1,004 fields are printed more than once, and 15 occurrences wrap onto two lines. Each notice prints 5–9 dates.
- **Deadline wording:** each notice says either "received by" or "postmarked by" (`deadline_type`): 126 and 74 notices.
- **Consistent amounts:** household size, income limit, income and premium are generated together, and all 200 notices pass the consistency check.
- **Realistic text:** every notice carries a nondiscrimination statement, a rights paragraph, and taglines in English plus six languages (Spanish, Haitian Creole, Portuguese, Vietnamese, Chinese, Arabic). The translations have not been reviewed by native speakers.
- **Names:** 60 of 200 recipient names have accented characters, drawn from seven name sources. Tests check that no character is missing from the committed fonts.
- **Determinism:** the same seed produces byte-identical output on the same machine. Across machines, boxes are compared to a golden file generated on macOS, within 0.5 pt. That comparison passes on the Ubuntu CI runner for Python 3.11 and 3.12 (PRs #3 to #5).

**2B result (2026-12-01, measured on synthetic photos; no real photos yet):**
- **How it works:** `noticewise data printset` places each unchanged 2A page at 90 % on a Letter sheet, with 14 ArUco markers and 2 QR codes in the margin. Every trifold panel holds at least 4 non-collinear markers. `noticewise data ingest-photos` finds the sheet, identifies the notice and page from the QR code, and maps every field box into the photo.
- **Accuracy:** 152 simulated photos covered all 11 sheets, 8 distortion types (perspective, blur, noise, dark, low JPEG quality, crop, patterned background, small in frame), 4 rotations and 10 folds.
  - Under the distortions, mapped box corners were off by 0.05 px median, 0.09 px p95 and 0.28 px max (6,728 corners).
  - Under rotation they were off by 0.05 px median and 0.12 px max (3,504 corners).
  - No photo was given the wrong notice or page.
- **Folds:** all 10 simulated trifolds were flagged as not flat (≥ 48.5 px). None of 10 flat photos was flagged (≤ 0.3 px).
- **Known limits:**
  - QR identity decodes in 6/6 photos up to Gaussian blur σ = 2.6 px at about 245 px/in, 2/6 at σ = 3.0 and 0/6 at σ = 3.5. Such photos are rejected with a reason.
  - The blur gate's starting threshold is too low to fire on simulated blur, and is not calibrated yet.
  - Gate thresholds are tuned only on a recorded calibration subset of real photos.

**2B pilot on real paper (2026-12-01, 28 phone photos, all `flat_indoor_warm`):**
- **First ingest: 1 accepted, 27 needs review** (kept as the record). Every flag came from the non-planarity gate (17.5–79.7 px against a 19–23 px limit). No sheet was folded, and every other gate passed on every photo: markers 14/14 on 27 photos, both QR codes read on all 28.
- **Simulation 0.05 px, real paper 1–3 pt.** `noticewise data audit-photos` aligns every field with the exact render of the printed page. Over 555 field boxes, the true error was 1.1 pt median (4.5 px) and 3.3 pt worst (12.7 px), against 0.05 px median in simulation. The audit's own noise is 0.09 px median, 0.73 px max.
  - Every box still sits on its own text line. IoU with the true position: median 0.863, min 0.537; 100 % of fields reach IoU ≥ 0.5, 83 % reach 0.75, 36 % reach 0.9.
  - **Tolerance:** photo ground truth is accurate to about 1.1 pt median and 3.3 pt worst. Score box predictions at **IoU ≥ 0.5**.
- **Cause: curled edges from shooting on the stack.** The sheets lay on top of the rest of the printed stack. Ten markers fit to 2–3 px, but the top-left one was off by 26 px on average (up to 60 px), and the text appears pulled towards the page centre. The capture protocol now has each sheet lie directly on the table.
- **Corrected gates**, calibrated on 8 recorded calibration photos only (calibration maximum × 1.3); nothing was tuned on the 20 evaluation photos:
  - **New box-accuracy gate:** each marker is predicted from the others; the median held-out error must be ≤ 1.79 pt. Real flat paper scores 0.47–1.74 pt, simulated folds 6.1–24 pt.
  - **Non-planarity** now leaves out each subset's worst marker, so one curled corner can't dominate; the limit is 0.0101 of the page diagonal. RANSAC subsets were tried first and rejected: they scored real flat sheets *higher* and flagged only 6 of 10 simulated folds.
  - **The inlier-RMSE gate is retired.** It can't exceed the 3 px RANSAC threshold and read *lower* on folds (0.21–1.42 px) than on real flat paper (1.33–1.76 px). All-point RMSE and inlier ratio are now recorded but don't gate.
  - **OCR crops are cleaned** (binarised, neighbouring-line slivers removed, white border; `--psm 7` kept). On the same 555 fields: exact reads 69.9 % → 82.5 %, mean CER 0.062 → 0.016, empty reads 15 → 0. On the 20 evaluation photos alone: 72.7 % → 82.1 % exact.
- **Second ingest of the same 28 photos: 27 accepted, 1 needs review.** The flagged photo (12/14 markers) is just over the non-planarity limit (0.0116); its true box error, 2.5 pt worst, is in line with the accepted photos. All 10 simulated trifolds are still flagged, and all 20 simulated flat photos are accepted.
- `thresholds_calibrated` stays `false` until real trifold and crumpled photos confirm the fold side. The blur gate still can't be calibrated: no blurry real photos yet (2,109–9,957 against a limit of 40).

**2C result (2026-12-02, revised 2026-12-06, measured): splits, augmentation, questions, DVC**
- **Splits by notice.** Every page, augmented image and photo of a notice lands in one split.
  - `layout_e_two_column` is held out whole as `test_unseen_layout`. It is the one layout that is not the only carrier of something training needs, and it has the most real evaluation photos.
  - The rest are split by a salted hash of the notice id (70 / 10 / 20), so adding data never moves an item. The build refuses a rebuild that would move one, and tests check this.
  - The 8 calibration photos are their own split.
- **Counts (2026-12-06):** 240 notices, 1,213 images.
  - train: 139 notices; 249 clean pages, 747 augmented, 10 real photos.
  - val: 22 notices; 40 clean, 2 real.
  - test: 40 notices; 72 clean, 2 real.
  - test_unseen_layout: 39 notices; 78 clean, 5 real.
  - The leakage check passes, and no item moved.
- **Real photos in test are thin: 2 in-distribution and 5 unseen-layout.** All 27 accepted photos are in one condition. `noticewise data shoot-list` lists the printed pages to photograph so each test split gets 3 photos per condition, `partial_crop` included.
- **Augmentation, train only:** 8 recipes reuse the 2B simulator, 3 variants per page. Boxes are mapped through the same matrices as the pixels; measured exact to 0.006–0.042 px, folds and crops included.
- **11,873 questions** of 11 types, 6,576 answerable and 5,297 "insufficient evidence".
  - Reasons: the answer is on another page (4,386), no SSN printed (489), a masked SSN (278), out of frame (79), cut off (65).
  - The test splits hold no cut-off questions until real `partial_crop` photos exist.
  - Each question lists its own distractors.
  - The scorer (`noticewise.evals.answers`) counts abstaining on an answerable question as missed, never as dangerous.
- **Overlap of answer values.** First build (2026-12-02): 100 % of test income-limit and premium answers also occurred in train, because every notice used one table (6 possible limits, 5 possible premiums).
  - **Fix (household rules version 2, 2026-12-06):** the limit now depends on the program year (the notice date's year) and a rating area derived from the printed home ZIP code (100 areas, each with its own cost factor). The premium is a tier's percentage of income instead of a fixed amount. The 200 synthetic notices were regenerated as a new run with new ids (`s1-n200`). The printed and photographed 40 printset notices keep version 1, because their paper can't change.
  - **Overlap now (test / unseen layout):** income limit 20 % / 26 %, of which version-2 notices alone give 3 % / 6 %; the rest comes from the printset's version-1 notices. Premium 40 % / 29 %, or 27 % / 9 % on version-2 notices, all of it the $0.00 zero-premium tier. Income on file, case number and SSN: 0 %.
  - **Still flagged above 25 %:** requested documents (48 % test, 55 % unseen; a fixed list of wordings), office phone (45 % / 41 %; 300 fictional numbers), response deadline (31 % test; dates in a 2-year window), and premium (the $0.00 tier). Per-type numbers are in `questions_manifest.json` (`answer_overlap_flagged`).
- **Fiducials:** every real photo keeps both the original and an inpainted copy. Questions default to the inpainted one and name both.
- **DVC:** `dvc repro` rebuilds generate → ingest → audit → splits → augment → questions from the raw photos and a frozen printset, into a local store outside the repository.
  - `dvc init` was not run: it stages its files in git regardless of settings, so its two files were written by hand.
  - Autostaging and analytics are off.

---

## Step 3 — Document vision

**Status: done (2026-12-22).** Plan: [docs/plans/step3_document_vision.md](docs/plans/step3_document_vision.md). Results: [docs/results/step3_document_vision.md](docs/results/step3_document_vision.md). Settings were chosen on val and frozen before any test run; every test run is in the ledger.

**Result (2026-12-22, measured on test; real-photo rows provisional):**
- **Two pipelines, both local on a 16 GB fanless MacBook Air (MLX 4-bit):**
  - A: OpenCV page flattening, Tesseract OCR, then Qwen3-4B-Instruct-2507 fills the schema from the OCR lines.
  - B: Qwen3-VL-4B-Instruct reads the image directly at 800 image tokens.
  - Every field is `{value, box, confidence, readable}`. An answer below a confidence threshold, frozen on val, becomes "insufficient evidence".
- **Neither is safe with deadlines yet.** The target was at most 2 % wrong deadlines stated.
  - Clean in-distribution pages: A 13.1 % [9.8, 16.1], B 11.2 % [7.7, 13.8]. With abstention: 9.2 % and 7.3 %, abstaining on about half of all questions.
  - Deadline accuracy: A 89.2 %, B 98.2 %. Overall accuracy: A 95.3 %, B 93.8 %.
  - Unseen layout E: A 26.9 %, B 34.6 % wrong deadlines stated.
  - Simulated photos (synthetic): A 10.7 %, B 15.0 %.
- **Most wrong deadlines are the right date from the wrong place.** Each page is evaluated alone. Asked for the response deadline on page 2, both models often give the hearing deadline printed there.
  - These cross-page answers are 81 % of A's and 91 % of B's wrong deadlines on clean test pages.
  - Without those questions, the rate is 4.5 % (A) and 1.8 % (B).
  - Whole-letter reading goes to Step 6.
- **Where each pipeline breaks:**
  - B calls layout E's received-by deadline postmarked-by on 11 of 26 notices, although the page says "We go by the date the items reach us".
  - A's OCR merges layout E's two columns and garbles the date in the right-hand box. The oracle-text reference (perfect text) cuts A's wrong deadlines from 13.1 % to 4.9 % in-distribution.
- **Resolution:** B's clean accuracy rises from 83.2 % (400 image tokens) to 93.8 % (800), 96.2 % (1,280) and 97.5 % (2,000). Wrong deadlines stay at about 11 % from 800 up: more pixels fix reading, not field choice.
- **Real photos, in two label tiers, never pooled:**
  - *Full labels* (accepted, flat): 2 in-distribution and 5 unseen-layout test photos. Values and boxes are scored.
  - *Values only* (held for box error from curl, folds or tilt): 9 and 6 test photos. Answers are scored; boxes are not. The QR code names the notice, so every answer is known.
  - On the values-only test photos, A states 1 wrong deadline of 18 and B 5 of 18 (1 with abstention).
  - By condition, on one to three photos each: A fails on photos it cannot flatten. Its page detector found none of the 7 accepted real pages, and on the two 30° tilted photos it missed 9 of 10 questions; B got half. B is weaker in dim light (32 % against A's 91 %). Folded and crumpled sheets stayed readable for both.
- **Cost:** A uses about 1,000 input tokens per page and 3.1 GB peak memory; B uses 768 image tokens and 4.0 GB. Latency from a cool start, 12 val pages each: A 13.4 s per page median (16.2 s p90), of which 0.8 s is preprocessing and OCR; B 20.3 s (23.7 s p90). Most of the time is text generation (about 280 tokens for A, 500 for B).
- **Calibration:** expected calibration error 0.062 to 0.085 on clean and simulated pages, except B on simulated photos (0.127).
- **Error analysis:** the 20 worst failures per pipeline have crops and hand-reviewed causes. The review found and fixed three bugs in the cause rules first.

**How it works (learn this cold):** a vision-language model cuts the image into patches, encodes them with a vision encoder, and feeds them to the language model as tokens. Higher resolution reads small print better and costs more tokens. Classical preprocessing (perspective correction, deskew, contrast) is cheap and often decides accuracy.

**Build:**
- Preprocessing in OpenCV: page detection, perspective warp, deskew, binarisation.
- **Baseline A:** OCR (Tesseract / PaddleOCR) → small text model extracts fields.
- **Baseline B:** small VLM (Qwen2.5-VL-3B class; candidates re-checked at build time) extracts fields directly, returning a bounding box per field.
- Structured output: every field is `{value, box, confidence, readable: bool}`.

**Measure:** field accuracy by field type (dates, amounts, IDs) and photo condition; image tokens and latency per page; where OCR wins and where the VLM wins.

**Acceptance:** comparison table on the held-out test set; deadline-field accuracy reported separately; the model can say a field is unreadable.

---

## Step 4 — Speech in and out

**Status: in progress.** Plan accepted with changes (2026-12-13), review decisions built (2026-12-14, 2026-12-15): [docs/plans/step4_speech.md](docs/plans/step4_speech.md). Code, tests and CI fakes are built; model runs wait for your go now that the Step 3 test campaign is done (follow-up 9). Deferred items across all steps: [docs/followups.md](docs/followups.md). Results will be in `docs/results/step4_speech.md`.

**How it works:** speech recognition models like Whisper convert audio to a log-mel spectrogram and decode text from it. Voice activity detection decides when the user has stopped speaking. A voice turn has a latency budget — listen, think, speak — and users notice anything much over a second or two before the reply starts.

**Build:**
- One local runtime, mlx-audio: Silero VAD with a silence or smart-turn end-of-turn rule; ASR candidates Whisper large-v3-turbo, Parakeet-TDT-0.6B-v3, Qwen3-ASR and Voxtral Realtime, chosen on val; TTS Qwen3-TTS-0.6B in English and Spanish.
- **Cascade:** VAD → ASR → the text model routes the question → the answer comes from ground truth through a template and a verbaliser (the TTS never sees a digit: "07/09" means 7 September in Spanish) → TTS.
- **End-to-end comparison:** Voxtral-Mini-3B (audio in, text out) followed by the same TTS. Voxtral runs as a subprocess worker in its own pinned Python 3.13 environment (`envs/voxtral`), exchanging audio and JSON with the main process, so the main lock's numpy stays put.
- **Numbers are never half-read:** our own English and Spanish inverse text normalisation must account for every token of a spoken date, amount, case number or phone number, or it reports the phrase as unparseable and passes no value on. "613 dólares y es con 63 centavos" is unparseable, never 613.00.
- **Checked synthetic questions:** each synthetic clip must have a length that fits its text, and Whisper or Parakeet must read it back: entities exactly, and questions with no entity within a word error rate of 0.5. Failing clips are rejected with the reason, counted, and never enter any split. Each validator's pass rate is reported, and any voice and language with more than 10 % of its clips rejected is flagged. The voices model is OmniVoice, whose weights are CC-BY-NC (the code is Apache-2.0), so its clips are local, non-commercial evaluation data only.
- **TTS runaway guard:** a sentence much longer than expected for its text (ratio calibrated on val) is retried once with another seed, then the answer is shown as text. Runaways and fallbacks are counted per language.
- English and Spanish (configurable), a streaming session interface for Step 13, and licence tests: no GPL package in any lock (Kokoro was dropped: its English phonemiser in mlx-audio pulls GPL espeak-ng), and no product package may import PyMuPDF (AGPL; data tooling only).

**Finding (2026-12-13):** no small, permissively licensed speech-to-speech model with Spanish speech output fits in 16 GB, so the end-to-end side of the comparison is audio-in, text-out plus TTS.

| Model | Licence | Size | Speech out | Verdict |
|---|---|---|---|---|
| Qwen2.5-Omni-7B | Apache-2.0 | 22 GB bf16; no MLX port with the speech head | en, zh | does not fit; no Spanish speech |
| Qwen2.5-Omni-3B | Qwen Research (non-commercial) | MLX text-out only | - | licence; no speech out in MLX |
| Qwen3-Omni-30B-A3B | Apache-2.0 | 21.8 GB at 4-bit | multi | does not fit 16 GB |
| Nemotron-3-Nano-Omni-30B-A3B | other | 20.7 GB at 4-bit | - | does not fit |
| NemotronLabs-VoiceChat-11B | OpenMDW-1.1 | 9.2 GB at 4-bit | en | over budget, English only |
| Ming-3.0-audio-tiny | MIT | 8.75 GB at 4-bit | en, zh | over budget, no Spanish |
| MiMo-Audio-7B | MIT | 16 GB bf16, no MLX 4-bit | en, zh | does not fit, no Spanish |
| Kimi-Audio-7B | MIT | 22.6 GB (MLX) | en, zh | does not fit |
| Gemma 3n E2B / E4B | Gemma terms | 10.9 / 15.7 GB | text only | no speech out |
| Moshi (moshiko q4) | CC-BY-4.0 | 5.2 GB | en | takes no text context |
| LFM2.5-Audio-1.5B | LFM Open License 1.0 | 1.8 GB at 4-bit | en | not permissive (free under $10M revenue), English only |

**Measure:** word error rate by language and noise level (household, street and TV noise at 20 to 0 dB); entity accuracy, wrong entities passed on and unparseable entities for dates, amounts, case numbers and phone numbers, on their own; a TTS round trip through two strict ASR judges (extra words counted), with and without the verbaliser, with TTS runaways and fallbacks per language; time to first audio, real-time factor and peak memory from short cool-start runs. Synthetic voices, recorded people (consented, local only) and public read speech are reported separately, never pooled. Headline speech metrics come from real recordings only; synthetic-voice results are secondary.

**Acceptance:** cascade vs end-to-end table across languages and noise; numbers-in-speech accuracy reported on its own.

---

## Step 5 — Retrieval over program rules

**Status: not started.**

The assistant explains what a notice means using the program's own published rules, not model memory.

**Build:** chunking of official handbooks (structure-aware, keeping section headings), multilingual embeddings, PostgreSQL + pgvector, hybrid search (BM25 + vector), a reranker, citations back to the source section.

**Measure:** recall@k and MRR on a labelled question set; with and without the reranker; cross-language retrieval (question in Spanish, handbook in English).

**Acceptance:** retrieval report with numbers; every rules-based statement in an answer carries a citation.

---

## Step 6 — Agents and tool calling

**Status: not started.**

**How it works:** function calling is the model emitting a structured call that code executes; constrained decoding guarantees the call is valid JSON at the token level. The agent loop is a state machine: observe, decide, call, check, repeat, with retries, timeouts and a step budget. Written by hand first, so the moving parts are understood before reaching for a framework.

**Agents:** conversation, document reader, rules, action planner, verifier, escalation.

**Tools (exposed over MCP):** `read_document`, `search_rules`, `create_reminder` (ICS), `build_checklist`, `draft_response`, `check_supporting_document`, `escalate_to_navigator`.

**Measure:** task success on multi-step scenarios; single agent vs multi-agent; steps and latency per task.

**Acceptance:** full tool-call traces persisted and viewable; multi-agent vs single-agent comparison reported with numbers, whichever wins.

---

## Step 7 — Verifier, safety and privacy

**Status: not started.**

- **Grounding verifier.** Every date, amount and case number in an answer must match an extracted field with a bounding box. Unsupported figures get one corrective retry, then the answer is blocked and the user is asked for a better photo or escalated. (Grown from EQD's fact-checker, extended across modalities.)
- **Prompt injection from documents.** A letter is untrusted input: text printed on a page must never become an instruction. A dedicated test suite of adversarial printed documents.
- **Escalation policy.** Ambiguous, high-stakes or unreadable cases go to a human, with consent.
- **Privacy.** PII redaction in logs, encryption at rest, no retention by default, local processing, a full audit trail of actions.
- **No autonomous submission.** Drafts only; the person sends.

**Acceptance:** zero confidently wrong deadlines on the test set; injection suite results reported; privacy controls covered by tests.

---

## Step 8 — Evaluation harness

**Status: not started.**

**Build:**
- One command scores the whole system end to end.
- Golden sets for extraction, speech, retrieval and full multi-step tasks.
- Trajectory-level scoring: tool choice, arguments, intermediate results, final outcome.
- LLM-as-judge only where code cannot check, calibrated against human labels, with agreement reported.
- CI gate: a change that lowers deadline accuracy or raises the dangerous-error rate does not merge.
- Comparison with off-the-shelf tools (Inspect, promptfoo) and lm-evaluation-harness for model-level checks — and why each is or is not used.

**Headline metrics:** deadline accuracy · dangerous-error rate · abstention quality · WER · task success · latency · cost per task.

**Acceptance:** harness runs in CI; judge–human agreement reported; at least one regression caught by the gate and written up.

---

## Step 9 — Serving and inference

**Status: not started.**

**How it works:** generation has two phases — *prefill* (process the prompt, compute-bound) and *decode* (one token at a time, memory-bound). The KV cache stores past attention keys and values; its size decides how many users fit on one GPU. vLLM's PagedAttention manages that cache in pages like virtual memory; continuous batching adds and removes requests mid-flight; prefix caching reuses shared prompt prefixes; speculative decoding drafts tokens with a small model and verifies them with the big one.

**Build:**
- vLLM on NVIDIA (free notebook GPUs), OpenAI-compatible API, structured outputs.
- llama.cpp / MLX on Apple Silicon serving the same models.
- One client interface in `serving/` so backends are swappable by config.

**Measure:** throughput and latency (time to first token, tokens/s, p50/p95) as concurrency rises; KV-cache memory math checked against observed capacity; prefix-caching gain on this workload's shared system prompts.

**Acceptance:** latency/throughput curves for both backends; capacity prediction vs measurement.

---

## Step 10 — Quantization

**Status: not started.**

**How it works:** quantization stores weights (and optionally the KV cache) in fewer bits. GPTQ and AWQ use calibration data to decide how to round; NF4 (bitsandbytes) suits fine-tuning; GGUF k-quants serve llama.cpp; FP8 needs newer GPUs.

**Measure on this task's own eval, not generic benchmarks:** does 4-bit hurt reading numbers from images more than it hurts general text quality? Accuracy vs memory vs latency vs cost per task, per method.

**Acceptance:** quantization table per model and method; the chosen production setting justified by it.

---

## Step 11 — Training: SFT, GRPO, multi-turn RL

**Status: not started.**

1. **SFT (LoRA / QLoRA).** Teacher-generated traces, kept only if they pass the verifier (rejection sampling).
2. **GRPO on the document reader.** Verifiable rewards: exact match on dates, amounts and IDs; reward for an honest "unreadable"; heavy penalty for a confident wrong value. GRPO estimates advantages from a group of samples instead of a learned critic — compared directly with PPO.
3. **Multi-turn RL for the orchestrator.** A simulated-user environment (personas with documents and questions). Reward: correct deadline and checklist, few turns, appropriate escalation; penalty for unsupported claims.
4. **Reward hacking, watched for on purpose.** The obvious exploits: writing fewer numbers so fewer can fail, and escalating everything to avoid errors. Detect, document, fix, re-measure.

Experiment tracking in MLflow; fixed seeds; every result the mean of several seeds with its range.

**Acceptance:** base vs SFT vs SFT+GRPO vs teacher on the held-out set; multi-turn RL vs prompted orchestrator; a reward-hacking write-up with before/after numbers.

---

## Step 12 — Scaling and observability

**Status: not started.**

**Build:**
- FastAPI gateway, Redis job queue, separate worker pools for speech, vision and language models.
- Backpressure, rate limits, timeouts, graceful degradation (fall back to text if speech is overloaded).
- Docker Compose stack, then a local Kubernetes cluster (kind / k3d) with autoscaling on queue depth.
- OpenTelemetry traces across every hop; Prometheus metrics (TTFT, tokens/s, queue depth, worker utilisation); Grafana dashboards; self-hosted LLM tracing.

**Measure:** load test (k6 / Locust) to the breaking point, find the bottleneck, fix it, re-test — reported before and after.

**Acceptance:** load-test report; autoscaling demonstrated; SLOs defined and measured.

---

## Step 13 — The app and the pilot

**Status: not started.**

- PWA: camera capture with framing guidance, push-to-talk and hands-free voice, large type, works on low-end phones.
- Pilot with the navigators from Step 1: real sessions on test documents, then (only with consent and safeguards) on real ones.

**Acceptance:** pilot feedback documented, including what did not work and what changed because of it.

---

## Step 14 — Documentation: model card, data card, incidents

**Status: not started.**

- **Model card:** intended use, out-of-scope use, metrics by language and photo condition, known failure modes.
- **Data card:** sources, licences, generation process, what is synthetic, known gaps.
- **Incident reports:** every serious failure written up in the EQD format — detection, investigation, root cause, fix, validation, lessons.

**The limitations sections are what a reviewer reads first.**

---

## Step 15 — Engineering polish

**Status: not started.**

- Testing pyramid: unit, property-based (`hypothesis`), regression (golden files), integration (full stack, models mocked).
- Reproducibility manifest per run: git SHA, config hashes, model versions, library versions.
- `make reproduce` regenerates every number in this README.
- Measured performance against targets, reported honestly — met or not.

---

## Timeline

| Weeks | Focus | Exit criterion |
|---|---|---|
| 1 | Steps 0–1 | Repo + CI green; first interviews done |
| 1–2 | Step 2 | Versioned dataset with real photo noise |
| 2–3 | Step 3 | OCR vs VLM comparison table |
| 3–4 | Step 4 | Cascade vs end-to-end speech table |
| 4–5 | Steps 5–7 | Agents + tools + verifier working end to end |
| 5 | Step 8 | Eval harness in CI |
| 6–7 | Steps 9–10 | Serving curves + quantization table |
| 8–10 | Step 11 | SFT / GRPO / multi-turn RL results |
| 10–11 | Step 12 | Load test + autoscaling + dashboards |
| 12 | Steps 13–15 | Pilot, docs, polish |

**MVP checkpoint (end of week 5):** one notice type, two languages, photo → spoken explanation + deadline + checklist, every figure verified.

---

## Acceptance criteria

**Correctness**
- [ ] Zero confidently wrong deadlines on the held-out test set
- [ ] Deadline field accuracy reported by photo condition and language
- [ ] Every number in every answer traceable to an image region
- [ ] Unreadable fields reported as unreadable, not guessed

**AI engineering**
- [ ] OCR vs VLM, cascade vs end-to-end speech, single vs multi-agent — all measured
- [ ] vLLM and Apple Silicon serving benchmarked
- [ ] Quantization evaluated on this task's own metrics
- [ ] SFT, GRPO and multi-turn RL each beat or honestly fail to beat their baselines
- [ ] Reward hacking found, documented and fixed

**Systems**
- [ ] Full stack runs from one command (Compose) and on a local Kubernetes cluster
- [ ] Load test with bottleneck found and fixed
- [ ] Traces, metrics and dashboards live

**Safety and people**
- [ ] Prompt-injection suite passes
- [ ] Privacy controls tested
- [ ] At least 5 user-research conversations; pilot feedback documented

**Communication**
- [ ] Model card, data card, at least one incident report
- [ ] This README accurate to what is actually built

---

## Interview preparation

1. **"Why small models?"** Privacy first (sensitive documents stay on controlled hardware), then cost and latency — and the measured accuracy gap against a large model, stated honestly.
2. **"How do you know it doesn't hallucinate deadlines?"** The verifier, the dangerous-error metric, the CI gate — and the cases it still misses.
3. **"Cascade or end-to-end speech?"** Your own table, by language and noise.
4. **"Walk me through what happens in vLLM when 50 users hit it."** Prefill vs decode, KV cache, paging, continuous batching — with your capacity math and the measured curve.
5. **"What broke when you trained with RL?"** The reward-hacking story, start to finish.
6. **"How did you decide what to build?"** The navigator interviews, and what changed because of them.

---

## References

**The problem**
- KFF, *An Examination of Medicaid Renewal Outcomes and Enrollment Changes at the End of the Unwinding*
- KFF, *Understanding Medicaid Procedural Disenrollment Rates*
- KFF Health News, *About a Quarter of Adults Disenrolled in the Medicaid Unwinding Are Uninsured*

**Models and methods**
- Radford et al., "Robust Speech Recognition via Large-Scale Weak Supervision" (2022) — Whisper
- Qwen Team, Qwen2.5-VL Technical Report (2025)
- Kwon et al., "Efficient Memory Management for Large Language Model Serving with PagedAttention" (2023) — vLLM
- Leviathan et al., "Fast Inference from Transformers via Speculative Decoding" (2023)
- Frantar et al., "GPTQ" (2022); Lin et al., "AWQ" (2023)
- Hu et al., "LoRA" (2021); Dettmers et al., "QLoRA" (2023)
- Shao et al., "DeepSeekMath" (2024) — GRPO
- Wang et al., "RAGEN" (2025) — multi-turn agent RL
- Model Context Protocol specification

---

## Licence and disclaimer

MIT. This is a research and demonstration project. It does not give legal advice, does not determine eligibility for any program, is not affiliated with any government agency, and must not be relied on as the only source for decisions about benefits or deadlines. Always confirm with the agency or a qualified navigator.
