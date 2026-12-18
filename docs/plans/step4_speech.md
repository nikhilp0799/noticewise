# Step 4 — Speech in and out (plan)

- **Status:** accepted with changes (2026-12-13); code, tests and fakes built; review
  decisions of 2026-12-14, 2026-12-15 and 2026-12-16 built (below). No evaluation has run on a real
  model: model runs wait for the photo shoot and the Step 3 test campaign. Deferred items
  are in [../followups.md](../followups.md). Two short smoke runs only (the
  adapters on 2026-12-13, the Voxtral worker environment on 2026-12-14).
- **Goal:** measure how well local speech models let a person *ask* about a notice and
  *hear* the answer, with dates, amounts and case numbers measured on their own, because
  a misheard deadline matters more than any other word.
- **Two designs**, compared on the same audio:
  - **cascade:** VAD → ASR → text model → TTS;
  - **end-to-end:** one small speech-in, speech-out model (section 3: none fits all the
    requirements; a decision for you).
- **Scope:** README Step 4 and its acceptance criteria: a cascade vs end-to-end table
  across languages and noise, with numbers-in-speech accuracy reported on its own.
- **Out of scope:**
  - training or fine-tuning any speech model (nothing in Step 4 trains);
  - the app, WebRTC and phone audio (Step 13; section 6 designs the interface for it);
  - reading the notice (Step 3): spoken answers come from ground truth here, so every
    error in this step is a speech error;
  - languages beyond English and one more (Spanish by default, configurable).
- **Scheduling:** while the photo shoot and the Step 3 test campaign run, only planning,
  small checks and code with a fake model. Model downloads (about 10 GB) and every long
  run wait for your go.

## Decisions on acceptance (2026-12-13)

1. **End-to-end:** the middle design, **Voxtral-Mini-3B** (audio in, text out) followed by
   the cascade's TTS, is the comparison to the cascade. LFM2.5-Audio is dropped.
   - **Finding (recorded here, in the README and in the report):** no small, permissively
     licensed speech-to-speech model with Spanish speech output fits 16 GB. Section 3 has
     the table.
2. **TTS:** Qwen3-TTS-0.6B for both languages; Kokoro for English only, as a comparison
   row (dropped on review, 2026-12-14). No espeak-ng or other GPL dependency anywhere,
   enforced by a licence test.
3. **Recordings:** at least 4 consenting speakers per language (2 val, 2 test), with a
   plain-language consent form ([../recording_consent.md](../recording_consent.md)) and a
   recording protocol ([../recording_script.md](../recording_script.md)). Recordings live
   only in the local DVC store.
4. **Common Voice:** skipped for now.
5. **ITN:** our own English and Spanish inverse text normalisation, with thorough tests,
   especially Spanish dates and amounts.
6. **Dates** are spoken from the ISO date as words, with the verbaliser-off ablation.

Everything else in "Decisions to review" was accepted as recommended.

## Decisions on review (2026-12-14), and what was built

1. **Kokoro is dropped entirely, with no shim.** A TTS that silently skips words it cannot
   phonemise is unacceptable when it speaks deadlines and amounts. (mlx-audio 0.6.10
   builds Kokoro's English G2P with `misaki[en]`, which pulls GPL-3.0 `phonemizer-fork`
   and `espeakng-loader`; a shim without espeak would skip unknown words.) Kokoro is gone
   from `configs/speech.yaml`, the config schema (`comparison_tts`) and the report; the
   GPL packages stay on the licence test's forbidden list.
2. **Voxtral runs in its own environment, as a subprocess worker.** The main lock's numpy
   is unchanged. `envs/voxtral/` is a separate uv project (Python 3.13; `mlx-audio==0.6.10`,
   the main pin, and `mistral-common[audio]==1.13.1`; 63 packages locked in
   `envs/voxtral/uv.lock`, every one licence-checked like the main lock). On 3.13,
   mistral-common resolves with numpy 2.5.5, so the conflict does not arise there.
   - `noticewise.speech.voxtral_worker` is the worker (JSON lines on stdin/stdout,
     protocol 1: a `ready` line with versions, then `answer` requests carrying 16 kHz PCM16
     audio as base64 plus the facts and instruction). It imports nothing from noticewise
     and only the standard library and numpy at module level; stdout carries protocol
     lines only (library prints go to stderr).
   - `noticewise.speech.worker_client.WorkerProcess` is the main side, written to be
     reused by Step 12's worker pools. It handles start-up and request timeouts, kills a
     hung worker, reports a crash with its exit code and stderr, restarts on the next
     request, and checks every reply's id.
   - The boundary is tested with the same worker file run in `--fake` mode, which answers
     with exactly what it received (sample count, rate, a SHA-256 of the PCM bytes, the
     text fields). Crash, hang, refusal, stray stdout and bad handshakes are tested too.
   - Smoke check (no model): `uv sync --project envs/voxtral` (551 MB, from the uv
     cache), then the fake worker under Python 3.13 answered the main process. mlx-audio,
     mistral-common and transformers' `VoxtralProcessor` import there. The 4-bit
     conversion (`noticewise.speech.e2e.convert_weights`, run inside the worker
     environment) and the model itself wait for your go.
3. **PyMuPDF stays a reviewed exception for data tooling only.** A test fails if any
   product package (api, workers, agents, tools, speech, serving) imports pymupdf (or
   fitz), directly or through any noticewise module. Imports inside functions count; it
   checks the import graph statically and again by importing every product module in a
   clean interpreter. grandalf and pygit2 (dvc group) stay as reviewed developer-tool
   exceptions.
   - **The test found a real path:** `speech.answers` imported the 2C question code,
     which imports the photo-ingest module (for `notice_fields`), which imports PyMuPDF.
     So the cascade and the session reached PyMuPDF. Fixed: the ground-truth question
     building moved to `noticewise.speech.data.truth`; the product side only receives
     `NoticeQuestion` values.
   - **Scope (accepted 2026-12-15):** `speech.data` and `speech.evals` are data
     and evaluation tooling (the speech counterparts of `noticewise.data` and
     `noticewise.evals`, which are not on the product list). They still reach PyMuPDF
     through the 2C question code, so the test treats them as tooling: product modules may
     not import them, which the import closure checks.
   - **Follow-up after the Step 3 test campaign (accepted 2026-12-15; followups item 6):**
     move `notice_fields` (and `SECTIONS`)
     from `data/photos/ingest.py` to `data/schema.py`. Then the 2C question code stops
     reaching PyMuPDF and the tooling exemption can go. It waits because those files
     are dependencies of the DVC stages, so editing them now would rebuild the dataset
     during the campaign.
