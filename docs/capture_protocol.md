# Capture protocol: photographing printed notices (Steps 2B and 2C)

You print synthetic notices, photograph them under 11 conditions, and run one command.
Every photo is then labelled automatically: which notice and page it shows, and where every
field sits in it. Nothing is drawn by hand. Plan:
[docs/plans/step2b_photo_capture.md](plans/step2b_photo_capture.md).

## 0. Before you start (once)

1. **Turn off location for the Camera app.** Raw photos keep their metadata on disk until
   you delete them. Ingest strips it from curated output, but it's better never recorded.
   - iPhone: **Settings → Privacy & Security → Location Services → Camera → Never**.
2. **Turn off Live Photos** (the circle icon at the top of the Camera app). You want still
   photos only.
3. Leave the format on **High Efficiency (HEIC)**. HEIC, JPEG and PNG are all accepted.

## 1. Build and print the printset

```
uv run noticewise data printset --n 40 --seed 0
```

This prints the output folder, by default `data/printsets/printset-s0-n40/`:

- `printset.pdf`: about 73 Letter sheets (40 notices; most are 2 pages);
- `checklist.md`: which sheets to photograph for each condition, as checkboxes;
- `print_ground_truth.jsonl` and `manifest.json`: used by ingest; don't edit them.

**Print `printset.pdf` with these settings:**

- **Actual size / 100 %.** Never "Fit to page" or "Shrink oversized pages".
- US Letter paper, plain white (20–24 lb).
- Single-sided.
- Colour preferred; greyscale also works.

Every sheet carries 14 small square markers and 2 QR codes in its margins, plus a grey
footer such as `noticewise printset 3fa9c210 | sheet 12/73 | …`. Use the sheet number to
find sheets from the checklist. Don't cut, cover or write on the margins.

## 1b. Choose the pages for the test splits: the shoot list

Each notice's split (train, val, test, or the unseen-layout test) comes from a hash of its id
and never changes, whatever you photograph ([Step 2C plan](plans/step2c_dataset.md)). Which
printed pages you photograph is your choice. Photograph the test pages first so both test
splits get enough real photos:

```
uv run noticewise data shoot-list --out data/printsets/printset-s0-n40/shoot_list.md
```

- **What it lists:** for each test split (`test` and `test_unseen_layout`), the pages of
  `printset.pdf` to photograph, in priority order. Each row has the notice, its page and
  layout, the accepted photos it already has, and a suggested set of conditions.
  - The page number is the sheet number printed in each sheet's footer.
  - Layouts take turns in the order, so every layout gets photos early.
- **Target:** 3 accepted photos per condition in each test split (`shoot_list` in
  `configs/dataset.yaml`). Accepted photos already taken are subtracted; calibration
  photos don't count.
- **`partial_crop` is on the list on purpose.** These photos are the only real test cases
  of a field cut off at the edge of the image, where the right answer is "insufficient
  evidence".
- **Folding and crumpling** use a **second printed copy** of the listed page. The "Second
  copy" column says which pages to print again. The first copy stays flat for the other
  conditions.
- **Re-run it after each ingest,** and the list updates.

The printset's `checklist.md` still covers the whole shoot. The shoot list says which pages
to do first.

## 2. Photograph

Put each photo in the folder for its condition. The folder name *is* the label, so nothing
needs tagging:

```
data/photos/raw/<condition>/
```

**Do the conditions in this order.** The last two damage paper permanently, and
`checklist.md` gives them their own sheets.

| # | Folder | Photos | How |
|---|---|---|---|
| 1 | `flat_daylight` | 24 | One sheet flat on a plain table by a window; phone held above it, roughly parallel to the page |
| 2 | `flat_indoor_warm` | 20 | Same, at night under a warm lamp; no daylight |
| 3 | `dim` | 18 | One weak light (hallway or bedside lamp); let the phone choose Night mode if it wants |
| 4 | `flash_glare` | 18 | Flash forced on, phone square to the page, so a glare spot lands on the paper |
| 5 | `tilted_30deg` | 20 | Camera about 30° off vertical, so the far edge of the page looks smaller |
| 6 | `handheld_skew` | 20 | Hold the page in one hand at a natural angle; your hand only at the edge |
| 7 | `shadow_hand` | 18 | Your hand's or the phone's shadow falls across part of the page |
| 8 | `on_patterned_surface` | 16 | Page on patterned fabric, wood grain or a printed tablecloth |
| 9 | `partial_crop` | 16 | 10–30 % of the page outside the frame; keep at least 3 markers and 1 QR in view |
| 10 | `trifold_creases` | 16 | Fold the sheet in thirds like a mailed letter, unfold it, lay it down, photograph it (2 photos per sheet) |
| 11 | `crumpled_flattened` | 14 | Crumple the sheet into a ball, flatten it by hand, photograph it (2 photos per sheet) |

