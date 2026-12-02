# Data notes

What the dataset's ground truth can and cannot be trusted for, with measured numbers.
Template and font sources, and the tagline-translation limitation, are in
[data/templates/SOURCES.md](../data/templates/SOURCES.md).

## Synthetic notices (Step 2A)

- Field boxes come from the PDF text layer, so they are exact on the rendered page.
- Across machines, boxes agree with the golden file within 0.5 pt (tested on macOS and
  the Ubuntu CI runner).

## Photos of printed notices (Step 2B)

### How accurate the boxes are

Each photo's field boxes are mapped from the print ground truth through one homography
fitted to 14 margin markers. That is exact for a flat sheet, and real paper is not
flat.

| Photos | Box error, median | Box error, worst field | IoU median | IoU min |
|---|---|---|---|---|
| Simulated, flat (error from the known geometry, 152 photos; IoU from the audit's noise check) | 0.05 px | 0.28 px | 0.995 | 0.983 |
| Real pilot, 28 photos, 555 fields | **1.1 pt** (4.5 px) | **3.3 pt** (12.7 px) | 0.863 | 0.537 |

- Measured on 2026-12-01 with `noticewise data audit-photos`, which aligns every field of
  the photo with the exact render of the printed page. The audit's own noise, measured on
  simulated photos, is 0.09 px median and 0.73 px max.
- 1 pt is 1/72 in (0.35 mm). On a 12 MP phone photo of a full page, 1 pt is about 4 px.
- **Every box sits on its own text line.** Lines are 11–14 pt apart. In the worst cases the
  bottom 20–30 % of the glyphs fall outside the box.
- **Cause:** the pilot sheets were photographed on top of the printed stack, and their
  edges and corners lifted towards the camera. The text appears pulled towards the page
  centre relative to the markers. The capture protocol now has each sheet lie directly on
  the table; re-measure after the full shoot.

### How to use the boxes

- **Score box predictions at IoU ≥ 0.5.** Every real field passes at 0.5; 83 % pass 0.75
  and 36 % pass 0.9. A stricter bar would count ground-truth error as model error.
- Each photo record carries `quality.holdout_median_pt`, the median held-out marker error.
  Photos above 1.79 pt go to `needs_review`; it flags broken geometry such as folds, and
  does not rank flat photos by their true box error.
- For the true error of each box, run the audit; its per-field results are in
  `data/photos/audit/audit_fields.jsonl`.
- Exclude the calibration photos (`split: calibration`) from every evaluation. Their ids
  are in `configs/photos.yaml`.

### Recorded where

- `configs/photos.yaml` → `ground_truth_accuracy`, copied into every
  `ingest_manifest.json` and stated at the top of every `review.md`.
- [docs/plans/step2b_photo_capture.md](plans/step2b_photo_capture.md), section *Pilot on
  real paper*, has the full measurements and how the gates were calibrated.
