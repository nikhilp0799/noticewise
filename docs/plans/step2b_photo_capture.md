# Step 2B — Real photos linked to exact ground truth (plan)

- **Status:** pipeline built 2026-12-01 (see [Implementation notes](#implementation-notes)); real photos not yet taken.
- **Scope:** README Step 2, item 3 (real photographic noise). Augmentation (item 4), audio
  (item 5), template-based splits (item 6) and DVC come later.
- **Builds on:** Step 2A ([step2a_notice_generator.md](step2a_notice_generator.md)). 2A
  output and the golden file do not change.

## Decisions

These come from the plan review on 2026-12-01. Where they conflict with anything below,
they win.

1. **14 markers, not 8.**
   - *The requirement:* a trifold makes three flat panels. Each panel needs at least 4
     markers whose centres are not collinear, so that a per-panel homography is possible
     later without reprinting.
   - *Why not 10:* the requested set (corners, top/bottom mid-edge, sides at ⅓ and ⅔
     height) can't meet that. A marker *at* ⅓ height straddles the crease and is folded
     through its middle. Moved off the crease, it belongs to one panel only, and the
     middle panel is left with 2 markers.
   - *The layout:* 4 corners, top and bottom mid-edge, and on each side one marker in the
     top panel, two in the middle panel and one in the bottom panel. Panel counts are
     top 5, middle 4, bottom 5.
   - *Clearance:* no marker comes within 0.8 in of a crease.
   - *Recorded:* every marker carries its `panel` (`top`, `middle`, `bottom`) in the print
     ground truth.
   - *Checked:* a config validator and a test require ≥ 4 non-collinear markers per panel.
   - v1 still maps with one global homography plus the non-planarity flag (open question 5).
2. **Location off before shooting.** The capture protocol tells you to turn off location
   for the Camera app (Settings → Privacy & Security → Location Services → Camera → Never),
   because raw files keep their metadata on disk. Curated output is stripped either way.
3. **Calibration subset.**
   - Gate thresholds are tuned only on a fixed, recorded subset of real photos.
   - Its photo ids are listed in `configs/photos.yaml` (`calibration.photo_ids`), copied
     into every ingest manifest, and marked `split: calibration` in the photo records.
     Every other photo is `split: evaluation`.
   - Until the list is filled in, ingest *proposes* a deterministic subset (2 per
     condition, by hash) and records the thresholds as uncalibrated.
   - Evaluation must exclude the calibration ids.
4. **Rotated photos.** Photos at 90°, 180° and 270° (including upside down) must be
   handled. Marker ids encode position, so the homography fixes orientation. A test covers
   all four rotations.
5. **Accepted as written:** 1 (90 % scale), 3 (2 QR codes), 4 (printset id in the
   payload), 5 (global homography + flag), 6 (JPEG quality 95), 8 (Markdown review),
   9 (OCR scope), 10 (ingest owns the curated folder), 11 (simulated photos separate),
   12 (OpenCV 4.14.0.94).
6. **Sizes adjusted to the measured margins.** Layout B's printed content box starts
   0.955 in from the top and bottom edges. A QR code from 0.30 in plus the 0.10 in
   clearance must stay inside that, so QR codes are **0.55 in**, not 0.60. The bottom
   margin also carries a 6 pt sheet footer; it is masked along with the markers.

## Goal

You print notices, photograph them under 11 conditions, drop the photos into one folder per
condition, and run one command. Every photo then comes out labelled automatically:

- which notice and page it shows;
- where every ground-truth field sits in the photo, as a quadrilateral plus its
  axis-aligned box;
- quality metrics, and a review report for anything doubtful.

Nobody draws boxes by hand. The link between a photo and its ground truth comes from
printed fiducials: ArUco markers for geometry, and a QR code for identity.

## Approach

```
2A generator ──► notices (unchanged) ──► PRINT MODE: each page scaled to 90 % on a fresh
                                         Letter page; 8 ArUco markers + 2 QR codes drawn
                                         in the freed margin ──► printset.pdf + print GT
                                                                       │
                                     you print at 100 %, photograph under 11 conditions
                                                                       ▼
data/photos/raw/<condition>/*.heic|jpg|png ──► INGEST
   1. decode (HEIC), apply EXIF orientation, convert to sRGB, drop ALL metadata
   2. detect ArUco markers (sub-pixel corners) ──► homography page→photo (RANSAC)
   3. rectify each QR zone through the homography ──► decode ──► printset, notice, page
   4. map every field box through the homography ──► quad + bbox (+ in-frame flags)
   5. quality: markers found, reprojection error, blur, non-planarity, OCR CER
   6. curated image, overlay, record ──► photo_ground_truth.jsonl + review.md
```

### Why print mode scales the page

The 2A layouts leave 0.45–0.65 in of blank margin. Home printers can't print the outer
0.17–0.25 in, which leaves a band only about 0.2 in wide. That is too thin for markers a
phone can find reliably when the photo is dim, blurred or far away.

Print mode therefore places each **unchanged** 2A page at **90 % scale**, centred on a new
Letter page, using `show_pdf_page` in PyMuPDF.

- **Margins:** every side then has at least 0.955 in of blank margin. Layout B, the
  tightest, measures 0.425 + 0.9 × 0.6 horizontally and 0.55 + 0.9 × 0.45 vertically.
- **No reflow:** nothing on the notice moves relative to anything else.
- **Exact print coordinates:** ground truth maps to the printed page by one exact affine
  map, `x' = 0.9x + 30.6`, `y' = 0.9y + 39.6` (in points).
- **Cost:** body text prints about 10 % smaller (10 pt → 9 pt; layout B's 6.5 pt taglines →
  5.85 pt). That is still normal fine-print size.

**Printer scaling doesn't break anything.** Everything is measured relative to the markers,
which go through the same printer. If someone prints with "fit to page" by mistake, the
page-to-photo relationship is still a homography. Unprintable margins don't matter either,
as long as the markers sit inside the printable area. They start 0.30 in from the edge.

## Marker and QR design

All sizes are in inches from the page edge. Everything is drawn as **vector squares** from
the ArUco and QR bit matrices, so it prints crisp at any resolution.

| Element | Spec |
|---|---|
| Dictionary | `DICT_4X4_50`: 4×4 data bits, largest inter-marker distance among small dictionaries, fast and robust |
| Marker size | 0.40 in square (0.067 in per module, including the black border). A 12 MP phone photo filling the frame gives about 120 px per marker, about 20 px per module |
| Positions → IDs | 14 markers, numbered clockwise from the top-left corner (see [Decisions](#decisions)). The ID *is* the position, the same on every page. Outer edges sit 0.30 in from the page edge; side markers are centred at 2.4, 4.7, 6.3 and 8.6 in from the top |
| QR codes | 2 per page, 0.55 in including a 2-module quiet zone. One in the top margin at 30 % of the width, one in the bottom margin at 70 %. Two codes let a partially cropped photo still identify the page |
| QR payload | `NW1\|<printset id, 8 hex>\|<notice_id>\|<page>/<pages>\|<check>` (e.g. `NW1\|3fa9c210\|s0-000007\|1/2\|8c41e0`), where `check` is the first 6 hex of SHA-256 of everything before it. No names, addresses or other personal fields. About 35 bytes: QR version 3-M |
| Clearance | Every marker and QR, plus a 0.10 in clearance, must lie outside the placed notice rectangle and inside the printable area (≥ 0.25 in from the edge). Checked when the printset is built and in tests |

The marker geometry is versioned (`NW1` in the payload). Ingest computes the homography from
the markers *before* it decodes the QR. That works because every page shares the same
marker geometry.

## Print mode: `noticewise data printset --n 40 --seed 0`

- **Notices:** generated with the normal 2A pipeline (`generate_run`), round-robin over the
  6 layouts, so 40 notices give 6–7 per layout. Five layouts are 2 pages, so 40 notices are
  about 73 pages. The 2A files land in `<printset>/notices/`, byte-identical to a normal run
  with the same seed and config.
- **Composition:** `printset.pdf` holds one Letter page per notice page, in order. Each
  page has its scaled notice, markers, QR codes, and a 6 pt footer in the bottom margin
  ("NW printset 3fa9c210 · sheet 12/73"), clear of all markers.
- **`print_ground_truth.jsonl`:** one record per notice, containing:
  - the 2A `Notice`, unchanged, in 2A coordinates;
  - the placement transform (scale, tx, ty);
  - per printed page: the sheet number, the content rectangle, the 8 marker corner
    quadruples, and the 2 QR rectangles with their payloads.
- **`manifest.json`:** printset id, seed, n, config hashes, marker-layout version, library
  versions.
- **`checklist.md`:** a printable capture checklist. For each condition it lists which
  sheets to shoot, as checkboxes, plus the order of the destructive steps.
- **Output path:** printed when done. Default
  `data/printsets/printset-s<seed>-n<n>-<id>/`, gitignored under `data/`.
- **Printset id:** the first 8 hex of SHA-256 of `print_ground_truth.jsonl`. It changes
  whenever anything printed changes.
- **Determinism:** the same seed and config give the same PDF bytes and the same ground
  truth. Tested.

## Capture protocol: `docs/capture_protocol.md`

Written for you to follow at the printer and with the phone.

- **Printing:** Actual size / 100 % (never "fit to page"), US Letter, single-sided, colour
  preferred. Plain white 20–24 lb paper.
- **Folders:** `data/photos/raw/<condition>/`. The folder name *is* the condition, so there
  is no tagging.

**Conditions and target counts** (200 photos). The order matters: destructive conditions
come last, and they use their own sheets so their damage isn't mixed with other conditions.

| # | Condition | Photos | Sheets | Notes |
|---|---|---|---|---|
| 1 | `flat_daylight` | 24 | any | page flat on a plain table, window light, phone above |
| 2 | `flat_indoor_warm` | 20 | any | warm lamp light, no daylight |
| 3 | `dim` | 18 | any | one weak light; let the phone pick its mode |
| 4 | `flash_glare` | 18 | any | flash on, phone square to the page, glare spot on the paper |
| 5 | `tilted_30deg` | 20 | any | camera about 30° off vertical |
| 6 | `handheld_skew` | 20 | any | page held in one hand, natural angle; hand only at the edge |
| 7 | `shadow_hand` | 18 | any | your hand's or the phone's shadow across part of the page |
| 8 | `on_patterned_surface` | 16 | any | page on patterned fabric, wood grain or a newspaper with no personal data |
| 9 | `partial_crop` | 16 | any | 10–30 % of the page outside the frame; keep at least 3 markers and 1 QR |
| 10 | `trifold_creases` | 16 | fold set A | folded into thirds like a mailer, unfolded, photographed |
| 11 | `crumpled_flattened` | 14 | fold set B | crumpled into a ball, flattened by hand, photographed |

- **Sheet assignment:** `checklist.md` assigns sheets per condition, balanced across the 6
  layouts and including page-2 sheets, about 2.7 photos per sheet.
- **Destructive conditions:** sets A and B are disjoint sheets held back from conditions
  1–9, so each kind of damage stays isolated. Fold first (condition 10), crumple last (11).
- **Privacy:** only the page in frame. No people, faces, screens, mail or real documents in
  the background. Turn off Location for the Camera app (Settings → Privacy → Location
  Services → Camera → Never). Ingest strips GPS anyway, but this keeps it out of the raw
  files too. Turn off Live Photos.
- **iPhone to Mac:** AirDrop the photos; they arrive as HEIC in Downloads. Move each batch
  into its condition folder. In Photos you can also use File → Export Unmodified Original.
  HEIC, JPEG and PNG are all accepted.

## Ingest: `noticewise data ingest-photos`

Defaults: `--raw data/photos/raw`, `--out data/photos/curated`. Printsets are discovered
automatically under `data/printsets/`, or given with `--printset`.

1. **Discover.** Files are `<raw>/<condition>/*`, matched case-insensitively by extension
   (`.heic/.heif/.jpg/.jpeg/.png`).
   - An unknown condition folder or an unsupported file type is reported, not ingested.
   - `photo_id = "ph_" + first 12 hex of SHA-256(raw bytes)`. It is content-addressed:
     renaming a file doesn't change it, and a duplicate file is reported once as a
     duplicate.
2. **Load.**
   - `pillow-heif` registers HEIC.
   - `ImageOps.exif_transpose` applies the orientation.
   - The embedded ICC profile (iPhones use Display P3) is converted to sRGB.
   - A new image is built from the pixels alone. EXIF (including GPS), XMP, ICC, MakerNotes
     and HEIC auxiliary images are all dropped before anything is written.
3. **Markers.** ArUco detection with sub-pixel corner refinement on the full-resolution
   greyscale image. If fewer than 3 markers are found, it retries on a contrast-equalised
   (CLAHE) image. Duplicate IDs mean two pages are in frame: rejected with that reason.
4. **Homography** from page points to photo pixels:
   - `cv2.findHomography` with RANSAC (threshold 3 px), refined on the inliers.
   - The RNG is seeded, so runs are reproducible.
   - It needs at least 3 markers whose centres span at least 25 % of the page area.
     Otherwise the photo is rejected with "too few markers (found 2: TL, ML)". No guessing.
5. **Identity.**
   - Each QR zone is projected into the photo, rectified to an upright 400 px square and
     decoded with OpenCV's QR decoders (`QRCodeDetectorAruco`, falling back to
     `QRCodeDetector`).
   - A bad checksum, an unknown printset, a page out of range, or two QR codes that
     disagree each reject the photo with a specific reason.
6. **Mapping.**
   - Each field box goes from 2A coordinates through the print transform and then the
     homography, giving a quad of 4 points plus its axis-aligned bbox.
   - Wrapped fields keep one quad per line, grouped by occurrence.
   - Each field records whether it is fully, partly or not in frame, and the visible
     fraction of its area.
7. **Quality metrics,** per photo:
   - markers found / expected, and which;
   - hull coverage;
   - reprojection RMSE (px) and RANSAC inlier ratio;
   - **blur:** variance of the Laplacian on the page rectified to a fixed 100 px/in, so
     photos taken at different distances are comparable;
   - **non-planarity:**
     - separate homographies are fitted on the top / bottom and left / right marker
       subsets (each needs at least 3 markers);
     - each subset's homography is compared with the global one over a grid in its own
       half of the page;
     - the photo is flagged when the largest disagreement exceeds 0.5 % of the page
       diagonal in the photo (for example 12 px when the page diagonal is 2,400 px);
   - **OCR alignment** (a soft signal):
     - every single-line field box is rectified at 300 px/in with 3 pt of padding and read
       with Tesseract (`--psm 7`, English);
     - the reading is compared with the ground-truth text, both raw and after normalising
       case, whitespace and diacritics (Tesseract `eng` can't read "ễ");
     - per-field CER and the photo median are reported. A high CER points at
       misalignment *or* at OCR mistakes, so it never rejects a photo on its own.
8. **Gates.** Thresholds live in `configs/photos.yaml`.

   | Status | When |
   |---|---|
   | `rejected` | no homography (too few markers), no valid QR, checksum mismatch, unknown printset, two pages in frame, duplicate file |
   | `needs_review` | reprojection RMSE > 2.0 px, blur < threshold, non-planar flag, median normalised OCR CER > 0.35, fewer than 80 % of fields in frame |
   | `accepted` | otherwise |

9. **Output** (`data/photos/curated/`, gitignored):
   - `<photo_id>.jpg`: the clean image, JPEG quality 95, 4:4:4, sRGB, no metadata. Written
     for accepted and needs-review photos.
   - `overlays/<photo_id>.jpg`, 1600 px on the long side:
     - field quads coloured by kind, with role labels on dates;
     - detected markers in green, expected-but-missing markers in red;
     - QR outlines;
     - a status banner.

     Rejected photos get an overlay too, when markers were found.
   - `photo_ground_truth.jsonl`: one record per photo, rejected ones included (with
     reasons and no boxes), sorted by `photo_id`.
   - `review.md`: a summary table by condition and status, then every rejected or
     needs-review photo with its reasons, metrics, and a link and thumbnail of its overlay.
   - `ingest_manifest.json`: thresholds, config hashes, library and Tesseract versions,
     counts, printset ids.
10. **Idempotency.**
    - Ingest owns the curated directory: it builds the whole output in a temporary
      directory, then swaps it in.
    - It only replaces an existing directory that contains an `ingest_manifest.json`.
    - No timestamps are written; RANSAC is seeded; JPEG encoding is deterministic.
    - Running it twice on the same raw folder gives byte-identical output. Tested.

## Photo ground-truth schema (`noticewise.data.photos.schema`)

Frozen pydantic models with `extra="forbid"`, like 2A.

```
PhotoRecord
  photo_id, raw_sha256, source_file (relative to raw/), condition,
  status: accepted | needs_review | rejected, reasons: [str]
  printset_id, notice_id, page (0-based), page_count         (None when rejected)
  image: {path, width, height}, overlay_path
  homography: 3×3, page points → photo pixels                   (print-page coordinates)
  markers: [{id, position, detected: bool, polygon_px: 4 pts}]  (projected when undetected)
  qr: [{slot: top|bottom, decoded: bool, polygon_px: 4 pts}]
  fields: [{path: "fields.dates[1]", role, text, occurrence, line,
            quad_px: 4 pts, bbox_px, in_frame: full|partial|none, visible_fraction,
            ocr: {text, cer, cer_normalized} | None}]
  quality: {markers_found, markers_expected, hull_coverage, reprojection_rmse_px,
            inlier_ratio, blur_laplacian_var, non_planar, non_planarity_px,
            ocr_median_cer, ocr_median_cer_normalized, fields_in_frame_fraction}
```

- Fields point back into the 2A `Notice` (`path`) and carry their role and text, so
  evaluation code doesn't need to join files for common questions.
- Validators enforce that:
  - quads have 4 points;
  - accepted and needs-review records have a homography and an identity;
  - rejected records have reasons and no fields.

## Keeping markers out of evaluation

- `noticewise.data.photos.mask.inpaint_fiducials(image, record)` builds a mask from every
  marker polygon and both QR polygons.
  - The polygons are projected through the homography, so markers that *weren't* detected
    are covered too.
  - The mask is dilated by 1.5 % of the marker side.
  - Then `cv2.inpaint(..., INPAINT_TELEA)`.
- Evaluation can report results with and without masking.
- The test checks three things on the inpainted image:
  - ArUco finds 0 markers;
  - QR decoding finds nothing;
  - pixels outside the dilated mask are unchanged.

## Privacy and `privacy.retain_raw_inputs`

- **The setting doesn't apply here.** `retain_raw_inputs: false` governs documents that
  *users* submit to the product (Step 7). These photos are your own test photos of
  synthetic notices: no real personal data, and the names and numbers are invented and
  fictional-range.
- **Raw photos stay in place.** They are kept in `data/photos/raw/`, which is gitignored.
  Ingest never modifies or deletes them.
- **Metadata is still stripped.** Photos carry *your* metadata (GPS, device, time), so
  curated output never contains it. A test checks the bytes of curated JPEGs and overlays
  for EXIF, GPS, XMP and ICC.
- **Recorded in config.** `configs/photos.yaml` states the dataset's provenance
  (`source: own_test_photos_of_synthetic_notices`), and the ingest manifest copies it.

## Synthetic photos (for tests and the demo)

`noticewise.data.photos.simulate` renders a printset sheet at 200 px/in and distorts it with
known parameters:

- warping with a random but bounded homography onto a textured background;
- Gaussian blur and sensor noise;
- brightness and gamma changes;
- a JPEG round-trip;
- a partial crop;
- a **fold**: the sheet is split along a line and each half warped with a different
  homography.

The true page-to-photo mapping is known exactly. Tests use it to measure where mapped boxes
land, and to report the error distribution (median, p95, max in px).

A CLI command, `noticewise data simulate-photos`, writes simulated photos to
`data/photos/simulated/<condition>/` for the demo. They are never mixed with real photos.

## Configuration: `configs/photos.yaml`

Pydantic-validated, frozen, with unknown keys rejected. It holds:

- printset settings: content scale, marker dictionary, size, offset and positions, QR size
  and slots, default n;
- the condition list with target counts;
- ingest thresholds: RANSAC threshold, minimum markers, hull coverage, RMSE, blur,
  non-planarity, CER, in-frame fraction;
- output settings: JPEG quality, overlay size;
- data provenance.

## File layout

```
configs/photos.yaml
docs/plans/step2b_photo_capture.md          (this file)
docs/capture_protocol.md
src/noticewise/data/photos/
  __init__.py
  config.py       PhotosConfig (+ loader)
  fiducials.py    marker/QR geometry, payload + checksum, vector drawing
  printset.py     print mode: compose printset.pdf, print GT, checklist
  schema.py       PhotoRecord and friends
  load.py         HEIC/JPEG/PNG decode, orientation, sRGB, metadata stripping
  detect.py       ArUco detection, homography, QR rectify + decode
  quality.py      reprojection, blur, non-planarity, OCR CER
  ingest.py       orchestration, gates, outputs, idempotent swap
  overlay.py      overlay drawing
  report.py       review.md
  mask.py         inpaint_fiducials
  simulate.py     synthetic photos with known truth
src/noticewise/cli.py                        + data printset / ingest-photos / simulate-photos
tests/data/photos/                           one module per area above
typings/                                     stubs only if a dependency lacks types
```

The code lives under `noticewise.data` because 2B builds the dataset. `noticewise.vision` is
for the Step 3 models that read it.

## Dependencies

- **New optional extra `vision`**, pinned exactly:
  - `opencv-python-headless==4.14.0.94`: ArUco, QR, homography, inpainting; ships type
    stubs;
  - `pillow==13.0.0`;
  - `pillow-heif==1.9.0`;
  - `segno==1.6.6`: a pure-Python QR *encoder*, so we draw the exact module matrix;
  - `pytesseract==0.3.13`.
- Decoding uses OpenCV, so there is no `zbar` system dependency. Print mode needs both the
  `data` and `vision` extras; `make install` already syncs all extras.
- **Tesseract** (system):
  - macOS: `brew install tesseract` (5.5.5; not installed here yet);
  - CI: `apt-get install tesseract-ocr tesseract-ocr-eng`.

  Ingest records the Tesseract version in its manifest. A missing binary disables the OCR
  check with a clear message; it is not a crash.
- **mypy `--strict` stays as it is.** Libraries without types get minimal local stubs, as
  with WeasyPrint and fontTools.

## Tests (no real photos needed)

- **Simulated distortions:**
  - render printset sheets, warp each with a known random homography, and add blur, noise,
    a brightness change, a JPEG round-trip and a partial crop; ingest;
  - every in-frame mapped box corner must be within 3 px of the true corner;
  - report the error distribution (median / p95 / max).
- **Lone page 2:** a photo of page 2 of a 2-page notice links to that notice, page 1
  (0-based).
- **QR:** the payload round-trips; a corrupted checksum is rejected with "QR checksum
  mismatch"; an unknown printset is rejected.
- **Metadata:** feed a JPEG, a PNG and a HEIC carrying EXIF (with GPS and orientation), XMP
  and ICC. The curated JPEG and overlay contain none of it; the bytes are scanned for the
  `Exif`, `GPS`, `http://ns.adobe.com/xap`, `ICC_PROFILE` and `eXIf` markers. Orientation
  is applied first, and the image dimensions confirm it.
- **Too few markers:** with all but 2 markers covered, the photo is rejected with a reason;
  no exception, no record with boxes.
- **Fold:** halves warped differently are flagged non-planar; a flat warp isn't.
  - Report the measured non-planarity on both.
- **Inpainting:** markers and QR codes are undetectable afterwards; pixels outside the mask
  are unchanged.
- **No overlap, on all 6 layouts:**
  - every marker and QR rectangle, plus the clearance, is outside the placed content
    rectangle and inside the printable area;
  - rasterising the content-only sheet shows no non-white pixel inside those zones.
- **Determinism:**
  - the same seed gives the same printset PDF and print GT bytes;
  - the 2A output inside the printset equals a normal 2A run;
  - the 2A golden test still passes untouched;
  - ingesting twice gives identical output.
- **CLI:** `printset` prints its output path; `ingest-photos` on an empty raw folder exits
  cleanly; a missing extra or a missing Tesseract gives a clear message.
- **Gate:** `make check` stays green, with no loosened gates.

## Demo (when done)

1. Generate a 2-notice printset.
2. Simulate 3 photos: a mild tilt, a strong perspective, and a fold.
3. Ingest them.
4. Show the overlays, each photo's quality metrics, and the box-error numbers from the
   known truth.

## Open questions (each with my recommendation)

1. **Make room for markers by scaling content to 90 %?** *Recommend yes.* The alternatives
   are tiny markers in the existing 0.2 in printable band (fragile), or larger CSS margins
   in print mode, which reflow the layouts and can break page counts. Scaling keeps the 2A
   geometry exactly, at the cost of 10 % smaller print.
2. **Markers:** *recommend* 8 × `DICT_4X4_50`, 0.40 in, IDs = positions. A 10-marker
   variant (left/right markers at ⅓ and ⅔ height) would help piecewise mapping of tri-folds.
   It's worth adding only if fold photos turn out to need it.
3. **QR codes per page:** *recommend 2* (top and bottom margins), so partially cropped
   photos still identify the page.
4. **QR payload includes the printset id:** *recommend yes.* Without it, two printsets
   built from the same seed but different configs share notice ids, and a photo could be
   linked to the wrong ground truth.
5. **Folded pages:** *recommend* one global homography in v1, with the non-planarity flag
   sending the photo to review. Piecewise mapping (a homography per panel) can come later,
   once real fold photos show how far off the global mapping is.
6. **Curated image format:** *recommend* JPEG quality 95 at 4:4:4, converted to sRGB, all
   metadata stripped. About 4 MB per 12 MP photo, about 0.8 GB for 200. Lossless PNG would
   be about 4 GB.
7. **Gate thresholds:** *recommend* starting with the values above, then calibrating on
   your first real batch of about 20 photos and recording the final values with the
   evidence. Synthetic photos alone will set them too loose or too tight.
8. **Review report format:** *recommend Markdown* (`review.md`, with overlay thumbnails and
   links). It renders in VS Code's preview and diffs cleanly; HTML would add nothing we
   need.
9. **OCR check scope:** *recommend* every single-line field, with both raw and normalised
   CER, Tesseract English only. Wrapped fields are checked line by line.
10. **Ingest owns `data/photos/curated/`:** *recommend yes.* It rebuilds the whole folder,
    so the output exactly reflects `raw/`, but it only replaces a folder it created itself
    (one with `ingest_manifest.json`).
11. **Simulated photos:** *recommend* keeping them in `data/photos/simulated/`, never mixed
    with real photos, and ingesting them into their own curated folder for the demo.
12. **OpenCV version:** *recommend 4.14.0.94* (mature) over 5.1.0.95, which came out two
    weeks ago as a new major version. Both include ArUco, QR, homography and inpainting.

## Implementation notes

How the build differs from the plan, and the measured results.

- **QR payload.** The payload became upper-case alphanumeric,
  `NW1:<PRINTSET>:<NOTICE>:<page>/<pages>:<CHECK>`. QR alphanumeric mode fits it in
  **version 2** (25 modules), so each module prints about 14 % larger in the same 0.55 in.
- **QR decoding.** It tries the rectified code at two sizes, each as-is, sharpened,
  adaptively thresholded and Otsu-thresholded.
  - Measured on simulated photos at about 245 px/in: identity decodes in 6/6 photos up to
    Gaussian blur σ = 2.6 px, 2/6 at σ = 3.0 and 0/6 at σ = 3.5.
  - Reading the notice id from the footer with OCR was considered as a fallback and
    rejected: one misread digit can produce another *valid* notice id, which would attach
    the wrong ground truth.
- **Default printset folder.** It is `data/printsets/printset-s<seed>-n<n>`, without the id.
  The id is printed on every sheet and in the manifest.
- **Sheet assignment.** It interleaves layouts *proportionally*. Plain round-robin used up
  the one-page layout early, so some conditions never got a layout B sheet.
- **Small printsets.** Destructive conditions may take at most half the sheets. Below one
  sheet each, the checklist asks for a second printed copy.
- **Typed adapters:**
  - PyMuPDF drawing calls go through `noticewise.data.pdfops`;
  - `cv2.findHomography` goes through a helper typed to return `None` on degenerate input,
    as it really does;
  - pytesseract and fontTools have minimal stubs in `typings/`.
- **mypy found a real bug.** A stale variable in the QR identity check would have raised
  `NameError` at runtime. It is fixed.
- **Measured on 152 simulated photos** (all 11 sheets of a 6-notice printset):

  | Set | Corners | Median | p95 | p99 | Max |
  |---|---|---|---|---|---|
  | 8 distortion types | 6,728 | 0.05 px | 0.09 px | 0.14 px | 0.28 px |
  | 4 rotations (0, 90, 180, 270°) | 3,504 | 0.05 px | 0.09 px | 0.11 px | 0.12 px |

  - The distortion types were mild, strong perspective, blurry, noisy and dark, low JPEG
    quality, partial crop, patterned background, and small in frame.
  - No photo got the wrong notice or page.
  - Reprojection RMSE: 0.24 px median, 0.65 px max.
  - Non-planarity: 10 flat photos ≤ 0.3 px (0 flagged); 10 trifolds ≥ 48.5 px (10
    flagged).
  - Partial crops went to review through the fields-in-frame gate, as designed.
- **The blur gate is not calibrated.** The starting threshold (40) is far below anything
  measured: σ = 2.2 blur scored 217–395, sharp photos 2,100+. It will be set on the real
  calibration subset.
- **OCR median versus per-field CER.** On a simulated fold, the photo's *median* CER stays
  low (0.03), because the global homography fits the panel holding most fields. The
  *per-field* CER exposes the misplaced boxes, and the non-planarity flag is what routes
  the photo to review.
