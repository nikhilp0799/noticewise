# Step 4 — Speech in and out (plan)

- **Status:** plan, for review (2026-12-13). Nothing below is built yet.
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
| TTS | Kokoro-82M / Qwen3-TTS-0.6B 4-bit | 0.4 / 1.7 GB |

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
| TTS | `hexgrad/Kokoro-82M` | Apache-2.0 | 0.4 GB | en; es needs espeak-ng (GPL-3.0, decision 3) |
| TTS | `Qwen/Qwen3-TTS-12Hz-0.6B` (4-bit) | Apache-2.0 | 1.7 GB | 10 incl. en + es |
| TTS | `k2-fsa` OmniVoice (`mlx-community/OmniVoice-4bit`) | Apache-2.0 | 1.1 GB | multilingual |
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
   - OmniVoice (Apache-2.0) is a third candidate if you want one more.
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
    - Written consent per speaker (template in `docs/speech_consent.md`), anonymous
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

**Verdict:** none fits with a permissive licence and Spanish speech. The recommendation is
decision 4 (LFM2.5-Audio as an English-only research reference).

**How the end-to-end model is scored:**
- **Inputs:** the same audio, the notice facts as a system prompt and a fixed instruction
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
| `questions_synth` | a non-candidate TTS, several voices | synthetic | by voice | volume for intent and entities; never pooled |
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
- **Recording protocol:** `docs/speech_capture_protocol.md`. Phone, quiet room, 16 kHz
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
src/noticewise/speech/tts.py         synthesizer adapters and the fake
src/noticewise/speech/itn.py         spoken -> written (en, es)
src/noticewise/speech/verbalize.py   written -> spoken (en, es)
src/noticewise/speech/intent.py      transcript -> question type (Qwen3-4B, JSON schema)
src/noticewise/speech/cascade.py     the cascade turn
src/noticewise/speech/e2e.py         the end-to-end adapter
src/noticewise/speech/session.py     streaming session state machine
src/noticewise/speech/data/          public sets, noise, scripts, ingest, mixing, splits
src/noticewise/speech/evals/         scoring, selection, freeze/ledger, latency, report
typings/                             stubs for the mlx-audio functions used
tests/speech/
docs/speech_capture_protocol.md, docs/speech_consent.md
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
- **Packaging:** mlx-audio carries the macOS marker; no GPL package in the lock file.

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
- [ ] TTS round trip for every answer type in both languages.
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
