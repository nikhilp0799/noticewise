# Follow-ups

Every item deferred so far, in one list. Each says where it came from, why it waits and
what unblocks it.

- **Keeping it current (CLAUDE.md):** any change that defers work adds it here in the same
  change. Work that finishes an item moves it to *Done*, with the date and where the
  result lives.
- **Not listed here:** known limitations with no planned action. They live in
  [data_card.md](data_card.md) and the plans' limitations sections. Later README steps are
  not listed either, unless an earlier step handed them a specific piece of work.

Last reviewed: 2026-12-25.

## Waiting for the shoot's photos to be reviewed

The shoot's 59 photos were ingested on 2026-12-21. The 2B audit accepted only the 27 flat
indoor ones; 32 were held in `needs_review` for box error and 2 were rejected (no QR code
read). Since 2026-12-22 the 32 held photos are in the dataset as the `value_only` label tier
(item 23, done): their answers are scored, their boxes are not. Items 2 to 5 still wait on
the review of their boxes and on more photos.

2. **Calibrate the fold-side photo gates (`thresholds_calibrated: false`).**
   - *From:* [plans/step2b_photo_capture.md](plans/step2b_photo_capture.md) (open question
     7) and the README 2B result.
   - *Why it waits:* the gates were calibrated on flat calibration photos only. No real
     trifold, crumpled or blurry photo exists yet, so the fold side and the blur gate
     (2,109–9,957 against a limit of 40) cannot be set.
   - *Unblocked by:* real folded, crumpled and blurry calibration photos from the shoot.
     Calibrate on calibration photos only, then set `thresholds_calibrated: true` in
     `configs/photos.yaml`.
3. **Per-panel fold mapping (a homography per trifold panel).**
   - *From:* [plans/step2b_photo_capture.md](plans/step2b_photo_capture.md), open question
     5. v1 maps with one global homography and sends non-planar photos to review.
   - *Why it waits:* it is only worth building if real fold photos show the global mapping
     is too far off. The print layout already supports it: at least 4 non-collinear
     markers per panel, and each marker records its panel.
   - *Unblocked by:* real trifold photos and their measured box error under the global
     mapping. The 10-marker variant (open question 2) is decided at the same point.
4. **Real cut-off test cases.**
   - *From:* [plans/step2c_dataset.md](plans/step2c_dataset.md), "Honest gaps", and the data
     card.
   - *Why it waits:* `cut_off` and `out_of_frame` occur only on augmented train items. The
     test splits have none until real `partial_crop` photos exist.
   - *Unblocked by:* `partial_crop` photos from the shoot, then a dataset rebuild.
   - *Status 2026-12-22:* the shoot's one usable `partial_crop` photo (test, values-only)
     has every field fully in frame, so the test splits still hold no real cut-off
     question; the other was rejected (no QR code read). Values-only photos need every field
     clear of the frame edge anyway (`tiers.py`), so real cut-off cases need accepted crop
     photos.
5. **Legibility labels.**
   - *From:* [plans/step2c_dataset.md](plans/step2c_dataset.md), "Honest gaps", and the data
     card.
   - *Why it waits:* a field that is in frame but unreadable (glare, dim light, blur) is
     labelled answerable, so abstaining on it scores as missed. Labelling needs the real
     glare, dim and blur photos, plus a labelling protocol (who labels, what counts as
     legible, agreement check).
   - *Unblocked by:* the shoot's photos and a labelling protocol you approve. The 2B OCR
     error, already attached to real-photo fields, can pre-sort the candidates.
   - *Status 2026-12-22:* the `dim` and `flash_glare` photos are now in the test splits as
     values-only items (2 + 2 in-distribution), so the labels have photos to go on; only the
     protocol is missing.

## Unblocked by the Step 3 test campaign (finished 2026-12-22)

Item 23 (the values-only rerun) is done, so items 6 and 7 no longer have to wait for it.
Both change code that a later test rerun would hash, and item 6 rebuilds the dataset.

