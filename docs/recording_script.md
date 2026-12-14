# Recording script and protocol (Step 4)

How to record consenting speakers for the Step 4 speech evaluation. The lines themselves
are generated: `noticewise speech script` writes them to `data/audio/scripts/<split>_<lang>.md`
(and `data/audio/prompts.jsonl`), one table per split and language.

## Before anyone records

1. **Consent first.** Each speaker reads and signs [recording_consent.md](recording_consent.md).
   Nobody records before signing.
2. **Give each speaker a code** (`spk01`, `spk02`, ...) and add them to
   `data/audio/recordings/speakers.yaml`, *before any scoring*:

   ```yaml
   speakers:
     - {speaker_id: spk01, languages: [en], split: val, consent_signed: 2026-12-20, consent_version: 1}
     - {speaker_id: spk02, languages: [es], split: test, consent_signed: 2026-12-21, consent_version: 1}
   ```

   The file holds codes only, never names.
3. **Assign the split once and never change it.** Every speaker is wholly val or wholly
   test. Aim for at least 4 speakers per language: 2 val, 2 test. Alternate as people sign
   up (first English speaker val, second test, and so on). A speaker who reads both
   languages has one split for both.

## Which lines to read

- A **val** speaker reads `scripts/val_<lang>.md`, a **test** speaker `scripts/test_<lang>.md`.
  The test lines carry test-notice values, so they must never be read by a val speaker
  (ingest refuses such files and lists them in `ingest_flags.jsonl`).
- Each speaker reads **all question lines** and **all value lines** of their table, or as
  many as time allows, in the order given. If a session ends early, continue from where
  you stopped next time.
- Two kinds of line:
  - **questions** ("What is my monthly premium?"): ask them the way you would ask a
    helper;
  - **value sentences** ("The letter says I have until December fourth, twenty
    twenty-six."): read the value exactly as written. The words are the point: each line
    says a date, amount or number in one particular way people say it.
- The Spanish lines are machine-written and not yet reviewed. If a line sounds unnatural,
  read it as written anyway and note the prompt id. We fix the template and record again
  later.

## How to read

- Natural pace and your normal voice; no need to over-articulate.
- **Leave about half a second of silence before and after each line.** The end-of-turn
  detector needs the silence at the end.
- A slip, cough or restart: record the line again. Only the last take is kept.
- Never say anything personal. If it happens, delete the file.

## Where and how to record

- **Device:** a phone's voice recorder, held about 20 cm from the mouth, like in a call.
- **Room:** a quiet indoor room (no TV, no music, windows closed). The evaluation adds
  background noise itself, at controlled levels, so the recordings must be clean.
- **Format:** WAV, mono, 16 kHz or more (44.1 or 48 kHz is fine; ingest resamples). If the
  phone only records M4A or MP3, convert to WAV before ingest.
- **One file per line**, named `<prompt id>.wav` (for example `sp_0aa12a597c43.wav`), in
  `data/audio/recordings/<speaker code>/`.

## After recording

```
uv run --extra models noticewise speech build-audio --synthetic
```

Ingest checks every file and skips the ones that fail, listing each with its reason in
`data/audio/ingest_flags.jsonl`:

- length outside 0.5 to 30 seconds;
- too quiet (below -45 dBFS: probably silence or a wrong file);
- clipped (more than 0.1 % of samples at full scale: too close or too loud);
- a speaking rate outside 0.5 to 6 words per second (a wrong line, or cut off);
- a prompt from the other split, or in a language the speaker did not sign up for.

Re-record the flagged lines. Ingest writes 16 kHz copies to `data/audio/human/`; the
originals stay where they are.

## Storage and withdrawal

- `data/audio/` is git-ignored. Only the local DVC store (`dvc push` to the local remote)
  holds a copy. Never commit, upload or share a recording.
- **Withdrawal:** set `withdrawn: true` for the speaker in `speakers.yaml`, delete
  `data/audio/recordings/<code>/`, and run `build-audio` again: it deletes the speaker's
  ingested copies and rebuilds the manifests without them. Then run `dvc gc` on the local
  store so no old copy remains, and note the withdrawal (code and date only) in the plan.
