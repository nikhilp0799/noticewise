"""Records of the Step 2C dataset: items (one image of one page) and questions about them.

Every model is frozen and rejects unknown keys. Pixel coordinates are in the item's own
image, origin top-left; points are 2A page points.
"""

from __future__ import annotations

from typing import Any, Final, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from noticewise.evals.answers import Kind

# "simulated" items are evaluation-only photo simulations of val and test pages (Step 3,
# data/eval/simulated); they never enter the 2C dataset and no model trains on them.
Source = Literal["clean", "augmented", "real_photo", "simulated"]
SplitName = Literal["train", "val", "test", "test_unseen_layout", "calibration"]
EVAL_SPLITS: Final = ("val", "test", "test_unseen_layout")
Rule = Literal["held_out_layout", "hash", "calibration_photo"]
ImageVariant = Literal["original", "inpainted"]
InFrame = Literal["full", "partial", "none"]
BoxTolerance = Literal["exact", "real_paper"]
UnanswerableReason = Literal["other_page", "ssn_masked", "not_printed", "out_of_frame", "cut_off"]
# Which labels of a real photo can be trusted (data/dataset/tiers.py): "full" scores values
# and boxes, "value_only" scores answers only. Never pooled in results.
LabelTier = Literal["full", "value_only"]
Point = tuple[float, float]
Box = tuple[float, float, float, float]

ITEM_ID_RE: Final = (
    r"^(clean-s\d+-\d{6}-p\d+|aug-s\d+-\d{6}-p\d+-v\d+|sim-s\d+-\d{6}-p\d+|photo-ph_[0-9a-f]{12})$"
)
MIN_POLYGON_POINTS: Final = 4


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ImageRef(_Frozen):
    path: str  # relative to the project root when inside it
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ItemField(_Frozen):
    """One printed line of one occurrence of a ground-truth field, as seen in the image."""

    path: str  # into the 2A Notice, e.g. "fields.dates[1]"
    role: str
    text: str
    occurrence: int = Field(ge=0)
    line: int = Field(ge=0)
    polygon_px: tuple[Point, ...] = Field(min_length=MIN_POLYGON_POINTS)
    bbox_px: Box
    in_frame: InFrame
    visible_fraction: float = Field(ge=0, le=1)
    # Real photos only: the audit's measured error of this box, and the ingest OCR check.
    audit_error_pt: float | None = None
    audit_iou: float | None = None
    ocr_cer_normalized: float | None = None


class Augmentation(_Frozen):
    recipe: str
    seed: int = Field(ge=0)
    params: dict[str, float | int]
    quarter_turns: int = Field(ge=0, le=3)
    panel_bounds_pt: tuple[float, ...]
    homographies: tuple[tuple[tuple[float, float, float], ...], ...]  # per panel, pt -> px


class Item(_Frozen):
    item_id: str = Field(pattern=ITEM_ID_RE)
    notice_id: str
    page: int = Field(ge=0)
    page_count: int = Field(ge=1)
    notice_type: str
    layout: str
    split: SplitName
    rule: Rule
    hash_u: float | None = Field(default=None, ge=0, lt=1)
    source: Source
    condition: str  # "clean", the augmentation recipe, or the capture condition
    images: dict[ImageVariant, ImageRef]
    default_image: ImageVariant
    box_tolerance: BoxTolerance
    photo_id: str | None = None
    ingest_split: Literal["calibration", "evaluation"] | None = None
    status: Literal["accepted", "needs_review"] | None = None
    label_tier: LabelTier | None = None
    augmentation: Augmentation | None = None
    fields: tuple[ItemField, ...]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.default_image not in self.images:
            raise ValueError(f"default image {self.default_image!r} is missing")
        if self.page >= self.page_count:
            raise ValueError("page is outside the notice")
        if self.source == "augmented" and (self.split != "train" or self.augmentation is None):
            raise ValueError("augmented items belong to train only and record their augmentation")
        if self.source == "simulated" and (
            self.split not in EVAL_SPLITS or self.augmentation is None
        ):
            raise ValueError(
                "simulated items belong to val and test only and record their simulation"
            )
        if self.source not in ("augmented", "simulated") and self.augmentation is not None:
            raise ValueError("only augmented and simulated items carry an augmentation")
        if self.source == "real_photo":
            if self.photo_id is None or set(self.images) != {"original", "inpainted"}:
                raise ValueError("real photos keep both the original and the inpainted image")
            if self.box_tolerance != "real_paper":
                raise ValueError("real-photo boxes carry the real-paper tolerance")
            if (self.status, self.label_tier) not in (
                ("accepted", "full"),
                ("needs_review", "value_only"),
            ):
                raise ValueError(
                    "a real photo is full (accepted) or value_only (needs_review), "
                    f"not {self.label_tier} with status {self.status}"
                )
        elif self.label_tier is not None:
            raise ValueError("only real photos have a label tier")
        if self.source != "real_photo" and (
            self.photo_id is not None or self.box_tolerance != "exact"
        ):
            raise ValueError("clean and augmented items have exact boxes and no photo id")
        if (self.split == "calibration") != (self.rule == "calibration_photo"):
            raise ValueError("the calibration split comes only from the calibration-photo rule")
        if self.rule == "calibration_photo" and self.source != "real_photo":
            raise ValueError("only real photos can be calibration photos")
        return self

    @property
    def image(self) -> ImageRef:
        return self.images[self.default_image]


class Evidence(_Frozen):
    path: str
    role: str
    text: str
    occurrence: int = Field(ge=0)
    line: int = Field(ge=0)
    polygon_px: tuple[Point, ...]
    bbox_px: Box
    in_frame: InFrame
    visible_fraction: float = Field(ge=0, le=1)


class Question(_Frozen):
    question_id: str = Field(pattern=r"^q_[0-9a-f]{12}$")
    item_id: str
    notice_id: str
    split: SplitName
    source: Source
    condition: str
    layout: str
    # The image this question is evaluated on by default, and every available variant, so
    # Step 3 can report results with and without the fiducials inpainted.
    image_variant: ImageVariant
    image_path: str
    images: dict[ImageVariant, str]
    type: str
    kind: Kind
    params: dict[str, str | int] = Field(default_factory=dict)
    question: str
    answerable: bool
    unanswerable_reason: UnanswerableReason | None = None
    answer: Any = None
    answer_text: tuple[str, ...] = ()
    evidence: tuple[Evidence, ...] = ()
    distractors: tuple[Evidence, ...] = ()
    # Unanswerable questions keep the true value and where it is printed, so a model that
    # "answers" from memory instead of from the image can be detected.
    withheld_answer: Any = None
    withheld_pages: tuple[int, ...] = ()
    box_tolerance: BoxTolerance
    # Real photos only. A value_only question is scored on its answer; its evidence boxes
    # are where the unaligned mapping put them and are never scored.
    label_tier: LabelTier | None = None

    @model_validator(mode="after")
    def _answer_matches(self) -> Self:
        if (self.label_tier is None) != (self.source != "real_photo"):
            raise ValueError("real-photo questions, and only they, carry a label tier")
        if self.answerable:
            if self.answer is None or not self.evidence or self.unanswerable_reason is not None:
                raise ValueError("an answerable question needs an answer and evidence")
            if self.withheld_answer is not None:
                raise ValueError("an answerable question withholds nothing")
        elif self.answer is not None or self.evidence or self.unanswerable_reason is None:
            raise ValueError("an unanswerable question has a reason and no answer or evidence")
        if self.image_variant not in self.images or self.images[self.image_variant] != (
            self.image_path
        ):
            raise ValueError("image_path must be the default variant's path")
        return self
