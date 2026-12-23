"""Items from the 2A and 2B outputs: clean page renders and real photos.

An item is one image of one page. Clean items reference the 2A PNG; real-photo items keep
the curated photo *and* a copy with the markers, QR codes and footer inpainted, so results
can be reported with and without them. Augmented items are made in ``augment.py``.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np
from PIL import Image

from noticewise.data.dataset.config import DatasetConfig, SplitSettings
from noticewise.data.dataset.schema import ImageRef, Item, ItemField
from noticewise.data.dataset.splits import assign_item, assign_notice
from noticewise.data.dataset.tiers import label_tier, max_errors
from noticewise.data.generate import GROUND_TRUTH_FILE
from noticewise.data.generate import MANIFEST_FILE as RUN_MANIFEST
from noticewise.data.photos.audit import FIELDS_FILE as AUDIT_FIELDS_FILE
from noticewise.data.photos.config import POINTS_PER_IN, PhotosConfig
from noticewise.data.photos.ingest import GROUND_TRUTH_FILE as PHOTO_GT_FILE
from noticewise.data.photos.ingest import notice_fields
from noticewise.data.photos.load import save_clean_jpeg
from noticewise.data.photos.mask import inpaint_fiducials
from noticewise.data.photos.printset import NOTICES_DIR
from noticewise.data.photos.schema import FieldAudit, PhotoRecord
from noticewise.data.schema import BBox, Notice

ROUND: Final = 2
CONTENT_EXCLUDE: Final = frozenset({"pdf_path", "png_paths"})


class SourceError(Exception):
    """A dataset source is missing or contradicts another source."""


@dataclass(frozen=True)
class NoticeSource:
    notice: Notice
    run_dir: Path
    dpi: int

    @property
    def layout(self) -> str:
        return layout_of(self.notice)


def layout_of(notice: Notice) -> str:
    return notice.template_id.split("/", 1)[1]


def rel(path: Path, root: Path) -> str:
    """POSIX path relative to the project root, or absolute when outside it."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def image_ref(path: Path, root: Path) -> ImageRef:
    with Image.open(path) as img:
        width, height = img.size
    return ImageRef(path=rel(path, root), width=width, height=height, sha256=file_sha256(path))


def content_sha256(notice: Notice) -> str:
    """Hash of a notice's ground truth, ignoring where its files were written."""
    dump = notice.model_dump(mode="json", exclude=set(CONTENT_EXCLUDE))
    return hashlib.sha256(json.dumps(dump, sort_keys=True).encode()).hexdigest()


def source_runs(cfg: DatasetConfig) -> list[Path]:
    """Every 2A run that supplies clean items: the synthetic runs, then each printset's."""
    return [*cfg.sources.synthetic_runs, *(p / NOTICES_DIR for p in cfg.sources.printsets)]


def load_notices(run_dirs: list[Path]) -> dict[str, NoticeSource]:
    """Notices by id across runs. The same id must carry the same ground truth everywhere."""
    out: dict[str, NoticeSource] = {}
    hashes: dict[str, tuple[str, Path]] = {}
    for run in run_dirs:
        gt = run / GROUND_TRUTH_FILE
        if not gt.is_file():
            raise SourceError(f"{run}: no {GROUND_TRUTH_FILE}; run noticewise data generate first")
        dpi = int(json.loads((run / RUN_MANIFEST).read_text(encoding="utf-8"))["dpi"])
        for line in gt.read_text(encoding="utf-8").splitlines():
            notice = Notice.model_validate_json(line)
            digest = content_sha256(notice)
            seen = hashes.get(notice.notice_id)
            if seen is not None:
                if seen[0] != digest:
                    raise SourceError(
                        f"notice {notice.notice_id} differs between {seen[1]} and {run}: the "
                        "same id must mean the same notice (different config or templates?)"
                    )
                continue
            hashes[notice.notice_id] = (digest, run)
            out[notice.notice_id] = NoticeSource(notice, run, dpi)
    return out


