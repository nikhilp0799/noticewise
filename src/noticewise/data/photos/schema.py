"""Ground truth for printed sheets and for photos of them.

Coordinates:
- *notice points*: the 2A ``Notice`` boxes (PDF points on the 2A page);
- *sheet points*: the printed Letter sheet, ``x' = scale * x + tx`` (``Placement``);
- *photo pixels*: the curated photo, after orientation was applied.

``PhotoRecord.homography`` maps sheet points to photo pixels.
"""

from __future__ import annotations

from typing import Final, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from noticewise.data.schema import Notice

Point = tuple[float, float]
Quad = tuple[Point, Point, Point, Point]
Box = tuple[float, float, float, float]
Panel = Literal["top", "middle", "bottom"]
Status = Literal["accepted", "needs_review", "rejected"]
Split = Literal["calibration", "evaluation"]
InFrame = Literal["full", "partial", "none"]
HOMOGRAPHY_ROWS: Final = 3


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Placement(_Frozen):
    """Notice points -> sheet points."""

    scale: float = Field(gt=0)
    tx: float
    ty: float

    def apply(self, x: float, y: float) -> Point:
        return (self.scale * x + self.tx, self.scale * y + self.ty)


class MarkerGeometry(_Frozen):
    id: int = Field(ge=0)
    name: str
    panel: Panel
    corners_pt: Quad  # ArUco order: top-left, top-right, bottom-right, bottom-left


class QrGeometry(_Frozen):
    slot: Literal["top", "bottom"]
    rect_pt: Box
    payload: str


class Sheet(_Frozen):
    page: int = Field(ge=0)  # page index within the notice
    sheet: int = Field(ge=1)  # 1-based position in printset.pdf
    content_box_pt: Box
    markers: tuple[MarkerGeometry, ...] = Field(min_length=4)
    qr: tuple[QrGeometry, ...] = Field(min_length=1)
    footer_rect_pt: Box


class PrintNotice(_Frozen):
    """One notice as printed: the unchanged 2A notice, its placement and its sheets."""

    printset_id: str = Field(pattern=r"^[0-9a-f]{8}$")
    layout: str
    notice: Notice
    placement: Placement
    sheets: tuple[Sheet, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _one_sheet_per_page(self) -> Self:
        if [s.page for s in self.sheets] != list(range(self.notice.page_count)):
            raise ValueError("a print notice needs exactly one sheet per notice page")
        return self


# ------------------------------------------------------------------------- photos


class ImageInfo(_Frozen):
    path: str
    width: int = Field(ge=1)
    height: int = Field(ge=1)


class OcrResult(_Frozen):
    text: str
    cer: float = Field(ge=0)
    cer_normalized: float = Field(ge=0)


class MappedField(_Frozen):
    path: str  # e.g. "fields.dates[1]" or "recipient.name"
    role: str
    text: str
    occurrence: int = Field(ge=0)
    line: int = Field(ge=0)
    quad_px: Quad
    bbox_px: Box
    in_frame: InFrame
    visible_fraction: float = Field(ge=0, le=1)
    ocr: OcrResult | None = None


class MarkerObservation(_Frozen):
    id: int = Field(ge=0)
    name: str
    panel: Panel
    detected: bool
    polygon_px: Quad  # detected corners, or the projection when not detected
    # Leave-one-marker-out error (sheet points): how far this marker lands from where the
    # other markers predict it. None when the marker was not detected or too few were.
    holdout_error_pt: float | None = Field(default=None, ge=0)


class QrObservation(_Frozen):
    slot: Literal["top", "bottom"]
    decoded: bool
    polygon_px: Quad


class Quality(_Frozen):
    markers_found: int = Field(ge=0)
    markers_expected: int = Field(ge=1)
    hull_coverage: float = Field(ge=0)
    reprojection_rmse_px: float | None = None  # RANSAC inliers only (bounded by the threshold)
    reprojection_rmse_all_px: float | None = None  # every marker corner, outliers included
    inlier_ratio: float | None = None
    # Box accuracy: leave-one-marker-out error over the detected markers (see detect.py).
    holdout_median_pt: float | None = None
    holdout_max_pt: float | None = None
    holdout_median_px: float | None = None
    holdout_max_px: float | None = None
    blur_laplacian_var: float | None = None
    non_planar: bool | None = None
    non_planarity_px: float | None = None
    ocr_median_cer: float | None = None
    ocr_median_cer_normalized: float | None = None
    fields_in_frame_fraction: float | None = None


class PhotoRecord(_Frozen):
    photo_id: str = Field(pattern=r"^ph_[0-9a-f]{12}$")
    raw_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_file: str
    condition: str
    split: Split
    status: Status
    reasons: tuple[str, ...] = ()
    printset_id: str | None = None
    notice_id: str | None = None
    page: int | None = Field(default=None, ge=0)
    page_count: int | None = Field(default=None, ge=1)
    image: ImageInfo | None = None
    overlay_path: str | None = None
    homography: tuple[tuple[float, float, float], ...] | None = None
    markers: tuple[MarkerObservation, ...] = ()
    qr: tuple[QrObservation, ...] = ()
    footer_px: Quad | None = None
    fields: tuple[MappedField, ...] = ()
    quality: Quality

    @model_validator(mode="after")
    def _status_consistent(self) -> Self:
        if self.status == "rejected":
            if not self.reasons:
                raise ValueError("a rejected photo needs at least one reason")
            if self.fields:
                raise ValueError("a rejected photo has no mapped fields")
            return self
        if self.homography is None or len(self.homography) != HOMOGRAPHY_ROWS:
            raise ValueError("an accepted or needs-review photo needs a 3x3 homography")
        if None in (self.printset_id, self.notice_id, self.page, self.page_count, self.image):
            raise ValueError("an accepted or needs-review photo needs its identity and image")
        if self.status == "needs_review" and not self.reasons:
            raise ValueError("a needs-review photo needs at least one reason")
        return self


# ------------------------------------------------------------------------- audit


class FieldAudit(_Frozen):
    """True error of one mapped field box, from aligning the photo with the exact render.

    ``dx_pt``/``dy_pt``: where the printed text actually sits relative to its box, in sheet
    points (positive = right/down). ``iou``: overlap of the box with the box moved there.
    """

    photo_id: str = Field(pattern=r"^ph_[0-9a-f]{12}$")
    path: str
    role: str
    occurrence: int = Field(ge=0)
    line: int = Field(ge=0)
    dx_pt: float
    dy_pt: float
    error_pt: float = Field(ge=0)
    error_px: float = Field(ge=0)
    iou: float = Field(ge=0, le=1)
    response: float  # phase-correlation peak; low values are not trusted


class PhotoAudit(_Frozen):
    photo_id: str = Field(pattern=r"^ph_[0-9a-f]{12}$")
    source_file: str
    condition: str
    split: Split
    status: Status
    fields_measured: int = Field(ge=0)
    fields_unmeasured: int = Field(ge=0)
    error_median_pt: float | None = None
    error_max_pt: float | None = None
    error_median_px: float | None = None
    error_max_px: float | None = None
    iou_median: float | None = None
    iou_min: float | None = None
    holdout_median_pt: float | None = None  # ingest's gate metric, for comparison