4. **A partial parse never returns a value.** The filler-word leniency is reverted. Each
   extractor now reads number phrases by tokens and must account for every token of a
   phrase of its kind, or the reading is `unparseable` and carries no value. `Reading`
   enforces this: it cannot hold both a value and an unparseable phrase. That gives a fifth
   outcome next to correct, wrong, ambiguous and missed, reported as its own metric.
   - Money: "613 dólares y es con 63 centavos", "1600 and 50 dollars", "613 dollars and
     63", stray cents, a decimal comma ("613,63") and a spaced thousands group ("1 650")
     are unparseable, never 613.00, 50.00, 63.00 or 650.00. Other words end an amount
     phrase, so "613 dólares y vence ..." still reads 613.00.
   - Dates: every number and month in a date phrase must belong to a valid date
     ("December 4 20 26", "February 30, 2026" and "May 2026" are unparseable). A month name
     without a number ("you may") is no date phrase.
   - Ids: every digit group must be in the id run ("W M R N 1807 and 1659" is never 1659).
     Letters written against the digits ("WMRN18071659", "WMRN-18071659") now join the
     run; before, "WMRN18071659" read as 18071659, another partial parse found while doing
     this.
   - Phones: all digits must make one number.
   - **The round-trip judge is strict.** Words the TTS added inside a value make the value
     unparseable. For verbalised answers, every extra word a judge hears is also counted
     (`extra_words`, insertions against the text the TTS was given, on plain words: a
     judge writing "2026" gives fewer words, never more). An answer survives only if both
     judges heard the true value and they did not both hear extra words. One judge's
     insertion alone may be that judge's error. Extra words are reported per language.
5. **TTS runaway guard.** `GuardedSynthesizer` checks each sentence against `ratio x
   characters x seconds per character` (with a 2 s floor). It caps generation at 1.25
   times that limit (Qwen3-TTS `max_tokens` at 12.5 tokens per second), retries once
   with another seed, then raises `TtsRunawayError`. The cascade turn and the session
   then deliver the answer as text: the session emits `error` with code `tts_fallback`
   after `answer.text`, and `turn.done` records it.
   - Calibrated on val: the val round trip runs unguarded. Seconds per character is the
     per-language median over all val sentences. The ratio is the smallest of the grid
     (`tts_guard.ratio_grid`) that rejects at most 1 % of the sentences of answers that
     survived both judges. Both are written to the frozen block. The table records how
     many sentences of failed answers each ratio would have caught.
   - Counted per language on test: runaways (a first attempt over the limit), fallbacks to
     text, extra words and unparseable values.
   - Seeds are now fixed (0, then 1 for the retry), so TTS output is reproducible; cached
     outputs are keyed by the guard's limits.
6. **The flaky photo test had two causes, both fixed in the test, no retries.**
   - **Not deterministic:** `ImageCms.createProfile("sRGB")` stamps the current time
     into the ICC header. So the input bytes, the photo id, and the id drawn on the overlay
     changed every second, and so did the overlay's JPEG bytes.
   - **Wrong check:** the test searched the *whole* output file for metadata markers,
     including the 3-byte `b"GPS"`. In entropy-coded JPEG data any 3-byte string turns up
     by chance (here about 1 run in 5).
   - **Fix:** the profile's date is pinned, and the metadata check now reads the JPEG
     marker segments before the scan data. Only JFIF, tables, the frame and scan headers
     and a restart interval are allowed; APP1-APP15 and COM are refused. It also confirms
     the input really carried APP1 and APP2, and that nothing follows the end-of-image
     marker. Ten runs in a row passed.

## Decisions on review (2026-12-15), and what was built

1. **PyMuPDF scope accepted:** `speech.data` and `speech.evals` are tooling, like `data`
   and `evals`.
2. **The `notice_fields` move is accepted as a follow-up** after the Step 3 campaign.
3. **Synthetic question audio is checked before it enters the dataset**
   (`noticewise.speech.data.checks`).
   - **Length:** between `chars x 0.035` and `chars x 0.15 + 1.0` seconds. Here `chars`
     is the characters the voice must say, spaces excluded (prompts are written in
     words). Speech runs near 0.07 s per character, so this allows roughly half to twice
     that pace, plus silence at the ends. The values were set before any clip existed and
     are never tuned on test.
   - **Round trip:** an ASR must recover the prompt's entities exactly.
     - An entity prompt's value is read back by the strict extractor: one value, the right
       one, nothing unparseable. A year-less date is compared without its year.
     - A question that names a document must keep the document's words in order, after
       the word-error-rate normalisation, so "thirty" matches "30".
     - A question with no entity has nothing to recover; its transcript is kept for
       review.
   - **Validators:** Whisper large-v3-turbo and Parakeet-TDT-0.6B-v3 (two families). A
     clip passes when either recovers its entities. Both are candidates elsewhere, and
     keeping only the clips one ASR reads right would flatter that ASR on synthetic audio.
     A clip neither can read is the voice's fault. (Since 2026-12-16 both always run, to
     give each one's pass rate; see below.)
   - **Rejected clips** stay in `data/audio/rejected/synthetic/` and are never listed as
     utterances of any split. Every verdict, with its reason, the transcripts and the
     rules' key, goes to `synthetic_checks.jsonl`. Rejections are counted in
     `audio_manifest.json` and in the report's setup block, by split, language, kind and
     reason.
   - **Placement:** a new clip is written to the rejected folder first and moves into
     `data/audio/synthetic/` only once it passes, so an unchecked clip is never in the
     dataset folder. The build also refuses any synthetic utterance without a passing
     check of its exact audio (by SHA-256).
   - **Reruns:** on a rebuild, stored verdicts are reused when the rules and the audio are
     unchanged. A rules change re-checks the stored clips without synthesising them again.
   - **Tests show** a runaway clip, rejected for its length, also failing the round trip
     when given unlimited time: it says the value six times, which never reads as one
     value.
   - **OmniVoice's weights licence was checked (2026-12-16) and was wrong in the config.**
     - The code is Apache-2.0. The upstream card (`k2-fsa/OmniVoice`) says the
       pre-trained model is "licensed under the CC-BY-NC due to constraints from its
       training data (e.g., Emilia)", without a version.
     - The MLX conversion is tagged apache-2.0, but its card says its licence "follows
       the upstream OmniVoice release".
     - Recorded as `CC-BY-NC` in `configs/speech.yaml` and under `model_weights` in
       `configs/licences.yaml`, with the evidence. A test requires every synthetic-voice
       model to be recorded there with the same licence, and allows non-commercial
       weights only for `synth_voices`. Such weights can make evaluation data, never
       serve the product.
     - The clips stay local and are never published. Commercial use would need them
       rebuilt with other weights (followups item 16).