@dataclass(frozen=True)
class PageBox:
    path: str
    role: str
    text: str
    occurrence: int
    line: int
    box: BBox


def page_boxes(notice: Notice, page: int) -> Iterator[PageBox]:
    """Every printed line of every field on ``page``, numbered as photo ingest numbers them."""
    for path, role, f in notice_fields(notice):
        line_no: Counter[int] = Counter()
        for box in f.boxes:
            if box.page != page:
                continue
            yield PageBox(path, role, f.text, box.occurrence, line_no[box.occurrence], box)
            line_no[box.occurrence] += 1


def _r(v: float) -> float:
    return round(float(v), ROUND)


def bbox_of(points: np.ndarray) -> tuple[float, float, float, float]:
    return (
        _r(points[:, 0].min()),
        _r(points[:, 1].min()),
        _r(points[:, 0].max()),
        _r(points[:, 1].max()),
    )


def polygon(points: np.ndarray) -> tuple[tuple[float, float], ...]:
    return tuple((_r(x), _r(y)) for x, y in points)


def clean_fields(notice: Notice, page: int, dpi: int) -> tuple[ItemField, ...]:
    scale = dpi / POINTS_PER_IN
    out = []
    for pb in page_boxes(notice, page):
        b = pb.box
        pts = np.array([[b.x0, b.y0], [b.x1, b.y0], [b.x1, b.y1], [b.x0, b.y1]]) * scale
        out.append(
            ItemField(
                path=pb.path,
                role=pb.role,
                text=pb.text,
                occurrence=pb.occurrence,
                line=pb.line,
                polygon_px=polygon(pts),
                bbox_px=bbox_of(pts),
                in_frame="full",
                visible_fraction=1.0,
            )
        )
    return tuple(out)


def clean_items(
    notices: dict[str, NoticeSource], settings: SplitSettings, root: Path
) -> list[Item]:
    items = []
    for notice_id in sorted(notices):
        src = notices[notice_id]
        n = src.notice
        a = assign_notice(notice_id, src.layout, settings)
        for page in range(n.page_count):
            items.append(
                Item(
                    item_id=f"clean-{notice_id}-p{page}",
                    notice_id=notice_id,
                    page=page,
                    page_count=n.page_count,
                    notice_type=n.notice_type,
                    layout=src.layout,
                    split=a.split,
                    rule=a.rule,
                    hash_u=a.hash_u,
                    source="clean",
                    condition="clean",
                    images={"original": image_ref(src.run_dir / n.png_paths[page], root)},
                    default_image="original",
                    box_tolerance="exact",
                    fields=clean_fields(n, page, src.dpi),
                )
            )
    return items


# ------------------------------------------------------------------------- real photos


def load_photo_records(curated: Path) -> list[PhotoRecord]:
    gt = curated / PHOTO_GT_FILE
    if not gt.is_file():
        raise SourceError(f"{curated}: no {PHOTO_GT_FILE}; run noticewise data ingest-photos")
    lines = gt.read_text(encoding="utf-8").splitlines()
    return sorted((PhotoRecord.model_validate_json(x) for x in lines), key=lambda r: r.photo_id)


AuditKey = tuple[str, str, int, int]


def load_audit(audit_dir: Path | None) -> dict[AuditKey, FieldAudit]:
    if audit_dir is None or not (audit_dir / AUDIT_FIELDS_FILE).is_file():
        return {}
    out = {}
    for line in (audit_dir / AUDIT_FIELDS_FILE).read_text(encoding="utf-8").splitlines():
        fa = FieldAudit.model_validate_json(line)
        out[(fa.photo_id, fa.path, fa.occurrence, fa.line)] = fa
    return out


def _photo_fields(record: PhotoRecord, audit: dict[AuditKey, FieldAudit]) -> tuple[ItemField, ...]:
    out = []
    for f in record.fields:
        fa = audit.get((record.photo_id, f.path, f.occurrence, f.line))
        out.append(
            ItemField(
                path=f.path,
                role=f.role,
                text=f.text,
                occurrence=f.occurrence,
                line=f.line,
                polygon_px=f.quad_px,
                bbox_px=f.bbox_px,
                in_frame=f.in_frame,
                visible_fraction=f.visible_fraction,
                audit_error_pt=None if fa is None else fa.error_pt,
                audit_iou=None if fa is None else fa.iou,
                ocr_cer_normalized=None if f.ocr is None else f.ocr.cer_normalized,
            )
        )
    return tuple(out)