That is **200 photos**, about 2.7 per sheet. Tick each sheet in `checklist.md` as you go.

**For every photo:**

- **Lay the sheet directly on the table, never on top of the other printed sheets.** In the
  pilot, sheets photographed on the stack had lifted, curled edges, and that put the field
  boxes 1–3 pt off (see [data notes](data_notes.md)). Keep the rest of the stack out of
  the frame. Smooth a curled sheet flat with your hand first; your hand stays out of the
  photo.
- **Only the paper in frame.** No people, faces, hands beyond an edge, screens, mail, IDs,
  or any real document in the background.
- **One sheet per photo.** Two sheets in a frame are rejected.
- Keep at least 3 markers and 1 QR code visible. All of them is best.
- Some blur is fine; the dataset should be realistic. Ingest flags photos too blurry to
  identify.
- Rotation doesn't matter. Sideways and upside-down photos are handled.

## 3. Copy the photos to the Mac

- **AirDrop:** select the batch in Photos → Share → AirDrop → your Mac. The files arrive in
  `~/Downloads` as `.HEIC`. Move them into the right condition folder.
- **Or Photos on the Mac:** select the photos → File → Export → **Export Unmodified
  Original**, choosing the condition folder as the destination.

Work in batches, one condition at a time, so photos can't end up in the wrong folder.

## 4. Ingest

```
uv run noticewise data ingest-photos
```

It writes `data/photos/curated/`:

- `<photo_id>.jpg`: the photo with **all metadata removed** (EXIF including GPS, XMP,
  colour profile), upright and converted to sRGB;
- `overlays/<photo_id>.jpg`: the photo with every mapped field box drawn on it;
- `photo_ground_truth.jsonl`: one record per photo, including notice, page, field boxes
  (quadrilateral and bounding box), marker and QR regions, and quality metrics;
- `review.md`: a summary table, every photo that was rejected or needs review (with the
  reason and its overlay), and the box-accuracy check for every photo;
- `ingest_manifest.json`: thresholds, versions, counts and the calibration subset.

Running it again on the same raw folder gives the same output, so add photos and re-run
freely. Your raw photos are never changed or deleted.

## 5. Review and calibrate

1. Open `review.md` in VS Code's Markdown preview and look at the overlays it lists.
2. **Measure the true box error:**

   ```
   uv run noticewise data audit-photos
   ```

   It aligns every field of every photo with the exact printed page and writes
   `data/photos/audit/audit.md`: box error and IoU per photo and per field, split by
   calibration and evaluation, plus the audit's own noise floor measured on simulated
   photos.
3. **Calibration subset.**
   - The pilot's 8 photos are recorded in `configs/photos.yaml` under
     `calibration.photo_ids`.
   - For each new condition, `review.md` proposes two photo ids (by hash); add them to
     the list.
   - Gate thresholds may be tuned **only** on these photos, by the rule in the plan
     (calibration maximum × 1.3).
   - Set `thresholds_calibrated: true` once the fold conditions (`trifold_creases`,
     `crumpled_flattened`) have confirmed the fold side.
   - Every other photo is marked `split: evaluation` and must never be used for tuning.
4. Rejected photos can simply be retaken: put the new file in the same folder and re-run.
   - **Only new photos may join the calibration list.** A photo that is already in the
     dataset would move from its split to `calibration`. The dataset build refuses that,
     because existing items never move between splits.

## 6. Version the photos and rebuild the dataset

The raw photos are versioned with DVC, in a local store outside the repository
(`~/noticewise-dvc-store`). After a batch:

```
uv run --group dvc dvc add data/photos/raw     # record the new photos
uv run --group dvc dvc repro                   # ingest, audit, splits, augment, questions
uv run --group dvc dvc push                    # copy the data into the local store
uv run noticewise data stats                   # counts per split, condition and question type
```

`dvc repro` re-runs only the stages whose inputs changed, and never rebuilds the printset:
it is frozen, because the paper already exists. Commit the updated `data/photos/raw.dvc` and
`dvc.lock` yourself; DVC is set never to stage anything in git.

## Privacy

- These are your own photos of **synthetic** notices. The names, addresses and numbers
  are invented, and the phone and SSN-like numbers are in ranges that are never issued.
  `privacy.retain_raw_inputs` in `configs/base.yaml` governs documents users submit in
  Step 7; it does not apply here.
- Raw photos stay in `data/photos/raw/`, which is gitignored. Curated images and overlays
  never carry photo metadata; a test checks this for JPEG, PNG and HEIC inputs.