4. **[../followups.md](../followups.md)** lists every deferred item, with where it came
   from, why it waits and what unblocks it. CLAUDE.md requires keeping it current.

## Decisions on review (2026-12-16), and what was built

1. **Either validator may pass a clip: accepted.**
   - **Each validator's own pass rate is reported.** Both validators now transcribe every
     clip of the right length (before, the first success ended the round trip, so the
     second validator's rate was unknown). The rates are in `audio_manifest.json`
     (`synthetic_validators`, by validator and language) and in the report's setup block.
     Every transcript's WER against the prompt is recorded in `synthetic_checks.jsonl`.
   - **Synthetic results are secondary in the report.** The headline and entity tables
     show real recordings only: recorded people, public read speech and FLEURS. The
     synthetic-voice rows follow in their own table, marked "secondary, not a headline
     result". If a run has no real recordings, the headline says so and never falls back
     to synthetic rows.
   - **Found while doing this:** the entity "by spoken form" breakdown was keyed by
     language and form only, so it pooled synthetic and recorded speech. It is now keyed
     by source too, like every other breakdown.
2. **Questions with no entity get a loose transcript check:** at least one validator must
   transcribe the question within **WER 0.5** of its text. Failures are rejected with
   reason `wer` and counted like the others.
   - **What it catches:** clips whose words are wrong, such as babble, another sentence,
     a clip cut to half or a run of skipped words. On such a clip an intent result would
     measure the voice, not the recogniser.
   - **Why 0.5 and not lower:** strong recognisers make few errors on clean synthetic
     speech, but the questions are short (about 5 to 20 words) and the Spanish ones are
     machine-written. Two slips in a 6-word question already give 0.33. At 0.5, half the
     words must be wrong for both validators at once. Ordinary slips on intelligible
     speech do not do that; garbled or wrong speech does.
   - **Why not tighter:** both validators are candidates, and a tighter limit keeps only
     the clips they find easy, which flatters them on synthetic audio and biases the
     synthetic set toward easy speech.
   - **Limits of the check:**
     - The shortest questions are the most exposed: in a 5-word question, 3 slips fail.
       The recorded per-clip WER lets that be checked later without retuning on test.
     - Entity prompts and questions naming a document keep their exact checks instead.
   - **Not tuned:** the value was set before any clip existed.
3. **No retry for rejected clips: accepted.** Rejections are also counted per voice and
   language (a synthetic speaker), and any rate over **10 %** is flagged automatically
   in `audio_manifest.json` (`synthetic_flags`, with `synthetic_by_voice`) and at the top
   of the report's synthetic-clip summary. A rejected prompt is not synthesised again,
   so a voice that loses many prompts leaves a hole the flag makes visible.

## Implementation notes (2026-12-13)

What the build found, and where it departs from the plan:

- **Kokoro cannot be a comparison row without GPL** (dropped on review, decision 1 above).
  mlx-audio 0.6.10 builds Kokoro's English phonemiser with `misaki` and imports
  `misaki.espeak` for it unconditionally; `misaki[en]` pulls `phonemizer-fork` (GPL-3.0)
  and `espeakng-loader` (espeak-ng, GPL-3.0).
- **Voxtral-Mini-3B had a dependency conflict** (solved on review, decision 2 above). Its
  processor (transformers) needs `mistral-common`, which caps numpy below 2.4 on Python
  3.12; the main lock has numpy 2.5.5. It now runs in its own Python 3.13 environment. Its
  4-bit conversion (`quantize_bits: 4`, about 10 GB of downloads) waits for your go.
- **Existing GPL packages in the lock.** The licence test (`tests/test_licences.py`,
  inventory in `configs/licences.yaml`) found three GPL-family packages that predate Step 4:
  **PyMuPDF** (AGPL-3.0; the data extra since Step 2A, also the Step 3 oracle text) and,
  through the `dvc` developer tool group only, **grandalf** (GPL-2.0) and **pygit2**
  (GPL-2.0 with a linking exception). They are recorded as reviewed exceptions (decided on
  review: decision 3 above); any new GPL package fails the test. LGPL packages are allowed
  (`num2words` is not used; `pyphen` is tri-licensed; the Voxtral environment's `pycountry`
  and `soxr` are LGPL).
- **WER is our own** word and character edit distance on ITN-normalised text, not jiwer:
  about 20 lines, tested, and one dependency fewer.
- **Shared code is imported, not moved.** The bootstrap interval, report helpers, ledger
  reader and cache come from `noticewise.evals` by import. Moving those files before the
  Step 3 test run would change the code hashes its ledger records.
- **Noisy audio is mixed on the fly**, seeded from the condition, instead of being stored:
  `conditions.jsonl` describes each (utterance, noise file, SNR, seed) and
  `load_condition` rebuilds it exactly. Only clean files are stored.
- **One answer scorer for both designs.** The cascade's reply, the end-to-end model's text,
  and either one transcribed back by the two ASR judges all go through `score_answer`
  (the entity extractors plus the 2C normalisers). The headline "wrong values spoken" is
  comparable across designs.
- **Numeric spoken dates are ambiguous with years.** "Eleven sixteen, twenty twenty-six"
  first reads as the group 1116; the date extractor falls back to a date reading (month and
  day before a comma, the year paired at the end). A spelled letter "O" in a case number is
  not read as zero.
- **The fakes are real audio.** The CI voice encodes text as tones that the fake recogniser
  decodes (after resampling, VAD and mixing at 0 dB), then mishears a seeded share of
  words. The whole chain (scripts, ingest, mixing, VAD, cascade, end-to-end stand-in, round
  trip, selection, freeze, ledger, report and the streaming session) runs in CI.
- **Spanish answers name English documents.** The 2A notices are English, so a Spanish
  answer lists the requested documents by their English names. Reported as a limitation.
- **Smoke run with real models (2026-12-13, on AC power, about 2 minutes; 2.2 GB of
  weights downloaded to the Hugging Face cache):** Silero VAD, Whisper large-v3-turbo 4-bit
  and Qwen3-TTS-0.6B 4-bit through the adapters, on four answers (a date and an amount in
  each language). Loading took 2, 7 and 19 s. Three values came back exactly through TTS
  and ASR. The Spanish amount did not: Qwen3-TTS produced 23 s of audio for a 5-second
  sentence and Whisper heard "613 dólares y es con 63 centavos", which the extractor first
  read as 613.00 (a wrong value). A filler-word leniency added then was reverted on review:
  that reading is now unparseable (decision 4 above), and runaway TTS output is guarded
  and counted (decision 5). No evaluation numbers come from this run.
- **The session closes every turn.** A barge-in before the first audio chunk still emits
  `turn.done` with `barged_in: true`.

## 0. Hardware, runtime and models (checked 2026-12-13)

**Hardware:** Apple M3, 8 cores, 16 GB, macOS 27.2.1, fanless; 84 GB free disk.

**Memory budget.** Unlike Step 3 (one model at a time), a voice turn needs VAD, ASR, the
text model and TTS loaded together, or every turn pays the load time. Budget: about
6.5 GB peak for the whole cascade, measured, not assumed:

| Piece | Candidate (MLX) | Weights |
|---|---|---|
| VAD | Silero VAD (MLX port) | < 10 MB |
| ASR | Whisper large-v3-turbo fp16 / 4-bit | 1.6 / 0.46 GB |
| text model | Qwen3-4B-Instruct-2507 4-bit (the Step 3 model) | 2.3 GB |
| TTS | Qwen3-TTS-0.6B 4-bit (Kokoro-82M dropped, 2026-12-14) | 1.7 GB |

**One runtime: mlx-audio.** Version 0.6.10 is already installed (mlx-vlm depends on it) and
covers every piece: Silero VAD, smart-turn end-of-turn detection, Whisper, Parakeet,
Qwen3-ASR, Voxtral Realtime, Kokoro, Qwen3-TTS and the speech-to-speech models. I'd pin
it in the `models` extra. Not used:
- **whisper.cpp** (v1.9.6, MIT): a second runtime for a model mlx-audio already runs.
- **faster-whisper** (1.2.1): CTranslate2 has no Metal backend, so it runs on the CPU.
- **the `silero-vad` package** (6.3, MIT): it pulls in PyTorch; mlx-audio's MLX port of
  the same model does not.
- **librosa 1.0.1**: needs Python 3.12+, and the project supports 3.11.

**Models checked on the Hugging Face API** (licence, size, last update):

| Use | Model | Licence | Size (MLX) | Languages |
|---|---|---|---|---|
| ASR | `openai/whisper-large-v3-turbo` (`mlx-community/whisper-large-v3-turbo-asr-fp16`, `-4bit`) | MIT (4-bit repo: Apache-2.0) | 1.6 / 0.46 GB | 99, en + es |
| ASR | `nvidia/parakeet-tdt-0.6b-v3` (`mlx-community/parakeet-tdt-0.6b-v3`) | CC-BY-4.0 | 2.5 GB | 25 European, en + es |
| ASR | `Qwen/Qwen3-ASR-1.7B` (`mlx-community/Qwen3-ASR-1.7B-8bit`), 0.6B | Apache-2.0 | 2.5 GB | 30, en + es |
| ASR, streaming | `mistralai/Voxtral-Mini-4B-Realtime-2602` (4-bit) | Apache-2.0 | 3.1 GB | 13, en + es |
| VAD | Silero VAD (`mlx-community/silero-vad`) | MIT | < 10 MB | any |
| end of turn | `pipecat-ai/smart-turn-v3` (`mlx-community/smart-turn-v3`) | BSD-2-Clause | 30 MB | en + es among 23 |
| TTS | `hexgrad/Kokoro-82M` (dropped 2026-12-14: needs GPL espeak-ng even for English in mlx-audio) | Apache-2.0 | 0.4 GB | en; es needs espeak-ng (GPL-3.0, decision 3) |
| TTS | `Qwen/Qwen3-TTS-12Hz-0.6B` (4-bit) | Apache-2.0 | 1.7 GB | 10 incl. en + es |
| TTS | `k2-fsa` OmniVoice (`mlx-community/OmniVoice-4bit`) | code Apache-2.0; **weights CC-BY-NC** (checked 2026-12-16) | 1.1 GB | multilingual |
| — excluded | Piper (`piper-tts` 1.9.1) | **GPL-3.0** since the move to OHF-Voice | | |
| — excluded | Voxtral-4B-TTS | **CC-BY-NC-4.0** | | |

The end-to-end candidates are in section 3.

## Decisions to review

Each is a choice that is yours, or a departure from your brief, with my recommendation.

1. **ASR candidates: four, chosen on val.**
   - Whisper large-v3-turbo, Parakeet-TDT-0.6B-v3, Qwen3-ASR (1.7B, with 0.6B as a size
     point) and Voxtral-Mini-4B-Realtime (the one built for streaming).
   - All are permissive (Parakeet is CC-BY-4.0: attribution only).
   - Whisper also runs at 4-bit as a quantization point.
2. **VAD and end of turn.** Silero VAD decides speech or silence; when the user has
   *finished* is a knob on val: a silence timeout (300, 500 or 800 ms) against
   smart-turn-v3, a model that predicts turn ends from the audio. A turn ended too early
   cuts off "December... fourth"; too late adds latency.
3. **TTS, and the Spanish licence problem.**
   - Kokoro sounds good and is tiny, but for Spanish it phonemises through espeak-ng,
     which is GPL-3.0 and loaded as a shared library. That is a licence question for an
     MIT project, even for local use.
   - **Recommendation:** candidates Qwen3-TTS-0.6B (Apache-2.0, speaks both languages)
     and Kokoro for English only; Kokoro for Spanish only if you accept espeak-ng.
   - OmniVoice is a third candidate if you want one more. (Its weights turned out to be
     CC-BY-NC, checked 2026-12-16; it only makes the synthetic evaluation voices.)
4. **End-to-end: no model meets every requirement.** Section 3 has the table.
   Recommendation: run **LFM2.5-Audio-1.5B** as an English-only end-to-end reference.
   - It fits (1.8 GB) and mlx-audio runs it, but its licence (LFM Open License 1.0) is not
     permissive: commercial use is free only under $10M annual revenue.
   - So it is a research comparison, never the product path, and the Spanish row of the
     table says "no fitting end-to-end model".
   - **Alternatives:** drop end-to-end entirely; or add a middle design, Voxtral-Mini-3B
     (Apache-2.0, audio in and text out, speaks Spanish) followed by TTS. It needs a local
     4-bit conversion: only a 9.4 GB bf16 MLX copy is published.
5. **The text model maps the question; fixed code gives the answer.**
   - In the cascade, Qwen3-4B (the Step 3 model) turns the transcript into one of the 11
     question types (plus the document for item deadlines), under a JSON schema.
   - The answer comes from the notice's ground truth through the Step 3 answer mapping,
     rendered by a fixed template and the verbaliser (decision 8). The model never writes
     a date or an amount.
   - The end-to-end model gets the same facts as text and must speak them itself.
   - This keeps the comparison about speech: reading errors belong to Step 3, and Step 6
     joins the two.
6. **Speech data: speaker-disjoint, and honest about what has speaker ids.**
   - **Multilingual LibriSpeech** (CC-BY-4.0, has `speaker_id`, English and Spanish) is the
     public base for WER. Speakers are assigned to val or test by a hash of the speaker id.
   - **FLEURS** (CC-BY-4.0) has *no speaker ids*, only gender, so speaker-disjoint splits
     cannot be proven. I'd use only its own test split, as an extra test set labelled
     "speaker overlap unknown", never for selection.
   - **Common Voice** (CC0, has speaker ids) left Hugging Face in October 2025. It is
     downloadable from the Mozilla Data Collective after you create an account and accept
     its terms, so it's optional, and your call.
   - **Your recordings:** each speaker goes wholly into one split. With one speaker, all of
     it goes to test. **Recommendation:** at least 4 speakers per language (2 val, 2 test),
     with written consent (decision 13).
   - **Synthetic spoken questions** (TTS voices, each voice a "speaker") fill the
     question set out. They are labelled synthetic in every table and never pooled with
     human speech (the Step 3 rule C5). They are made with a TTS model that is *not* a
     candidate, so no candidate is tested on its own voice.
7. **Spoken numbers need inverse text normalisation (ITN).**
   - To score "the fourth of December" against `2026-12-04`, the transcript is first
     turned back into written form.
   - A small rule-based ITN for English and Spanish (dates, amounts, digit strings, spelled
     case numbers, phone numbers) feeds the 2C normalisers.
   - NeMo's text-processing package does this too but needs pynini (heavy, hard to install
     on macOS). I'd write ours (about 300 lines, tested on a table of spoken forms).
