"""``configs/photos.yaml``: print layout of fiducials, capture conditions, ingest gates.

The fiducial layout is validated geometrically: every marker, QR code and the footer must
sit inside the printable area and outside the (scaled) notice content box, must not
overlap each other, and must stay clear of the trifold creases; every trifold panel must
hold at least ``min_markers_per_panel`` markers whose centres are not collinear, so a
per-panel homography is possible without reprinting.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from noticewise.config import (
    ROOT_CONTEXT_KEY,
    ConfigError,
    find_project_root,
    read_yaml_mapping,
)
from noticewise.config import (
    resolve_against_root as _resolve,
)
from noticewise.data.schema import SLUG_RE

PAGE_WIDTH_IN: Final = 8.5
PAGE_HEIGHT_IN: Final = 11.0
POINTS_PER_IN: Final = 72.0
DEFAULT_PHOTOS_CONFIG: Final = Path("configs") / "photos.yaml"
PANEL_NAMES: Final = ("top", "middle", "bottom")
COLLINEAR_EPS_IN2: Final = 1e-3

Rect = tuple[float, float, float, float]  # x0, y0, x1, y1


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _rects_overlap(a: Rect, b: Rect) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _inside(inner: Rect, outer: Rect) -> bool:
    return (
        inner[0] >= outer[0]
        and inner[1] >= outer[1]
        and inner[2] <= outer[2]
        and inner[3] <= outer[3]
    )


def _expand(r: Rect, by: float) -> Rect:
    return (r[0] - by, r[1] - by, r[2] + by, r[3] + by)


def _square(cx: float, cy: float, size: float) -> Rect:
    half = size / 2
    return (cx - half, cy - half, cx + half, cy + half)


def non_collinear(points: list[tuple[float, float]]) -> bool:
    """True if some three of the points span a triangle of non-zero area."""
    for i, a in enumerate(points):
        for j in range(i + 1, len(points)):
            for k in range(j + 1, len(points)):
                b, c = points[j], points[k]
                area2 = abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1]))
                if area2 > COLLINEAR_EPS_IN2:
                    return True
    return False


class MarkerSpec(_Frozen):
    id: int = Field(ge=0)
    name: str = Field(pattern=SLUG_RE)
    x: float  # centre, inches
    y: float


class QrSlot(_Frozen):
    slot: Literal["top", "bottom"]
    x: float
    y: float


class FooterSpec(_Frozen):
    x: float
    y: float
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    font_size_pt: float = Field(gt=0)

    @property
    def rect(self) -> Rect:
        return (self.x, self.y, self.x + self.width, self.y + self.height)


class PrintsetSettings(_Frozen):
    default_n: int = Field(ge=1)
    content_scale: float = Field(gt=0.5, le=1)
    min_notice_margin_in: float = Field(ge=0)
    printable_inset_in: float = Field(ge=0)
    content_clearance_in: float = Field(ge=0)
    dictionary: Literal["DICT_4X4_50"]
    marker_size_in: float = Field(gt=0)
    markers: tuple[MarkerSpec, ...] = Field(min_length=4)
    trifold_creases: tuple[float, ...]
    crease_clearance_in: float = Field(ge=0)
    min_markers_per_panel: int = Field(ge=4)
    qr_size_in: float = Field(gt=0)
    qr_slots: tuple[QrSlot, ...] = Field(min_length=1)
    footer: FooterSpec

    # ---------------------------------------------------------------- geometry (inches)
    @property
    def content_offset_in(self) -> tuple[float, float]:
        """Top-left of the placed (scaled, centred) 2A page."""
        return (
            PAGE_WIDTH_IN * (1 - self.content_scale) / 2,
            PAGE_HEIGHT_IN * (1 - self.content_scale) / 2,
        )

    @property
    def content_box_in(self) -> Rect:
        """Where notice content can appear: the placed page minus its smallest margin."""
        ox, oy = self.content_offset_in
        m = self.min_notice_margin_in * self.content_scale
        return (
            ox + m,
            oy + m,
            PAGE_WIDTH_IN - ox - m,
            PAGE_HEIGHT_IN - oy - m,
        )

    def marker_rect_in(self, marker: MarkerSpec) -> Rect:
        return _square(marker.x, marker.y, self.marker_size_in)

    def qr_rect_in(self, slot: QrSlot) -> Rect:
        return _square(slot.x, slot.y, self.qr_size_in)

    def panel_of(self, y_in: float) -> str:
        crease_ys = [f * PAGE_HEIGHT_IN for f in self.trifold_creases]
        return PANEL_NAMES[sum(y_in > c for c in crease_ys)]

    @model_validator(mode="after")
    def _layout_is_sound(self) -> Self:
        ids = [m.id for m in self.markers]
        if sorted(ids) != list(range(len(ids))):
            raise ValueError(f"marker ids must be 0..{len(ids) - 1}, got {ids}")
        if len(self.trifold_creases) != len(PANEL_NAMES) - 1:
            raise ValueError("trifold_creases needs two fractions")
        page = (0.0, 0.0, PAGE_WIDTH_IN, PAGE_HEIGHT_IN)
        printable = _expand(page, -self.printable_inset_in)
        keepout = _expand(self.content_box_in, self.content_clearance_in)
        crease_ys = [f * PAGE_HEIGHT_IN for f in self.trifold_creases]
        items: list[tuple[str, Rect]] = [
            (f"marker {m.id}", self.marker_rect_in(m)) for m in self.markers
        ]
        items += [(f"qr {s.slot}", self.qr_rect_in(s)) for s in self.qr_slots]
        items.append(("footer", self.footer.rect))
        for name, rect in items:
            if not _inside(rect, printable):
                raise ValueError(f"{name} is outside the printable area")
            if _rects_overlap(rect, keepout):
                raise ValueError(
                    f"{name} is within {self.content_clearance_in} in of notice content"
                )
        for i, (name_a, a) in enumerate(items):
            for name_b, b in items[i + 1 :]:
                if _rects_overlap(a, b):
                    raise ValueError(f"{name_a} overlaps {name_b}")
        for m in self.markers:
            r = self.marker_rect_in(m)
            for c in crease_ys:
                if r[1] - self.crease_clearance_in < c < r[3] + self.crease_clearance_in:
                    raise ValueError(f"marker {m.id} is too close to the crease at {c:.2f} in")
        for panel in PANEL_NAMES:
            centres = [(m.x, m.y) for m in self.markers if self.panel_of(m.y) == panel]
            if len(centres) < self.min_markers_per_panel or not non_collinear(centres):
                raise ValueError(
                    f"trifold panel {panel!r} has {len(centres)} marker(s); needs "
                    f">= {self.min_markers_per_panel} that are not collinear"
                )
        return self


class Condition(_Frozen):
    name: str = Field(pattern=SLUG_RE)
    photos: int = Field(ge=1)
    destructive: StrictBool = False
    photos_per_sheet: int = Field(default=1, ge=1)


class CaptureSettings(_Frozen):
    conditions: tuple[Condition, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _destructive_last(self) -> Self:
        flags = [c.destructive for c in self.conditions]
        if flags != sorted(flags):
            raise ValueError("destructive conditions (folds, crumpling) must come last")
        names = [c.name for c in self.conditions]
        if len(set(names)) != len(names):
            raise ValueError("condition names must be unique")
        return self

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(c.name for c in self.conditions)


class IngestSettings(_Frozen):
    ransac_threshold_px: float = Field(gt=0)
    min_markers: int = Field(ge=3)
    min_hull_coverage: float = Field(gt=0, le=1)
    qr_rectify_px: int = Field(ge=100)
    qr_padding: float = Field(ge=0, le=1)
    max_holdout_median_pt: float = Field(gt=0)
    min_blur_laplacian_var: float = Field(ge=0)
    blur_px_per_in: int = Field(ge=20)
    non_planarity_fraction: float = Field(gt=0, lt=1)
    non_planarity_min_px: float = Field(ge=0)
    max_median_ocr_cer: float = Field(gt=0)
    min_fields_in_frame: float = Field(ge=0, le=1)
    jpeg_quality: int = Field(ge=50, le=100)
    overlay_long_side_px: int = Field(ge=200)
    fiducial_mask_padding_in: float = Field(ge=0)


class OcrSettings(_Frozen):
    enabled: StrictBool
    language: str = Field(pattern=r"^[a-z_]+$")
    psm: int = Field(ge=0, le=13)
    px_per_in: int = Field(ge=72)
    padding_pt: float = Field(ge=0)
    white_border_px: int = Field(ge=0)
    clear_edge_ink: StrictBool


class CalibrationSettings(_Frozen):
    photo_ids: tuple[str, ...] = ()
    per_condition_proposal: int = Field(ge=1)
    thresholds_calibrated: StrictBool

    @field_validator("photo_ids")
    @classmethod
    def _ids(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        bad = [v for v in value if not (v.startswith("ph_") and len(v) == 15)]
        if bad:
            raise ValueError(f"calibration ids must look like ph_<12 hex>: {bad}")
        return value

    @model_validator(mode="after")
    def _calibrated_needs_ids(self) -> Self:
        if self.thresholds_calibrated and not self.photo_ids:
            raise ValueError("thresholds_calibrated needs the calibration photo_ids recorded")
        return self


class Provenance(_Frozen):
    source: Literal["own_test_photos_of_synthetic_notices"]
    note: str = Field(min_length=1)


class GroundTruthAccuracy(_Frozen):
    """Measured accuracy of photo field boxes on real paper (``data audit-photos``)."""

    real_paper_box_error_median_pt: float = Field(gt=0)
    real_paper_box_error_worst_pt: float = Field(gt=0)
    evaluation_iou: float = Field(gt=0, le=1)
    measured_on: str = Field(min_length=1)
    note: str = Field(min_length=1)


class PhotosConfig(_Frozen):
    printsets_dir: Path
    raw_dir: Path
    curated_dir: Path
    simulated_dir: Path
    audit_dir: Path
    provenance: Provenance
    ground_truth_accuracy: GroundTruthAccuracy
    printset: PrintsetSettings
    capture: CaptureSettings
    ingest: IngestSettings
    ocr: OcrSettings
    calibration: CalibrationSettings

    @field_validator(
        "printsets_dir", "raw_dir", "curated_dir", "simulated_dir", "audit_dir", mode="after"
    )
    @classmethod
    def _resolve_paths(cls, value: Path, info: ValidationInfo) -> Path:
        return _resolve(value, info)


def load_photos_config(path: Path | None = None, *, root: Path | None = None) -> PhotosConfig:
    project_root = root if root is not None else find_project_root()
    config_path = path if path is not None else project_root / DEFAULT_PHOTOS_CONFIG
    raw = read_yaml_mapping(config_path)
    try:
        return PhotosConfig.model_validate(raw, context={ROOT_CONTEXT_KEY: project_root})
    except ValidationError as exc:
        raise ConfigError(f"{config_path} is invalid:\n{exc}") from exc