@dataclass
class PhotoItems:
    items: list[Item]
    excluded: list[dict[str, Any]]
    tiers: dict[str, str]  # photo id -> tier, every ingested photo


def photo_items(
    cfg: DatasetConfig,
    photos_cfg: PhotosConfig,
    notices: dict[str, NoticeSource],
    photos_dir: Path,
    root: Path,
    *,
    final_photos_dir: Path | None = None,
) -> PhotoItems:
    """Items for ingested photos, writing each photo's inpainted copy to ``photos_dir``.

    ``final_photos_dir`` is where those copies end up after the build's directory swap;
    image paths are recorded against it.
    """
    curated = cfg.sources.curated_photos
    if curated is None:
        return PhotoItems([], [], {})
    audit = load_audit(cfg.sources.audit)
    worst_error = max_errors((pid, fa.error_px) for (pid, *_), fa in audit.items())
    calibration = photos_cfg.calibration.photo_ids
    wanted = set(cfg.sources.photo_tiers)
    items: list[Item] = []
    excluded: list[dict[str, Any]] = []
    tiers: dict[str, str] = {}
    photos_dir.mkdir(parents=True, exist_ok=True)
    for r in load_photo_records(curated):
        decision = label_tier(r, worst_error.get(r.photo_id))
        tiers[r.photo_id] = decision.tier

        def skip(reason: str, r: PhotoRecord = r, tier: str = decision.tier) -> None:
            excluded.append(
                {
                    "photo_id": r.photo_id,
                    "source_file": r.source_file,
                    "tier": tier,
                    "reason": reason,
                }
            )

        if decision.tier not in wanted:
            skip(f"tier {decision.tier}: {decision.why}")
            continue
        if r.notice_id is None or r.page is None or r.image is None:
            skip("no identity")  # pragma: no cover - full and value_only photos have one
            continue
        if r.notice_id not in notices:
            skip(f"notice {r.notice_id} is not in the dataset sources")
            continue
        src = notices[r.notice_id]
        a = assign_item(
            r.notice_id, src.layout, cfg.split, photo_id=r.photo_id, calibration_ids=calibration
        )
        original = curated / r.image.path
        with Image.open(original) as img:
            rgb = np.asarray(img.convert("RGB"))
        clean = inpaint_fiducials(
            rgb, r, photos_cfg.ingest.fiducial_mask_padding_in, photos_cfg.printset.marker_size_in
        )
        written = photos_dir / f"{r.photo_id}.jpg"
        save_clean_jpeg(clean, written, photos_cfg.ingest.jpeg_quality)
        inpainted = image_ref(written, root)
        if final_photos_dir is not None:
            inpainted = inpainted.model_copy(
                update={"path": rel(final_photos_dir / written.name, root)}
            )
        items.append(
            Item(
                item_id=f"photo-{r.photo_id}",
                notice_id=r.notice_id,
                page=r.page,
                page_count=src.notice.page_count,
                notice_type=src.notice.notice_type,
                layout=src.layout,
                split=a.split,
                rule=a.rule,
                hash_u=a.hash_u,
                source="real_photo",
                condition=r.condition,
                images={"original": image_ref(original, root), "inpainted": inpainted},
                default_image="inpainted",
                box_tolerance="real_paper",
                photo_id=r.photo_id,
                ingest_split=r.split,
                # full photos are accepted, value_only ones in needs_review (tiers.py)
                status="accepted" if decision.tier == "full" else "needs_review",
                label_tier="full" if decision.tier == "full" else "value_only",
                fields=_photo_fields(r, audit),
            )
        )
    return PhotoItems(items, excluded, tiers)