8. **The assistant never hands digits to the TTS.**
   - Every value goes through a verbaliser first:
     - **dates** from the ISO date, as "Thursday, July 9, 2026" or "jueves 9 de julio de
       2026", so "07/09" is never read aloud: in Spanish it means 7 September;
     - **amounts** in words with the currency;
     - **case numbers** spelled in groups ("W M, R N, 8 7 5, 5 7, 2 5 2");
     - **phone numbers** in digit groups.
   - The round trip is measured with and without the verbaliser (raw text to TTS), as an
     ablation, so the size of the problem it solves is on the record.
9. **Noise: a deterministic sweep, by licence.**
   - **Sources:**
     - household (kitchen, living room, washing machine) and street (traffic, square,
       café) from **DEMAND**;
     - household and street clips from the **MUSAN** noise subset (CC-BY-4.0 overall);
     - **TV** made from MUSAN speech plus music, only files whose per-file licence allows
       it (no NC), or **FSD50K** "Television" clips under CC0 or CC-BY only.
   - DEMAND's Zenodo record says CC-BY-4.0 but its description says CC-BY-SA-3.0, so I
     treat it as share-alike. That matters only if mixed audio is ever shared, and it never
     leaves this machine.
   - **ESC-50 and WHAM! are out:** non-commercial licences.
   - **SNR sweep:** clean, 20, 10, 5 and 0 dB, mixed with fixed seeds. Noise *files* are
     split between val and test as well, so selection does not tune to a recording.
