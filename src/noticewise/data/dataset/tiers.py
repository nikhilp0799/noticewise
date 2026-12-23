"""Label-quality tiers of real photos: which labels of a photo can be trusted.

The QR code on every sheet names the notice and page, so every *answer* on a photographed
page is known even when its *boxes* are not. A photo gets one tier:

- ``full``: accepted by the 2B gates. Scored on values and boxes.
- ``value_only``: held in ``needs_review`` only for geometry (curl, fold, alignment), with
  a QR code read. Scored on answers only; box IoU (and every other measure that trusts
  the mapped geometry) is left out.
- ``rejected``: no QR code read or the sheet could not be placed, so the notice is unknown.
  Excluded.
- ``held``: in ``needs_review`` for anything else (blur), or with box error that could move
  a field across the edge of the frame, so whether a field is visible at all cannot be
  trusted. Excluded until someone reviews it.

Geometry reasons are the 2B gate reasons about where boxes sit: box accuracy unknown or
too low, a sheet that is not flat, the OCR check (which reads *inside* the mapped boxes, so
a box off the text reads the wrong pixels), and fields cut off by the frame. A blurry photo
is not a geometry problem, so it stays held.

Answerability (``cut_off``, ``out_of_frame``) is judged from the boxes. When the boxes may
be off, a value-only photo must therefore have every field fully in frame, clear of the
edge by more than the photo's largest measured box error (the 2B audit). A photo whose box
error was never measured stays held.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final, Literal

from noticewise.data.photos.schema import PhotoRecord

Tier = Literal["full", "value_only", "rejected", "held"]
LabelTier = Literal["full", "value_only"]  # the tiers that can become dataset items
ReasonKind = Literal["box_error", "reading", "framing", "other"]

# Opening words of each reason that the 2B gate (data/photos/ingest.py, ``_gate``) writes.
# tests/data/dataset/test_tiers.py triggers every gate and checks each is classified.
REASON_KINDS: Final[tuple[tuple[str, ReasonKind], ...]] = (
    ("box accuracy cannot be checked", "box_error"),
    ("boxes may be off", "box_error"),
    ("sheet is not flat", "box_error"),
    ("OCR disagrees with ground truth", "reading"),
    ("only ", "framing"),  # "only 62% of fields are fully in frame"
)
GEOMETRY: Final = frozenset({"box_error", "reading", "framing"})


@dataclass(frozen=True)
class TierDecision:
    tier: Tier
    why: str


def reason_kind(reason: str) -> ReasonKind:
    for prefix, kind in REASON_KINDS:
        if reason.startswith(prefix):
            if kind == "framing" and "fields are fully in frame" not in reason:
                continue
            return kind
    return "other"


def frame_margin_px(record: PhotoRecord) -> float | None:
    """Smallest distance from any field box to the edge of the photo; None when a field
    is not fully in frame or the photo has no fields."""
    if record.image is None or not record.fields:
        return None
    if any(f.in_frame != "full" for f in record.fields):
        return None
    w, h = record.image.width, record.image.height
    return min(min(b[0], b[1], w - b[2], h - b[3]) for b in (f.bbox_px for f in record.fields))


def label_tier(record: PhotoRecord, audit_max_error_px: float | None) -> TierDecision:
    """The tier of one ingested photo. ``audit_max_error_px``: the largest box error the 2B
    audit measured on this photo (None when it measured none)."""
    if record.status == "rejected" or record.notice_id is None:
        return TierDecision("rejected", "no notice identity: " + "; ".join(record.reasons))
    if record.status == "accepted":
        return TierDecision("full", "accepted")
    kinds = {reason_kind(r) for r in record.reasons}
    other = [r for r in record.reasons if reason_kind(r) not in GEOMETRY]
    if other:
        return TierDecision("held", "not a geometry problem: " + "; ".join(other))
    if "box_error" in kinds:
        if audit_max_error_px is None:
            return TierDecision("held", "box error was never measured (2B audit)")
        margin = frame_margin_px(record)
        if margin is None:
            return TierDecision("held", "a field is not fully in frame and its box may be off")
        if margin <= audit_max_error_px:
            return TierDecision(
                "held",
                f"a field is {margin:.0f} px from the frame edge, within the measured box "
                f"error of {audit_max_error_px:.0f} px",
            )
    return TierDecision("value_only", "geometry only: " + "; ".join(record.reasons))


def max_errors(errors: Iterable[tuple[str, float]]) -> dict[str, float]:
    """Largest measured box error per photo from (photo_id, error_px) pairs."""
    out: dict[str, float] = {}
    for photo_id, error in errors:
        out[photo_id] = max(error, out.get(photo_id, 0.0))
    return out
