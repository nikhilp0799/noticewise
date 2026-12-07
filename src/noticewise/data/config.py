"""Configuration for synthetic notice generation (``configs/data.yaml``) and per-layout
metadata (``data/templates/<type>/<layout>/layout.yaml``).

Notice types are data, not code: adding one means a new block under ``notice_types`` plus a
template folder. Every model is frozen and forbids unknown keys.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from decimal import Decimal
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
    LanguageCode,
    find_project_root,
    read_yaml_mapping,
    resolve_against_root,
)
from noticewise.data.formats import DateFormat, PhoneFormat, SsnDisplay
from noticewise.data.schema import SLUG_RE, AmountRole

DEFAULT_DATA_CONFIG_RELPATH: Final = Path("configs") / "data.yaml"
LAYOUT_FILE: Final = "layout.yaml"
TEMPLATE_FILE: Final = "notice.html.j2"
SHARED_DIR: Final = "_shared"
FONTS_DIR: Final = "_fonts"
# Longest weekend shift applied to a deadline (Saturday → Monday).
MAX_WEEKEND_SHIFT_DAYS: Final = 2
# ZIP codes 00001-00500 are not assigned to any delivery area (00501 is the first in use).
UNASSIGNED_ZIP_MIN: Final = 1
UNASSIGNED_ZIP_MAX: Final = 500
# NANP area codes start at 200.
AREA_CODE_MIN: Final = 200
AREA_CODE_MAX: Final = 999
# The invented state has two or three area codes.
STATE_AREA_CODES_MIN: Final = 2
STATE_AREA_CODES_MAX: Final = 3
RESIDENTIAL_SUFFIXES: Final = frozenset({"St", "Ave", "Rd", "Ln", "Ct", "Dr", "Pl", "Way"})

RequiredField = Literal[
    "response_deadline",
    "notice_date",
    "case_number",
    "office_name",
    "office_phone",
    "recipient_name",
    "address_lines",
    "requested_documents",
    "page_numbers",
]


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class IntRange(_Frozen):
    min: int
    max: int

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.min > self.max:
            raise ValueError(f"min ({self.min}) must not exceed max ({self.max})")
        return self


class FractionRange(_Frozen):
    """A range of fractions strictly between 0 and 1."""

    min: Decimal = Field(gt=0, lt=1)
    max: Decimal = Field(gt=0, lt=1)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.min > self.max:
            raise ValueError(f"min ({self.min}) must not exceed max ({self.max})")
        return self


class IdFormat(_Frozen):
    """``prefix`` followed by ``digits`` random digits, e.g. WM-RN-04829173."""

    prefix: str = Field(min_length=1)
    digits: int = Field(ge=4, le=16)


class RenderSettings(_Frozen):
    dpi: int = Field(ge=72, le=600)
    anchor_tolerance_pt: float = Field(gt=0, le=20)
    cross_machine_box_tolerance_pt: float = Field(gt=0, le=5)


class DateWindow(_Frozen):
    notice_date_min: date
    notice_date_max: date

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.notice_date_min > self.notice_date_max:
            raise ValueError("notice_date_min must not be after notice_date_max")
        return self


class Jurisdiction(_Frozen):
    """An invented jurisdiction, so no generated notice points at a real agency."""

    state_name: str = Field(min_length=1)
    state_code: str = Field(pattern=r"^[A-Z]{2}$")
    agency_name: str = Field(min_length=1)
    towns: tuple[str, ...] = Field(min_length=1)
    zip_range: IntRange
    area_codes: tuple[int, ...]
    street_names: tuple[str, ...] = Field(min_length=1)
    street_suffixes: tuple[str, ...] = Field(min_length=1)
    unit_formats: tuple[str, ...] = Field(min_length=1)
    unit_probability: float = Field(ge=0, le=1)

    @field_validator("zip_range")
    @classmethod
    def _unassigned_zips(cls, value: IntRange) -> IntRange:
        if value.min < UNASSIGNED_ZIP_MIN or value.max > UNASSIGNED_ZIP_MAX:
            raise ValueError("zip_range must stay within the unassigned range 00001-00500")
        return value

    @field_validator("area_codes")
    @classmethod
    def _valid_area_codes(cls, value: tuple[int, ...]) -> tuple[int, ...]:
        bad = [code for code in value if not AREA_CODE_MIN <= code <= AREA_CODE_MAX]
        if bad:
            raise ValueError(f"area codes must be 200-999: {bad}")
        if not STATE_AREA_CODES_MIN <= len(set(value)) <= STATE_AREA_CODES_MAX:
            raise ValueError("the state must have 2 or 3 distinct area codes")
        return value

    @field_validator("street_suffixes")
    @classmethod
    def _residential(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        bad = sorted(set(value) - RESIDENTIAL_SUFFIXES)
        if bad:
            raise ValueError(
                f"street suffixes must be residential ({sorted(RESIDENTIAL_SUFFIXES)}): {bad}"
            )
        return value

    @field_validator("unit_formats")
    @classmethod
    def _unit_formats(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        bad = [f for f in value if "{n}" not in f]
        if bad:
            raise ValueError(f"unit formats need a {{n}} placeholder: {bad}")
        return value


class NameSource(_Frozen):
    """Where recipient names come from. ``lists`` sources use curated name lists, for
    cultures Faker covers badly (vi_VN returns English first names) or not at all (Haiti)."""

    kind: Literal["faker", "faker_romanized", "lists"]
    locale: str = Field(pattern=r"^[a-z]{2}_[A-Z]{2}$")
    weight: float = Field(gt=0)
    given: tuple[str, ...] = ()
    family: tuple[str, ...] = ()
    # Whole-word fixes for misspellings in the source data, e.g. Faker es_MX "Rodríquez".
    corrections: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _lists_only_for_lists(self) -> Self:
        if (self.kind == "lists") != bool(self.given and self.family):
            raise ValueError("'lists' sources need given and family names; Faker sources none")
        bad = [w for pair in self.corrections.items() for w in pair if not w or " " in w]
        if bad:
            raise ValueError(f"corrections map single non-empty words to words: {bad}")
        return self

    def correct(self, name: str) -> str:
        """Apply the whole-word corrections to a drawn name, with single spaces (Faker
        es_MX lists "Alta  Gracia" with two)."""
        return " ".join(self.corrections.get(word, word) for word in name.split())


class TaglineTranslations(_Frozen):
    """Provenance of the tagline translations, recorded in every run manifest."""

    languages: tuple[LanguageCode, ...] = Field(min_length=1)
    source: Literal["machine-written", "professional", "community"]
    reviewed_by_native_speakers: StrictBool
    note: str = Field(min_length=1)


class PremiumTier(_Frozen):
    """For incomes below ``below_income_ratio`` * the limit, the premium is
    ``percent_of_income`` % of the monthly income."""

    below_income_ratio: Decimal = Field(gt=0, le=1)
    percent_of_income: Decimal = Field(ge=0, le=100, decimal_places=2)


class ProgramYear(_Frozen):
    """One year's income-limit formula and premium tiers, before the rating-area factor."""

    income_limit_base: Decimal = Field(gt=0, decimal_places=2)
    income_limit_per_additional_person: Decimal = Field(ge=0, decimal_places=2)
    premium_tiers: tuple[PremiumTier, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _tiers(self) -> Self:
        ratios = [t.below_income_ratio for t in self.premium_tiers]
        if ratios != sorted(set(ratios)):
            raise ValueError("premium tiers must have strictly increasing income ratios")
        if ratios[-1] != 1:
            raise ValueError("the last premium tier must cover incomes up to the limit (1.00)")
        if self.premium_tiers[0].percent_of_income != 0:
            raise ValueError("the lowest premium tier must be 0 % of income")
        percents = [t.percent_of_income for t in self.premium_tiers]
        if percents != sorted(percents):
            raise ValueError("premium percentages must not decrease as income rises")
        return self


class CostFactorRange(_Frozen):
    min: Decimal = Field(gt=0, decimal_places=3)
    max: Decimal = Field(gt=0, decimal_places=3)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.min > self.max:
            raise ValueError(f"min ({self.min}) must not exceed max ({self.max})")
        return self


class RatingAreas(_Frozen):
    """The home ZIP code's rating area (ZIP // ``zips_per_area``) scales the income limits
    by a cost factor fixed per area: ``min + u * (max - min)``, where ``u`` comes from
    sha256("<salt>:<area>")."""

    zips_per_area: int = Field(ge=1)
    cost_factor: CostFactorRange
    salt: str = Field(min_length=1)


class HouseholdSpec(_Frozen):
    """Household size, income limit, income and premium are generated together.

    The table depends on the program year (the notice date's year) and the rating area of
    the home ZIP code: limit = (base + per_additional_person * (size - 1)) * area factor,
    to the cent. Income is a fraction of the limit (always below it); the premium is the
    first tier's percentage of income whose ratio exceeds income / limit.
    """

    rules_version: int = Field(ge=2)
    size: IntRange
    income_fraction_of_limit: FractionRange
    rating_areas: RatingAreas
    program_years: dict[int, ProgramYear] = Field(min_length=1)
    labels: dict[AmountRole, str]

    @model_validator(mode="after")
    def _sizes_and_labels(self) -> Self:
        if self.size.min < 1:
            raise ValueError("household size starts at 1")
        missing = {"monthly_income_on_file", "monthly_income_limit", "monthly_premium"} - set(
            self.labels
        )
        if missing:
            raise ValueError(f"missing amount labels: {sorted(missing)}")
        return self


class RequestedDocumentsSpec(_Frozen):
    count: IntRange
    kinds: dict[str, tuple[str, ...]] = Field(min_length=1)

    @field_validator("kinds")
    @classmethod
    def _kinds(cls, value: dict[str, tuple[str, ...]]) -> dict[str, tuple[str, ...]]:
        for kind, wordings in value.items():
            if not wordings:
                raise ValueError(f"document kind {kind!r} needs at least one wording")
        return value

    @model_validator(mode="after")
    def _enough_kinds(self) -> Self:
        if self.count.min < 1:
            raise ValueError("at least one document must be requested")
        if self.count.max > len(self.kinds):
            raise ValueError("count.max exceeds the number of document kinds")
        return self


class NoticeTypeConfig(_Frozen):
    languages: tuple[LanguageCode, ...] = Field(min_length=1)
    program_name: str = Field(min_length=1)
    required_fields: tuple[RequiredField, ...] = Field(min_length=1)
    response_deadline_days: IntRange
    business_days_only: StrictBool
    hearing_request_days: int = Field(ge=1)
    coverage_end_months_after_deadline: IntRange
    printed_date_days_before_notice: IntRange
    recipient_age_years: IntRange
    case_number: IdFormat
    reference_id: IdFormat
    form_number: str = Field(min_length=1)
    requested_documents: RequestedDocumentsSpec
    household: HouseholdSpec
    postmarked_by_probability: float = Field(ge=0, le=1)
    item_deadline_gap_days: IntRange

    @model_validator(mode="after")
    def _dates_cannot_collide(self) -> Self:
        if self.response_deadline_days.min < 1:
            raise ValueError("response_deadline_days.min must be at least 1")
        if self.printed_date_days_before_notice.min < 0:
            raise ValueError("printed_date_days_before_notice cannot be negative")
        latest_deadline = self.response_deadline_days.max + MAX_WEEKEND_SHIFT_DAYS
        if self.hearing_request_days <= latest_deadline:
            raise ValueError(
                "hearing_request_days must exceed the latest possible response deadline "
                f"({latest_deadline} days), or the two deadlines could coincide"
            )
        if self.coverage_end_months_after_deadline.min < 1:
            raise ValueError("coverage_end_months_after_deadline.min must be at least 1")
        if self.item_deadline_gap_days.min < 1:
            raise ValueError("item_deadline_gap_days.min must be at least 1")
        latest_item = latest_deadline + (self.requested_documents.count.max - 1) * (
            self.item_deadline_gap_days.max + MAX_WEEKEND_SHIFT_DAYS
        )
        if self.hearing_request_days <= latest_item:
            raise ValueError(
                "hearing_request_days must exceed the latest possible item deadline "
                f"({latest_item} days), or the two could coincide"
            )
        return self


class DataConfig(_Frozen):
    templates_dir: Path
    render: RenderSettings
    dates: DateWindow
    jurisdiction: Jurisdiction
    recipient_names: tuple[NameSource, ...] = Field(min_length=1)
    tagline_translations: TaglineTranslations
    notice_types: dict[str, NoticeTypeConfig] = Field(min_length=1)

    @field_validator("templates_dir", mode="after")
    @classmethod
    def _resolve(cls, value: Path, info: ValidationInfo) -> Path:
        return resolve_against_root(value, info)

    @field_validator("notice_types")
    @classmethod
    def _slugs(cls, value: dict[str, NoticeTypeConfig]) -> dict[str, NoticeTypeConfig]:
        bad = [name for name in value if not re.match(SLUG_RE, name)]
        if bad:
            raise ValueError(f"notice type names must be lowercase slugs: {bad}")
        return value

    @model_validator(mode="after")
    def _program_years_cover_dates(self) -> Self:
        years = set(range(self.dates.notice_date_min.year, self.dates.notice_date_max.year + 1))
        for name, spec in self.notice_types.items():
            missing = sorted(years - set(spec.household.program_years))
            if missing:
                raise ValueError(f"{name}: no household program year for notice years {missing}")
        return self

    def sha256(self) -> str:
        """Hash of the validated config (canonical JSON), recorded in the run manifest.

        ``templates_dir`` is hashed relative to nothing machine-specific: only its name.
        """
        dumped = self.model_dump(mode="json")
        dumped["templates_dir"] = self.templates_dir.name
        canonical = json.dumps(dumped, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class LayoutConfig(_Frozen):
    """``layout.yaml``: how one layout prints values."""

    description: str = Field(min_length=1)
    pages: int = Field(ge=1, le=10)
    date_format: DateFormat
    phone_format: PhoneFormat
    ssn_display: SsnDisplay
    inspired_by: str = Field(min_length=1)
    # Each requested item gets its own due date (role item_deadline); at least two items.
    staggered_deadlines: StrictBool = False


def load_data_config(path: Path | None = None, *, root: Path | None = None) -> DataConfig:
    """Load ``configs/data.yaml`` (or ``path``) and validate it."""
    project_root = root if root is not None else find_project_root()
    config_path = path if path is not None else project_root / DEFAULT_DATA_CONFIG_RELPATH
    raw = read_yaml_mapping(config_path)
    try:
        return DataConfig.model_validate(raw, context={ROOT_CONTEXT_KEY: project_root})
    except ValidationError as exc:
        raise ConfigError(f"{config_path} is invalid:\n{exc}") from exc


def load_layout_config(layout_dir: Path) -> LayoutConfig:
    path = layout_dir / LAYOUT_FILE
    raw = read_yaml_mapping(path)
    try:
        return LayoutConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"{path} is invalid:\n{exc}") from exc


def discover_layouts(templates_dir: Path, notice_type: str) -> list[str]:
    """Sorted layout ids under ``<templates_dir>/<notice_type>/`` (dirs with a layout.yaml)."""
    type_dir = templates_dir / notice_type
    if not type_dir.is_dir():
        raise ConfigError(f"no template folder for notice type {notice_type!r}: {type_dir}")
    layouts = sorted(
        p.name for p in type_dir.iterdir() if p.is_dir() and (p / LAYOUT_FILE).is_file()
    )
    if not layouts:
        raise ConfigError(f"no layouts (folders with {LAYOUT_FILE}) in {type_dir}")
    return layouts


def hash_tree(*paths: Path) -> str:
    """SHA-256 over every file under ``paths`` (relative path + bytes), in sorted order."""
    digest = hashlib.sha256()
    for base in paths:
        for file in sorted(p for p in base.rglob("*") if p.is_file()):
            digest.update(f"{base.name}/{file.relative_to(base).as_posix()}".encode())
            digest.update(b"\0")
            digest.update(file.read_bytes())
            digest.update(b"\0")
    return digest.hexdigest()