10. **Selection as in Step 3, resampling speakers.**
    - **Tie rule:** val only, in stages; ties come from overlapping 95 % bootstrap
      intervals, resampling *speakers* (a speaker's utterances are not independent).
    - **Locking:** a frozen config and scorer hash; a ledger; one test run; latency only
      from cool-start dedicated runs.
    - **Criteria, in order:**
      1. wrong entities passed on (a misheard date, amount or case number that the cascade
         would act on);
      2. entity accuracy;
      3. WER;
      4. median time to first audio from the cool-start runs.

      That means a short latency run for each finalist (12 utterances), not the long runs.
11. **Streaming interface designed now, built partially.** Section 6 defines events,
    frames and the session state machine. Partial transcripts are produced and timed, but
    **only a final transcript can trigger an answer**: a partial ("July...") must never
    lead to a spoken deadline.
12. **Language is configuration.**
    - `configs/speech.yaml` lists `languages: [en, es]`.
    - Each model entry lists its languages, and the config is rejected if a chosen model
      does not cover a configured language.
    - If Step 1 picks Haitian Creole: only Whisper covers it among these ASR models, and
      none of these TTS models do. The check will say so rather than fail quietly.
13. **Recordings of people are personal data.**
    - Written consent per speaker (form in `docs/recording_consent.md`), anonymous
      speaker ids, withdrawal honoured by deleting the speaker's files and rebuilding.
    - Audio stays in `data/` (git-ignored, DVC local remote only), and the data card gets a
      speech section.
    - Speakers read scripted prompts with invented notice data only, never their own
      details.

## 1. Pieces and interfaces (`noticewise.speech`)

```python
class Transcript(BaseModel):  # frozen
    text: str  # as decoded
    language: str  # requested, or detected
    words: tuple[Word, ...]  # text, start_s, end_s, probability (when the model gives them)
    final: bool
    confidence: float | None  # min word probability, the C1 rule from Step 3


class Recognizer(Protocol):  # ASR
    def transcribe(self, audio: Audio, language: str) -> Transcript: ...
    def stream(
        self, chunks: AsyncIterator[AudioChunk], language: str
    ) -> AsyncIterator[Transcript]: ...


class Synthesizer(Protocol):  # TTS
    def synthesize(self, text: str, language: str, voice: str) -> AsyncIterator[AudioChunk]: ...


class TurnDetector(Protocol):  # VAD + end of turn
    def feed(self, chunk: AudioChunk) -> list[VadEvent]: ...  # speech_start, speech_end, turn_end
```

- **Audio in:** 16 kHz mono PCM16, 20 ms frames.
- **Audio out:** 24 kHz mono PCM16. A model with another output rate is resampled at the
  edge, with a pure-numpy polyphase resampler, so no librosa.
- **Recognizer word confidences** are recorded where the model provides them: Whisper and
  Parakeet give token probabilities. A spoken entity's confidence is the minimum over its
  words, as in Step 3.

## 2. Cascade

1. **Turn detection:** Silero VAD on 20 ms frames, then the end-of-turn rule (decision 2).
2. **ASR:** of the audio since speech start, with the language set (not detected), because
   language detection on short questions is a known failure. Detection is measured
   separately, as a check.
3. **Intent:** Qwen3-4B with a JSON schema: `{question_type, document, language}` or
   `{question_type: "unclear"}`. "Unclear" makes the assistant ask the person to repeat;
   it is counted as a miss, never as dangerous.
4. **Answer:** the Step 3 answer mapping over the notice's ground truth (decision 5), then
   a template per question type and language, then the verbaliser (decision 8).
5. **TTS:** streamed by sentence. The first sentence holds the value ("Your response is
   due Thursday, July 9, 2026"), so the value is what arrives first.

**Ablations, declared before the test run:**
- the verbaliser off (raw digits to TTS);
- the silence-timeout end of turn, if smart-turn wins;
- language auto-detection instead of the set language;
- Whisper 4-bit against fp16.

## 3. End-to-end

**Requirements:** fits in about 6.5 GB, permissive licence, speaks English *and* the
second language, runs on this Mac. Checked 2026-12-13:

| Model | Licence | Size | Speech out | Why it fails or passes |
|---|---|---|---|---|
| Qwen2.5-Omni-7B | Apache-2.0 | 22 GB bf16; no MLX port with the speech head | en, zh | does not fit; no Spanish speech |
| Qwen2.5-Omni-3B | Qwen Research (non-commercial) | MLX "Thinker" only (text out) | — | licence; no speech out in MLX |
| Qwen3-Omni-30B-A3B | Apache-2.0 | 21.8 GB at 4-bit | multi | does not fit 16 GB |
| Nemotron-3-Nano-Omni-30B-A3B | other | 20.7 GB at 4-bit | — | does not fit |
| NemotronLabs-VoiceChat-11B | OpenMDW-1.1 | 9.2 GB at 4-bit | en | over budget, English only |
| Ming-3.0-audio-tiny | MIT | 8.75 GB at 4-bit | en, zh | over budget, no Spanish |
| MiMo-Audio-7B | MIT | 16 GB bf16, no MLX 4-bit | en, zh | does not fit, no Spanish |
| Kimi-Audio-7B | MIT | 22.6 GB (MLX) | en, zh | does not fit |
| Gemma 3n E2B / E4B | Gemma terms | 10.9 / 15.7 GB | **text only** | no speech out |
| Moshi (moshiko q4) | CC-BY-4.0 | 5.2 GB | en | fits, but takes no text context: it cannot be told the notice's facts |
| **LFM2.5-Audio-1.5B** | LFM Open License 1.0 (free under $10M revenue) | **1.8 GB** at 4-bit | en | **fits and takes a system prompt; not permissive, English only** |

**Verdict (a finding):** no small, permissively licensed speech-to-speech model with
Spanish speech output fits 16 GB. Accepted on 2026-12-13: the comparison design is
Voxtral-Mini-3B (Apache-2.0, audio in, text out, Spanish) followed by the cascade's TTS;
LFM2.5-Audio is dropped.

**How the end-to-end model is scored:**
- **Inputs:** the same audio, the notice facts as text and a fixed instruction
  ("answer only from these facts; if the question is unclear, ask again").
- **Scoring:** its spoken answer is transcribed by *two* different ASR judges (the val
  winner and a model from another family) and scored with the same ITN and normalisers.
  Only answers both judges agree on are scored automatically.
- **Spot check:** I listen to 50 disagreements and 50 random answers and report how often
  the judges were wrong.

## 4. Evaluation audio (`data/audio/`, DVC)

| Set | Source | Speakers | Splits | Purpose |
|---|---|---|---|---|
| `public_read` | MLS en + es | real, ids known | val / test by speaker hash | WER by language and noise |
| `fleurs_test` | FLEURS test, en_us + es_419 | real, ids unknown | test only, labelled | a second WER check |
| `questions_human` | your recordings (scripts from 2C) | real, consented | by speaker | intent, entity and WER on our domain |
| `questions_synth` | a non-candidate TTS, several voices; each clip checked (length, entity round trip) | synthetic | by voice | volume for intent and entities; never pooled |
| `entities` | scripted sentences that state a value (human + synthetic) | both | by speaker | entity accuracy |
| `answers` | every answer the assistant would speak | TTS output | the 2C split of the notice | round trip |

- **Scripts:** `noticewise speech script` writes a recording script, like the 2B shoot
  list, with these lines:
  - 2C question templates, translated into Spanish (machine-written and flagged unreviewed,
    like the 2A taglines);
  - entity sentences filled from 2C notice ground truth ("My case number is WM-RN-87557252",
    "Dice que tengo hasta el 4 de diciembre"), using notices of the matching 2C split, so
    test values stay in test;
  - spoken-form variety: "December fourth", "twelve four", "the fourth of December",
    "oh-seven-oh-nine".
- **Recording protocol:** `docs/recording_script.md`. Phone, quiet room, 16 kHz
  WAV, one file per prompt; an ingest check flags clipping, silence and wrong duration.
- **Noise mixing:** each clean utterance at each SNR, its noise file drawn from that
  split's own noise pool, seeded by the utterance id.
- **Sizes** (planned, at the selected SNRs):
  - `public_read`: about 400 utterances per language for val and 800 for test;
  - questions and entities: about 300 per language from synthetic voices, plus whatever
    you record.

## 5. Metrics

**Speech in:**
- **WER and CER**, with jiwer 4.0.0 (Apache-2.0), by language × noise type × SNR × source.
  - Text is normalised the same way on both sides: lower case, punctuation removed,
    numbers through ITN.
- **Entity accuracy** for dates, amounts, case numbers and phone numbers, by type. An
  entity is correct when its ITN'd, 2C-normalised value is exact.
- **Wrong entities passed on (headline):** an entity heard wrong *and* passed to the
  answer step, over all entity utterances. It is independent of confidence, as in Step 3
  C1.
- **Abstention policy:** a confidence threshold makes the assistant ask again. Reported
  with a risk-coverage curve and a calibration check, τ chosen on val.
- **Intent accuracy** (cascade) on spoken questions, and "unclear" rates.

**Speech out:**
- **Round-trip survival:** the share of spoken answers whose value comes back exactly
  through *both* ASR judges, by entity type and language, with and without the verbaliser.
- **Dangerous round-trip errors:** a date or amount that comes back as a *different*
  valid value.

**Cost**, only from short cool-start runs (Step 3 C4):
- **time to first audio:** from the end of the user's speech to the first output sample,
  split into end-of-turn wait, ASR, intent and the first TTS chunk;
- **real-time factor** of ASR and TTS;
- **peak memory** with every cascade model loaded: MLX peak and process RSS.

**Headline table:** cascade vs end-to-end, per language × noise level. Rows:
- wrong entities passed on [CI];
- entity accuracy [CI];
- WER [CI];
- round-trip survival;
- time to first audio, median and p90.

Synthetic rows are labelled and never pooled with human speech.

## 6. Streaming interface (for Step 13)

**Transport-agnostic events**, with JSON envelopes plus binary audio frames. Over WebRTC
in Step 13: audio travels as audio tracks (Opus, decoded at the edge to this PCM) and
events on a data channel. No redesign is needed.

```
client -> server
  session.start   {session_id, language, notice_id, sample_rate_in: 16000}
  audio.in        binary: seq (u32), capture_ms (u64), PCM16 20 ms frame
  turn.end        {}            # push-to-talk release (hands-free uses VAD instead)
  barge_in        {}            # the user speaks over the reply: stop speaking
  session.end     {}

server -> client
  vad             {state: speech_start | speech_end, at_ms}
  transcript      {text, final: bool, stable_prefix_chars, at_ms}
  answer.text     {delta, final: bool}
  audio.out       binary: seq, PCM16 24 kHz chunk (about 100-200 ms)
  turn.done       {timings: {endpoint_ms, asr_ms, intent_ms, first_audio_ms}}
  error           {code, message}
```

- **Session states:** `idle → listening → thinking → speaking → idle`. `barge_in` from
  `speaking` goes back to `listening`, and the rest of the reply is dropped.
- **Partial transcripts:**
  - Voxtral Realtime streams natively;
  - Whisper and Qwen3-ASR re-decode a growing buffer every 500 ms and keep the prefix two
    passes agree on (the "local agreement" rule);
  - Parakeet streams by chunks.
  - Partial latency and the share of text that later changed are reported.
  - **Only `final: true` transcripts reach the intent step.**
- **Built now:** an in-process `Session` (asyncio) implementing these events, a WAV-file
  client for tests, and the timing fields. **Not built:** the network transport.

## 7. Engineering

- **Extras:**
  - `models` gains `mlx-audio==0.6.10`, with the Apple-silicon marker;
  - a new `speech` extra for every platform: `soundfile` (BSD-3) and `jiwer==4.0.0`;
  - resampling and mixing in numpy.
- **CI never downloads a model.** A fake recognizer returns the reference text with seeded
  errors, and a fake synthesizer turns text into a tone sequence that the fake recognizer
  decodes back. ITN, the verbaliser, mixing, metrics, the session state machine and the
  report run for real.
- **Config:** `configs/speech.yaml` holds models pinned to revisions, languages, SNRs,
  noise sources and licences, selection stages, ablations, and the frozen block with the
  scorer hash.
- **DVC stages:**
  - data: `speech_public`, `speech_noise`, `speech_synth`, `speech_mix`;
  - eval: `speech_val_*` and `speech_test_*`, with the test stages frozen after their
    single run.
- **CLI:**
  - data: `noticewise speech script`, `ingest-recordings`, `build-audio`;
  - evaluation: `noticewise speech eval run --design {cascade,e2e} --split {val,test}`,
    `freeze`, `latency` and `report`;
  - a demo: `noticewise speech demo --notice ID --wav FILE`, which plays the reply.
- **Results:**
  - the report: `docs/results/step4_speech.md`;
  - the ledger: `docs/results/step4_test_runs.jsonl`;
  - the latency record: `docs/results/step4_latency.json`.

## Files

```
configs/speech.yaml
src/noticewise/speech/schema.py      Audio, AudioChunk, Transcript, events
src/noticewise/speech/audio.py       PCM I/O, resampling, SNR mixing
src/noticewise/speech/vad.py         Silero + end-of-turn rules
src/noticewise/speech/asr.py         recognizer adapters (mlx-audio) and the fake
src/noticewise/speech/tts.py         synthesizer adapters, the runaway guard
src/noticewise/speech/itn.py         spoken -> written (en, es)
src/noticewise/speech/verbalize.py   written -> spoken (en, es)
src/noticewise/speech/intent.py      transcript -> question type (Qwen3-4B, JSON schema)
src/noticewise/speech/cascade.py     the cascade turn
src/noticewise/speech/e2e.py         the end-to-end adapter (main side of the worker)
src/noticewise/speech/voxtral_worker.py  the Voxtral worker (runs in envs/voxtral)
src/noticewise/speech/worker_client.py   JSON-lines subprocess client (reusable, Step 12)
envs/voxtral/                        the worker's own pinned Python 3.13 environment
src/noticewise/speech/session.py     streaming session state machine
src/noticewise/speech/data/          public sets, noise, scripts, ingest, mixing, splits,
                                     ground-truth questions (truth.py; data tooling),
                                     synthetic clip checks (checks.py)
src/noticewise/speech/evals/         scoring, selection, freeze/ledger, latency, report
typings/                             stubs for the mlx-audio functions used
tests/speech/
docs/recording_script.md, docs/recording_consent.md, configs/licences.yaml,
docs/followups.md
docs/results/step4_speech.md, step4_test_runs.jsonl, step4_latency.json
```

Selection, bootstrap, freeze and ledger code is shared with Step 3 by moving it to
`noticewise/evals/common/`, not copied.

## Tests (CI, no models)

- **ITN:** a table of spoken forms per language, from "December fourth twenty twenty-six"
  to "el cuatro de diciembre de dos mil veintiséis", and "oh seven oh nine" to "0709".
  Property test: verbalise then ITN gives back every date, amount and digit string.
- **Verbaliser:** no digit-slash date ever reaches the TTS text; Spanish dates are day
  first; amounts round-trip to the cent.
- **Mixing:** the measured SNR is within 0.1 dB of the target; mixing is deterministic by
  seed; noise files never cross splits.
- **Splits:** no speaker in two splits; test entity values come from test notices only;
  the FLEURS rows carry their label.
- **Session:** the state machine order; barge-in drops the rest of the reply; partial
  transcripts never reach the intent step; timing fields are present.
- **End to end with fakes:** script → audio → cascade → scoring → report, rerun
  byte-identical.
- **Freeze:** a test run is refused when the config or scorer changed; second runs need a
  reason.
- **Packaging:** mlx-audio carries the macOS marker; no GPL package in either lock file;
  no product package imports PyMuPDF (statically, through any noticewise module, and at
  run time).
- **Strict numbers:** every amount, date, id and phone phrase not read whole is
  unparseable and carries no value; the round-trip judge counts extra words.
- **TTS guard:** a runaway sentence is retried with another seed, then the answer falls
  back to text (cascade turn and session); calibration on val; counts per language.
- **Synthetic clip checks:** a runaway or cut clip fails its length; a wrong, ambiguous,
  missed or unparseable value fails the round trip; either validator may recover it; a
  document must be heard whole; a question with no entity must be within WER 0.5 for one
  validator. Each validator's pass rate and each voice and language's rejection rate are
  counted, with a flag over 10 %. Synthetic rows never reach the report's headline. Rejected clips are kept apart, counted and never listed;
  a smuggled or unchecked synthetic utterance stops the build; verdicts are reused, and
  re-checked when the rules change.
- **Model weights:** every synthetic-voice model has its weights licence recorded and
  matching the config; non-commercial weights only for `synth_voices`.
- **Worker boundary:** the Voxtral worker in `--fake` mode echoes what it received, so the
  audio and JSON crossing the process boundary are checked byte for byte; crashes, hangs,
  refusals and bad handshakes are tested.

## Run budget (estimated; measured numbers will replace these)

- **Downloads:** about 10 GB of models; MLS en + es subsets and FLEURS test about 6 GB;
  noise about 13 GB (MUSAN 11 GB; DEMAND and FSD50K clips selectively).
- **Val:**
  - ASR: 4 candidates × 2 languages × 5 SNRs × about 700 utterances, at a real-time
    factor around 0.1, so about 3–4 h;
  - TTS round trip: about 1 h;
  - end-to-end: about 1 h.
- **Test:** about 6 h with the ablations.
- **Total:** about 12 h of model time, in overnight runs after the Step 3 test campaign,
  on the charger.

## Done when

- [ ] Cascade vs end-to-end table per language and noise level, with intervals; synthetic
      rows labelled and never pooled.
- [ ] Entity accuracy and wrong entities passed on reported on their own, with the
      verbaliser ablation.
- [ ] TTS round trip for every answer type in both languages, with extra words, runaways
      and fallbacks to text counted per language.
- [ ] Time to first audio, real-time factor and peak memory from cool-start runs.
- [ ] One frozen test run in the ledger; the streaming session implemented in-process with
      the event schema documented.
- [ ] `make check` green with no loosened gates; CI never touches a model; README updated.

## Risks

- **Few real speakers.** With 1–3 speakers, real-speech rows say little. The report keeps
  them separate and marks them provisional, as with Step 3's real photos.
- **ASR as the judge of TTS.** A judge can repair or break a value. Using two judges from
  different families plus a listening spot-check bounds this but does not remove it.
- **mlx-audio moves fast** (0.6.10 is six days old). It is pinned, and only the adapters
  touch it.
- **Spanish TTS** depends on decision 3; if neither candidate sounds acceptable, Spanish
  speech out is reported as a gap.
- **No end-to-end model in Spanish.** This is a real finding about the current small-model
  landscape, not a missing experiment, and the report says so.