6. **Move `notice_fields` (and `SECTIONS`) out of `data/photos/ingest.py`.**
   - *From:* [plans/step4_speech.md](plans/step4_speech.md), review decision 3 (accepted as
     a follow-up, 2026-12-15).
   - *Why it waits:* the 2C question code imports the photo-ingest module, which imports
     PyMuPDF (AGPL), so `speech.data` and `speech.evals` reach PyMuPDF and are exempt as
     tooling. The files involved are dependencies of DVC stages, so editing them now
     would rebuild the dataset during the campaign.
   - *Unblocked by:* the Step 3 test campaign finishing (done 2026-12-22). Then move the
     code to `data/schema.py`, re-run `dvc repro` (the outputs should be byte-identical), and drop
     the `TOOLING` exemption in `tests/test_licences.py`.
7. **Move the shared evaluation code to `noticewise/evals/common/`.**
   - *From:* [plans/step4_speech.md](plans/step4_speech.md). The plan's "Files" section says
     to move it; "Shared code is imported, not moved" in the implementation notes says why
     it hasn't been.
   - *Why it waits:* moving the bootstrap, report, ledger and cache code before the Step 3
     test run would change the code hashes the Step 3 ledger records.
   - *Unblocked by:* the Step 3 test campaign finishing (done 2026-12-22).
8. **Voxtral-Mini-3B 4-bit conversion (about 10 GB of downloads).**
   - *From:* [plans/step4_speech.md](plans/step4_speech.md), review decision 2.
   - *Why it waits:* it is a long model job, and none run before the Step 3 campaign
     finishes.
   - *Unblocked by:* your go; the campaign is done. It runs inside `envs/voxtral`
     (`noticewise.speech.e2e.convert_weights`).
9. **Every Step 4 model run (about 12 h of model time).**
   - *What it covers:* synthetic clips and their checks, val selection, TTS-guard
     calibration, freeze, the test run, and latency.
   - *From:* [plans/step4_speech.md](plans/step4_speech.md), status and run budget.
   - *Why it waits:* the same rule as item 8.
   - *Unblocked by:* your go; the campaign is done. Order: `speech build-audio --synthetic`,
     then `speech run --split val`, `speech freeze`, `speech run --split test` and
     `speech latency`.

## From the Step 3 results (2026-12-22)

25. **Judge `cut_off` by the characters, not the box.**
    - *From:* the hand review in
      [results/step3_document_vision.md](results/step3_document_vision.md) (row A 17). A
      date whose box touches the frame edge is labelled `cut_off`, although every character
      is in frame; a correct reading of it scores as answering an unanswerable question
      (dangerous).
    - *Why it waits:* it changes question labels in the test splits, so the test results
      would need a documented rerun (from the cache: no model calls, only rescoring), and
      the rule needs a definition first (a visible-fraction threshold per character box, or
      a margin inside the frame).
    - *Unblocked by:* your choice of the rule. Then rebuild the questions, rerun the test
      splits with a rerun reason, and report both versions.
26. **Pipeline A's page detection on real photos.**
    - *From:* the Step 3 results. A's page detector found the page on 72 % of simulated
      photos but on none of the 7 accepted real photos and on 4 of the 15 values-only ones,
      so Tesseract reads unflattened photos; on the two `tilted_30deg` photos A missed 9 of
      10 questions.
    - *Why it waits:* the detector may only be tuned on calibration or train photos, never
      the test photos, and it is only worth it if pipeline A stays in the product (B reads
      photos without it).
    - *Unblocked by:* the decision on A's future after Step 6, and real calibration photos
      of every condition (item 2's review provides them).

## Waiting for people

10. **Recordings of consenting speakers.**
    - *From:* [plans/step4_speech.md](plans/step4_speech.md), acceptance decision 3: at
      least 4 per language, 2 val and 2 test.
    - *Why it waits:* speakers have to be found, and each must sign the consent form.
    - *Unblocked by:* speakers recruited under [recording_consent.md](recording_consent.md)
      and recorded with [recording_script.md](recording_script.md). Then
      `speech build-audio` ingests them.
11. **Native-speaker review of the machine-written text.**
    - *What it covers:* the 2A taglines in six languages, and the Step 4 Spanish question
      and sentence templates (`question_templates_es` in `configs/speech.yaml`,
      `ENTITY_SENTENCES` in `speech/data/scripts.py`).
    - *From:* [plans/step2a_notice_generator.md](plans/step2a_notice_generator.md), the data
      card, and [plans/step4_speech.md](plans/step4_speech.md).
    - *Why it waits:* no reviewer yet. Until reviewed, none of this text may be shown to
      real people.
    - *Unblocked by:* a native speaker for each language reviewing the text. Record the
      review, then drop the "unreviewed" flags.

## Handed to a later step

12. **Whether the assistant may ever read an SSN aloud.**
    - *From:* [plans/step2c_dataset.md](plans/step2c_dataset.md), "Honest gaps". The `ssn`
      question exists to measure abstention.
    - *Unblocked by:* Step 7 (verifier, safety and privacy).
13. **PII redaction gaps: 7-digit local phone numbers and ids shorter than 9 digits.**
    - *From:* [decisions/0001-tooling.md](decisions/0001-tooling.md).
    - *Why it waits:* widening the patterns starts redacting dates and amounts.
    - *Unblocked by:* Step 7, with real notice text.
14. **Network transport for the streaming speech session (WebRTC, phone audio).**
    - *From:* [plans/step4_speech.md](plans/step4_speech.md), section 6. The session runs
      in-process with its event schema documented; the transport is not built.
    - *Unblocked by:* Step 13 (the app and the pilot).

27. **Answer from the whole letter, and only from the page that prints the answer.**
    - *From:* the Step 3 results. Most wrong deadlines (81 % of A's and 91 % of B's on
      clean test pages) answer a question whose answer is printed on the letter's other
      page, usually with the hearing deadline printed on page 2.
    - *Unblocked by:* Step 6 (agents and tool calling): read every page of a letter, keep
      which page each value came from, and answer "not on this page" per page before
      combining.

## Open options (no work planned unless you choose them)

15. **Common Voice as a further public speech set.**
    - *From:* [plans/step4_speech.md](plans/step4_speech.md), acceptance decision 4
      ("skipped for now").
    - *Unblocked by:* your decision to add it.
16. **Rebuild the synthetic clips with permissively licensed voice weights.**
    - *From:* `model_weights.omnivoice` in `configs/licences.yaml` (checked 2026-12-16).
      OmniVoice's weights are CC-BY-NC, so its clips may only be used non-commercially.
    - *Unblocked by:* any commercial use of noticewise. Then choose a voices model whose
      weights allow it, and rebuild the synthetic clips.

## Landing page (web/landing)

17. **Whether the survey needs IRB review.**
    - *From:* [plans/landing_page.md](plans/landing_page.md), open question 4 (not answered
      on review, 2026-12-17).
    - *Why it waits:* it depends on whether the results will be published, for example in a
      paper or thesis, which only you know. Recruiting through Northeastern groups for
      published research may need Northeastern's IRB first; product research alone usually
      doesn't. The footer is worded for product research.
    - *Unblocked by:* your answer. If the results will be published, ask the IRB before
      posting in Northeastern groups, and add a consent line before Q1 if they ask for one.
18. **Lighthouse, axe and the link preview on the deployed site.**
    - *From:* [plans/landing_page.md](plans/landing_page.md), "Results". The numbers there are
      from a local production build. The link preview image (added 2026-12-21) has only
      been checked locally; LinkedIn and X need a public URL to fetch it.
    - *Why it waits:* the page isn't deployed yet; it will run on your Vercel account.
    - *Unblocked by:* your first production deploy. Then run
      `BASE_URL=https://YOUR-DOMAIN npm run lighthouse` from `web/landing`, and record the
      numbers in the plan. Paste the URL into LinkedIn's Post Inspector and a draft post
      on X to see the preview, and check that og:image points at your domain.
19. **Choose the palette and the price.**
    - *From:* [plans/landing_page.md](plans/landing_page.md) (the A/B test, the pricing
      question and, since 2026-12-25, the planned-price fake door: Case pass about $5
      against a 3-letter pack about $9).
    - *Why it waits:* it needs responses and clicks. Small samples mislead, and the results
      page shows a 95 % interval per palette and per price for this reason.
    - *Unblocked by:* enough responses and clicks that the intervals stop overlapping, or a
      date you set to stop the tests.
20. **Delete the early-access emails when early access opens.**
    - *From:* the page's privacy notice: emails are deleted "when early access opens, or 12
      months after you gave it, whichever comes first". The 12-month rule runs by itself
      (a daily cron job); the first part needs you.
    - *Unblocked by:* early access opening (Step 13). Export the emails, write to everyone
      once, then `DELETE FROM early_access` (see `web/landing/README.md`).
21. **A Spanish version of the landing page.**
    - *From:* [plans/landing_page.md](plans/landing_page.md), "Deferred". The page promises
      "English and Spanish first".
    - *Why it waits:* machine-written Spanish may not be shown to real people before a
      native speaker reviews it (item 11).
    - *Unblocked by:* a Spanish-speaking reviewer for the page text in
      `web/landing/src/content/copy.ts`.
22. **Connector lines between the X-ray's highlights and notes (desktop).**
    - *From:* [plans/landing_page.md](plans/landing_page.md), "Where the build differs from
      the plan". Numbered badges and a ring on the open pair connect them for now.
    - *Unblocked by:* your decision that the lines are worth the extra layout code. No work is
      planned otherwise.
28. **Test the page's newer promises in the product: a covered name, source lines,
    reminders and reply help.**
    - *From:* [plans/landing_page.md](plans/landing_page.md), "Change 2026-12-25". The hero
      now says "You can cover your name and still get an answer", and the FAQ says every
      answer shows its source line, reminds you before the deadline and helps with the
      reply. The README plans the last three (Steps 6 and 7); no step tests a photo whose
      name is covered.
    - *Why it waits:* no step answers questions from a real photo end to end yet. The page
      calls these design goals, not audited guarantees.
    - *Unblocked by:* Step 7's verifier and Step 8's evaluation harness. Add photos with the
      name and address covered to the evaluation set and check that deadline, amount and
      what-to-send answers come out the same; drop or reword the line if they don't.

## Done

1. **Step 3 test campaign (test and unseen-layout runs).** Done 2026-12-22, 02:14 to
   11:28 UTC: one finished run per pipeline and split, plus the declared ablations, with
   the config frozen on 2026-12-11. Results: [results/step3_document_vision.md](results/step3_document_vision.md)
   (generated tables), `docs/results/step3_metrics/`, and the ledger
   `docs/results/step3_test_runs.jsonl`. The shoot's photos were not in it; see item 23.
23. **Step 3 real-photo results with the shoot's photos.** Done 2026-12-22, a different
    way than planned: instead of waiting for a hand review of the 32 held photos, each real
    photo now has a label-quality tier (`src/noticewise/data/dataset/tiers.py`). Photos held
    only for geometry, with a QR code read, became `value_only`: scored on answers, boxes
    left out, reported apart from the `full` tier. The dataset was rebuilt and each pipeline
    and split rerun once from 17:40 to 18:22 UTC with the reason "adding shoot photos as
    value-only; settings unchanged": 117 model calls, all for the 15 new test photos,
    everything else from the cache. Results: the report's headline, the new "Real photos by
    capture condition" block, and `docs/results/step3_test_runs.jsonl`.
24. **Finish the Step 3 report.** Done 2026-12-22. The dedicated latency runs (change C4)
    ran from 18:23 to 18:50 UTC, each after a 10-minute cool-down: A 13.4 s per page
    median, B 20.3 s (`docs/results/step3_latency.json`). The prose, the hand review of
    the 40 suggested error causes (three rule bugs fixed first, then 8 rows changed by
    hand) and the README Step 3 block are written. Results:
    [results/step3_document_vision.md](results/step3_document_vision.md) and the README.
