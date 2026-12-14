"""Photo ingest on synthetic photos with known geometry (no real photos needed)."""

from __future__ import annotations

import io
import random
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
import pillow_heif
import pytest
from PIL import Image, ImageCms

from noticewise.data import pdfops
from noticewise.data.locate import open_pdf
from noticewise.data.photos.config import POINTS_PER_IN, PhotosConfig
from noticewise.data.photos.detect import (
    detect_markers,
    fit_homography,
    holdout_errors,
    project,
    read_qr,
)
from noticewise.data.photos.fiducials import Payload, draw_fiducials
from noticewise.data.photos.ingest import (
    GROUND_TRUTH_FILE,
    MANIFEST_FILE,
    IngestError,
    ingest_photos,
    map_fields,
)
from noticewise.data.photos.load import load_photo
from noticewise.data.photos.mask import fiducial_mask, inpaint_fiducials
from noticewise.data.photos.printset import NOTICES_DIR, PrintsetResult
from noticewise.data.photos.quality import blur_score, non_planarity, prepare_for_ocr
from noticewise.data.photos.schema import PhotoRecord, PrintNotice
from noticewise.data.photos.simulate import (
    VARIANTS,
    Distortion,
    SimulatedPhoto,
    base_homography,
    photograph,
    rotate_photo,
)
from tests.data.photos.conftest import SHEET_DPI, Ingest

FLAT = Distortion(
    rotation_deg=3.0, perspective=0.05, blur_sigma=0.7, noise_std=2.0, jpeg_quality=92
)
MAX_ERROR_PX = 3.0
P95_ERROR_PX = 2.0
METADATA_MARKERS = (b"Exif\x00\x00", b"http://ns.adobe.com/xap", b"ICC_PROFILE", b"eXIf", b"GPS")


def _record_for(records: list[PrintNotice], sheet: int) -> tuple[PrintNotice, int]:
    for r in records:
        for s in r.sheets:
            if s.sheet == sheet:
                return r, s.page
    raise AssertionError(sheet)


def _errors(
    record: PhotoRecord, truth: SimulatedPhoto, print_records: list[PrintNotice]
) -> np.ndarray:
    """Distances (px) between mapped and true corners, for corners inside the photo."""
    notice = next(r for r in print_records if r.notice.notice_id == record.notice_id)
    assert record.image is not None
    assert record.page is not None
    size = (record.image.width, record.image.height)
    expected = map_fields(notice, record.page, truth.homographies[0], size, lambda *_: None)
    errs: list[float] = []
    for got, want in zip(record.fields, expected, strict=True):
        assert got.path == want.path
        for a, b in zip(got.quad_px, want.quad_px, strict=True):
            if 0 <= b[0] < size[0] and 0 <= b[1] < size[1]:
                errs.append(float(np.hypot(a[0] - b[0], a[1] - b[1])))
    return np.array(errs)


# ------------------------------------------------------------------------- accuracy


DISTORTIONS = {
    "mild": FLAT,
    "strong_perspective": Distortion(
        rotation_deg=-14, perspective=0.15, blur_sigma=1.0, noise_std=4, jpeg_quality=85
    ),
    "blurry": Distortion(
        rotation_deg=6, perspective=0.06, blur_sigma=2.2, noise_std=3, jpeg_quality=90
    ),
    "noisy_dark": Distortion(
        rotation_deg=-4, perspective=0.08, brightness=0.6, gamma=1.4, noise_std=9, jpeg_quality=80
    ),
    "low_jpeg": Distortion(rotation_deg=9, perspective=0.05, blur_sigma=0.8, jpeg_quality=55),
    "partial_crop": Distortion(
        rotation_deg=2, perspective=0.05, crop=(0.0, 0.0, 0.30, 0.0), jpeg_quality=90
    ),
    "patterned": Distortion(
        rotation_deg=-7, perspective=0.07, background="stripes", blur_sigma=0.8, jpeg_quality=90
    ),
    "small_in_frame": Distortion(
        sheet_height_px=1900, rotation_deg=20, perspective=0.05, jpeg_quality=90
    ),
}


def test_mapped_boxes_land_within_a_few_pixels(
    record_property: Callable[[str, object], None],
    run_ingest: Ingest,
    sheet_image: Callable[[int], np.ndarray],
    print_records: list[PrintNotice],
) -> None:
    photos: dict[str, list[tuple[str, np.ndarray | bytes]]] = {"handheld_skew": []}
    truths: dict[str, SimulatedPhoto] = {}
    for k, (name, d) in enumerate(DISTORTIONS.items()):
        sheet = 1 + (k * 3) % 11
        sim = photograph(sheet_image(sheet), SHEET_DPI, d, seed=100 + k)
        photos["handheld_skew"].append((f"{name}.jpg", sim.image))
        truths[f"handheld_skew/{name}.jpg"] = sim
    result = run_ingest(photos)
    all_errors: list[np.ndarray] = []
    for record in result.records:
        assert record.status != "rejected", (record.source_file, record.reasons)
        assert not record.quality.non_planar
        errs = _errors(record, truths[record.source_file], print_records)
        assert len(errs) > 50, record.source_file
        all_errors.append(errs)
    errors = np.concatenate(all_errors)
    median, p95, worst = np.median(errors), np.percentile(errors, 95), errors.max()
    record_property(
        "box_corner_error_px",
        {"corners": len(errors), "median": median, "p95": p95, "max": worst},
    )
    assert p95 <= P95_ERROR_PX
    assert worst <= MAX_ERROR_PX
    crop = next(r for r in result.records if r.source_file.endswith("partial_crop.jpg"))
    assert any(f.in_frame != "full" for f in crop.fields)


@pytest.mark.parametrize("quarter_turns", [0, 1, 2, 3])
def test_rotated_photos_recover_orientation(
    run_ingest: Ingest,
    sheet_image: Callable[[int], np.ndarray],
    print_records: list[PrintNotice],
    quarter_turns: int,
) -> None:
    sim = rotate_photo(photograph(sheet_image(4), SHEET_DPI, FLAT, seed=7), quarter_turns)
    result = run_ingest({"flat_daylight": [("rotated.jpg", sim.image)]})
    [record] = result.records
    notice, page = _record_for(print_records, 4)
    assert record.status == "accepted", record.reasons
    assert (record.notice_id, record.page) == (notice.notice.notice_id, page)
    errs = _errors(record, sim, print_records)
    assert errs.max() <= MAX_ERROR_PX


def test_lone_page_two_links_to_its_notice_and_page(
    run_ingest: Ingest, sheet_image: Callable[[int], np.ndarray], print_records: list[PrintNotice]
) -> None:
    notice = next(r for r in print_records if r.notice.page_count == 2)
    sheet = notice.sheets[1].sheet
    sim = photograph(sheet_image(sheet), SHEET_DPI, FLAT, seed=3)
    [record] = run_ingest({"flat_daylight": [("page2.jpg", sim.image)]}).records
    assert record.status == "accepted", record.reasons
    assert (record.notice_id, record.page, record.page_count) == (notice.notice.notice_id, 1, 2)
    roles = {f.role for f in record.fields}
    assert "page_number" in roles


# ------------------------------------------------------------------------- rejections


def _custom_sheet(
    printset: PrintsetResult,
    record: PrintNotice,
    photos_cfg: PhotosConfig,
    payloads: dict[str, str],
) -> np.ndarray:
    place = record.placement
    with open_pdf((printset.out / NOTICES_DIR / record.notice.pdf_path).read_bytes()) as source:
        doc = pdfops.new_document()
        page = pdfops.new_page(doc, 612, 792)
        pdfops.show_page(page, (place.tx, place.ty, 612 - place.tx, 792 - place.ty), source, 0)
        draw_fiducials(page, photos_cfg.printset, payloads, "test sheet")
        return pdfops.rasterize(page, SHEET_DPI)


@pytest.mark.parametrize(
    ("payload_kind", "reason"),
    [("corrupt", "QR checksum mismatch"), ("unknown_printset", "unknown printset deadbeef")],
)
def test_qr_problems_reject_with_a_clear_reason(
    run_ingest: Ingest,
    printset: PrintsetResult,
    print_records: list[PrintNotice],
    photos_cfg: PhotosConfig,
    payload_kind: str,
    reason: str,
) -> None:
    record = print_records[0]
    if payload_kind == "corrupt":
        good = Payload(
            printset.printset_id, record.notice.notice_id, 0, record.notice.page_count
        ).encode()
        text = good[:-6] + "000000"
    else:
        text = Payload("deadbeef", record.notice.notice_id, 0, record.notice.page_count).encode()
    img = _custom_sheet(printset, record, photos_cfg, {"top": text, "bottom": text})
    sim = photograph(img, SHEET_DPI, FLAT, seed=5)
    [rec] = run_ingest({"flat_daylight": [("bad_qr.jpg", sim.image)]}).records
    assert rec.status == "rejected"
    assert any(reason in r for r in rec.reasons), rec.reasons
    assert rec.fields == ()


def test_too_few_markers_fails_gracefully(
    run_ingest: Ingest, sheet_image: Callable[[int], np.ndarray], print_records: list[PrintNotice]
) -> None:
    img = sheet_image(1).copy()
    k = SHEET_DPI / POINTS_PER_IN
    for m in print_records[0].sheets[0].markers:
        if m.name in ("top_left", "top_right"):
            continue
        xs = [p[0] for p in m.corners_pt]
        ys = [p[1] for p in m.corners_pt]
        img[
            int(min(ys) * k) - 4 : int(max(ys) * k) + 4, int(min(xs) * k) - 4 : int(max(xs) * k) + 4
        ] = 255
    sim = photograph(img, SHEET_DPI, FLAT, seed=9)
    [rec] = run_ingest({"flat_daylight": [("covered.jpg", sim.image)]}).records
    assert rec.status == "rejected"
    assert "too few markers" in rec.reasons[0]
    assert "found 2 (top_left, top_right)" in rec.reasons[0]
    assert rec.fields == ()
    assert rec.homography is None


def test_two_sheets_in_one_frame_are_rejected(
    run_ingest: Ingest, sheet_image: Callable[[int], np.ndarray]
) -> None:
    a = photograph(sheet_image(1), SHEET_DPI, FLAT, seed=1).image
    b = photograph(sheet_image(2), SHEET_DPI, FLAT, seed=2).image
    [rec] = run_ingest({"flat_daylight": [("two.jpg", np.hstack([a, b]))]}).records
    assert rec.status == "rejected"
    assert "more than one sheet" in rec.reasons[0]


def test_undecodable_file_is_rejected(run_ingest: Ingest) -> None:
    [rec] = run_ingest({"dim": [("broken.jpg", b"definitely not a jpeg")]}).records
    assert rec.status == "rejected"
    assert rec.reasons[0].startswith("cannot decode image")


# ------------------------------------------------------------------------- non-planarity


def test_fold_is_flagged_and_flat_is_not(
    record_property: Callable[[str, object], None],
    run_ingest: Ingest,
    sheet_image: Callable[[int], np.ndarray],
) -> None:
    _, fold = VARIANTS["trifold"]
    flat = photograph(sheet_image(2), SHEET_DPI, FLAT, seed=11)
    folded = photograph(sheet_image(2), SHEET_DPI, fold, seed=11)
    result = run_ingest(
        {
            "flat_daylight": [("flat.jpg", flat.image)],
            "trifold_creases": [("fold.jpg", folded.image)],
        }
    )
    by_name = {r.source_file: r for r in result.records}
    f, t = by_name["flat_daylight/flat.jpg"], by_name["trifold_creases/fold.jpg"]
    record_property(
        "non_planarity_px",
        {"flat": f.quality.non_planarity_px, "trifold": t.quality.non_planarity_px},
    )
    assert f.quality.non_planar is False
    assert t.quality.non_planar is True
    assert t.status == "needs_review"
    assert any("not flat" in r for r in t.reasons)
    # the box-accuracy gate sees the fold too; the flat sheet is far inside it
    assert f.quality.holdout_median_pt is not None
    assert t.quality.holdout_median_pt is not None
    assert f.quality.holdout_median_pt < 0.3
    assert any("boxes may be off" in r for r in t.reasons)
    assert f.status == "accepted"


CURL_PX = (25.0, 18.0)


def test_one_curled_corner_does_not_dominate(print_records: list[PrintNotice]) -> None:
    """A lifted corner (one marker off) must not read as a fold or wreck the fit."""
    sheet = print_records[0].sheets[0]
    truth = base_homography(Distortion(rotation_deg=3, perspective=0.05), random.Random(0))  # noqa: S311
    corners = {m.id: np.asarray(m.corners_pt, dtype=np.float64) for m in sheet.markers}
    found = {i: project(truth, c) for i, c in corners.items()}
    curled = next(m.id for m in sheet.markers if m.name == "top_left")
    found[curled] = found[curled] + np.array(CURL_PX)
    ids = sorted(found)
    fit = fit_homography(
        np.vstack([corners[i] for i in ids]), np.vstack([found[i] for i in ids]), 3.0
    )
    assert fit.rmse_px < 0.01  # the corner is a RANSAC outlier: inlier RMSE cannot see it
    assert fit.rmse_all_px > 5.0  # the all-point RMSE does
    held = {e.marker_id: e for e in holdout_errors(corners, found, 3.0)}
    assert held[curled].error_px == pytest.approx(float(np.hypot(*CURL_PX)), rel=0.02)
    assert held[curled].error_pt > 5.0
    others = [e.error_px for i, e in held.items() if i != curled]
    assert max(others) < 0.01
    score, per_subset = non_planarity(fit.matrix, found, sheet)
    assert score < 0.01, per_subset
    assert {"top_panel", "left_half"} <= set(per_subset)


def test_holdout_needs_enough_markers() -> None:
    corners = {i: np.array([[i, 0], [i + 1, 0], [i + 1, 1], [i, 1]], float) for i in range(3)}
    assert holdout_errors(corners, corners, 3.0) == []


def test_box_accuracy_needs_four_markers(
    run_ingest: Ingest, sheet_image: Callable[[int], np.ndarray], print_records: list[PrintNotice]
) -> None:
    img = sheet_image(1).copy()
    k = SHEET_DPI / POINTS_PER_IN
    for m in print_records[0].sheets[0].markers:
        if m.name in ("top_left", "top_right", "bottom_left"):
            continue
        xs = [p[0] for p in m.corners_pt]
        ys = [p[1] for p in m.corners_pt]
        img[
            int(min(ys) * k) - 4 : int(max(ys) * k) + 4, int(min(xs) * k) - 4 : int(max(xs) * k) + 4
        ] = 255
    sim = photograph(img, SHEET_DPI, FLAT, seed=9)
    [rec] = run_ingest({"flat_daylight": [("three.jpg", sim.image)]}).records
    assert rec.status == "needs_review"
    assert rec.quality.holdout_median_pt is None
    assert "box accuracy cannot be checked: 3 markers found, need 4" in rec.reasons
    assert all(m.holdout_error_pt is None for m in rec.markers)


# ------------------------------------------------------------------------- metadata


def _exif_bytes() -> bytes:
    exif = Image.Exif()
    exif[0x0112] = 6  # orientation: rotate 90 CW to display
    exif[0x010F] = "PhoneMaker"
    exif[0x8825] = {1: "N", 2: (37.0, 46.0, 30.0), 3: "W", 4: (122.0, 25.0, 10.0)}  # GPS
    return exif.tobytes()


def _icc() -> bytes:
    """An sRGB profile with a fixed creation date.

    LittleCMS stamps the current time into the header (bytes 24-35), so without this the
    input bytes, and with them the photo id drawn on the overlay, changed every second.
    The profile ID (bytes 84-99) is zero, meaning not computed, so the edit keeps it valid.
    """
    data = bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    data[24:36] = bytes.fromhex("07ea00010001000000000000")  # 2026-01-01 00:00:00
    return bytes(data)


JPEG_SOI, JPEG_EOI, JPEG_SOS = 0xD8, 0xD9, 0xDA
# What a pixels-only baseline JPEG header may hold: JFIF (APP0), quantisation and Huffman
# tables, frame header, restart interval, scan header. Any APP1-APP15 (EXIF, XMP, ICC, ...) or COM
# segment is metadata.
PIXELS_ONLY_MARKERS = frozenset({0xE0, 0xDB, 0xC4, 0xC0, 0xC2, 0xDD, JPEG_SOS})


def _jpeg_header(data: bytes) -> list[tuple[int, bytes]]:
    """The marker segments before the scan data, as (marker, payload).

    Metadata lives only in these segments. The entropy-coded scan after SOS is image data,
    where any short byte string (such as b"GPS") turns up by chance, so a check must not
    search it.
    """
    assert data[:2] == bytes([0xFF, JPEG_SOI]), "not a JPEG"
    segments: list[tuple[int, bytes]] = []
    i = 2
    while True:
        assert data[i] == 0xFF, f"bad marker at byte {i}"
        marker = data[i + 1]
        length = int.from_bytes(data[i + 2 : i + 4], "big")
        segments.append((marker, data[i + 4 : i + 2 + length]))
        i += 2 + length
        if marker == JPEG_SOS:
            return segments


def _sideways(img: np.ndarray) -> Image.Image:
    """Pixels stored rotated 90 degrees CCW, as a phone held sideways stores them."""
    return Image.fromarray(np.ascontiguousarray(np.rot90(img, k=1)))


def test_all_metadata_is_stripped_and_orientation_applied(
    run_ingest: Ingest, sheet_image: Callable[[int], np.ndarray]
) -> None:
    sim = photograph(sheet_image(1), SHEET_DPI, FLAT, seed=21).image
    files: dict[str, bytes] = {}
    buf = io.BytesIO()
    _sideways(sim).save(
        buf,
        "JPEG",
        quality=92,
        exif=_exif_bytes(),
        icc_profile=_icc(),
        xmp=b"<x:xmpmeta xmlns:x='adobe:ns:meta/'><rdf:RDF/></x:xmpmeta>",
    )
    files["phone.jpg"] = buf.getvalue()
    buf = io.BytesIO()
    _sideways(sim).save(buf, "PNG", exif=_exif_bytes(), icc_profile=_icc())
    files["phone.png"] = buf.getvalue()
    pillow_heif.register_heif_opener()
    buf = io.BytesIO()
    _sideways(sim).save(buf, "HEIF", exif=_exif_bytes(), quality=90)
    files["phone.heic"] = buf.getvalue()
    # the inputs really carry metadata (PNG keeps EXIF in an eXIf chunk without a header)
    assert b"Exif" in files["phone.jpg"]
    assert b"eXIf" in files["phone.png"]
    assert b"Exif" in files["phone.heic"]
    # ... and the header reader sees it: EXIF and XMP in APP1, ICC in APP2
    assert {0xE1, 0xE2} <= {m for m, _ in _jpeg_header(files["phone.jpg"])}
    result = run_ingest({"flat_daylight": list(files.items())})
    assert len(result.records) == 3
    for record in result.records:
        assert record.status == "accepted", (record.source_file, record.reasons)
        assert record.image is not None
        assert (record.image.height, record.image.width) == sim.shape[:2]  # upright again
        for path in (result.out / record.image.path, result.out / "overlays" / record.image.path):
            data = path.read_bytes()
            assert data.endswith(bytes([0xFF, JPEG_EOI])), (path.name, "data after the image")
            header = _jpeg_header(data)
            extra = {hex(m) for m, _ in header} - {hex(m) for m in PIXELS_ONLY_MARKERS}
            assert not extra, (path.name, extra)
            assert [p[:5] for m, p in header if m == 0xE0] == [b"JFIF\x00"], path.name
            head = b"".join(p for _, p in header)
            for marker in METADATA_MARKERS:
                assert marker not in head, (path.name, marker)
            with Image.open(path) as im:
                assert len(im.getexif()) == 0
                assert not {"icc_profile", "exif", "xmp"} & set(im.info)


def test_load_photo_returns_upright_pixels_only(
    tmp_path: Path, sheet_image: Callable[[int], np.ndarray]
) -> None:
    sim = photograph(sheet_image(1), SHEET_DPI, FLAT, seed=22).image
    path = tmp_path / "x.jpg"
    _sideways(sim).save(path, "JPEG", quality=95, exif=_exif_bytes())
    pixels = load_photo(path)
    assert pixels.shape == sim.shape
    assert pixels.dtype == np.uint8


# ------------------------------------------------------------------------- outputs


def test_ingest_is_idempotent_and_reports(
    photos_cfg: PhotosConfig,
    printset: PrintsetResult,
    sheet_image: Callable[[int], np.ndarray],
    tmp_path: Path,
) -> None:
    raw = tmp_path / "raw"
    good = photograph(sheet_image(3), SHEET_DPI, FLAT, seed=31).image
    Image.fromarray(good).save(
        (raw / "flat_daylight").mkdir(parents=True) or raw / "flat_daylight" / "a.jpg", quality=95
    )
    (raw / "flat_daylight" / "copy.jpg").write_bytes((raw / "flat_daylight" / "a.jpg").read_bytes())
    (raw / "flat_daylight" / "notes.txt").write_text("hi", encoding="utf-8")
    (raw / "selfies").mkdir()
    out = tmp_path / "curated"
    first = ingest_photos(photos_cfg, raw=raw, out=out, printsets=[printset.out], ocr=False)
    snapshot = {
        p.relative_to(out).as_posix(): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()
    }
    ingest_photos(photos_cfg, raw=raw, out=out, printsets=[printset.out], ocr=False)
    again = {
        p.relative_to(out).as_posix(): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()
    }
    assert snapshot == again
    reasons = {s["file"]: s["reason"] for s in first.skipped}
    assert reasons["flat_daylight/copy.jpg"].startswith("duplicate of")
    assert reasons["flat_daylight/notes.txt"] == "unsupported file type .txt"
    assert reasons["selfies/"] == "unknown condition folder"
    assert {GROUND_TRUTH_FILE, MANIFEST_FILE, "review.md"} <= set(snapshot)
    manifest = (out / MANIFEST_FILE).read_text(encoding="utf-8")
    assert "own_test_photos_of_synthetic_notices" in manifest
    assert first.records[0].photo_id in manifest  # proposed for calibration
    assert first.records[0].split == "evaluation"
    assert not (tmp_path / "curated.partial").exists()


def test_calibration_split_and_foreign_output(
    photos_cfg: PhotosConfig,
    printset: PrintsetResult,
    sheet_image: Callable[[int], np.ndarray],
    tmp_path: Path,
) -> None:
    raw = tmp_path / "raw" / "dim"
    raw.mkdir(parents=True)
    Image.fromarray(photograph(sheet_image(5), SHEET_DPI, FLAT, seed=41).image).save(
        raw / "a.jpg", quality=95
    )
    out = tmp_path / "curated"

    def with_ids(*ids: str, calibrated: bool = False) -> PhotosConfig:
        cal = photos_cfg.calibration.model_copy(
            update={"photo_ids": ids, "thresholds_calibrated": calibrated}
        )
        return photos_cfg.model_copy(update={"calibration": cal})

    first = ingest_photos(
        with_ids(), raw=tmp_path / "raw", out=out, printsets=[printset.out], ocr=False
    )
    review = (out / "review.md").read_text(encoding="utf-8")
    assert "**not calibrated yet**" in review
    assert "## Calibration subset (proposed)" in review
    pid = first.records[0].photo_id
    cfg = with_ids(pid)
    second = ingest_photos(cfg, raw=tmp_path / "raw", out=out, printsets=[printset.out], ocr=False)
    assert second.records[0].split == "calibration"
    review = (out / "review.md").read_text(encoding="utf-8")
    assert "**partly calibrated**: set on 1 recorded" in review
    assert "## Calibration subset (proposed)" not in review  # its condition is covered
    ingest_photos(
        with_ids(pid, calibrated=True),
        raw=tmp_path / "raw",
        out=out,
        printsets=[printset.out],
        ocr=False,
    )
    assert "Gate thresholds are **calibrated**." in (out / "review.md").read_text("utf-8")
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / "keep.txt").write_text("x", encoding="utf-8")
    with pytest.raises(IngestError, match="refusing to replace"):
        ingest_photos(cfg, raw=tmp_path / "raw", out=foreign, printsets=[printset.out], ocr=False)
    with pytest.raises(IngestError, match="no printsets found"):
        ingest_photos(cfg, raw=tmp_path / "raw", out=out, printsets=[tmp_path], ocr=False)


# ------------------------------------------------------------------------- masking


def test_inpainting_removes_markers_and_qr(
    run_ingest: Ingest,
    photos_cfg: PhotosConfig,
    sheet_image: Callable[[int], np.ndarray],
    print_records: list[PrintNotice],
) -> None:
    sim = photograph(sheet_image(1), SHEET_DPI, FLAT, seed=51)
    result = run_ingest({"flat_daylight": [("m.jpg", sim.image)]})
    [record] = result.records
    assert record.image is not None
    with Image.open(result.out / record.image.path) as im:
        rgb = np.array(im.convert("RGB"))
    p = photos_cfg.printset
    clean = inpaint_fiducials(
        rgb, record, photos_cfg.ingest.fiducial_mask_padding_in, p.marker_size_in
    )
    gray = cv2.cvtColor(clean, cv2.COLOR_RGB2GRAY)
    assert detect_markers(gray, p.dictionary, set(range(len(p.markers)))) == {}
    assert record.homography is not None
    matrix = np.array(record.homography)
    sheet = print_records[0].sheets[0]
    assert all(isinstance(v, str) for v in read_qr(gray, matrix, sheet, 400, 0.35).values())
    mask = fiducial_mask(
        rgb.shape[:2], record, photos_cfg.ingest.fiducial_mask_padding_in, p.marker_size_in
    )
    assert np.array_equal(clean[mask == 0], rgb[mask == 0])
    assert mask.mean() / 255 < 0.1


# ------------------------------------------------------------------------- quality


def test_ocr_alignment_check(
    record_property: Callable[[str, object], None],
    run_ingest: Ingest,
    sheet_image: Callable[[int], np.ndarray],
) -> None:
    sim = photograph(sheet_image(1), SHEET_DPI, FLAT, seed=61)
    [record] = run_ingest({"flat_daylight": [("ocr.jpg", sim.image)]}, ocr=True).records
    read = [f for f in record.fields if f.ocr is not None]
    assert len(read) > 10
    q = record.quality
    assert q.ocr_median_cer_normalized is not None
    record_property(
        "ocr_median_cer",
        {"raw": q.ocr_median_cer, "normalized": q.ocr_median_cer_normalized, "fields": len(read)},
    )
    assert q.ocr_median_cer_normalized <= 0.15


def test_ocr_crop_cleaning_removes_neighbours(photos_cfg: PhotosConfig) -> None:
    crop = np.full((60, 220), 200, np.uint8)
    cv2.putText(crop, "AB12", (40, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 30, 2)
    crop[0:4, 20:200] = 30  # descenders of the line above, cut by the crop
    crop[28:40, 0:6] = 30  # the end of the previous word
    border = photos_cfg.ocr.white_border_px
    out = prepare_for_ocr(crop, photos_cfg.ocr)
    assert out.shape == (60 + 2 * border, 220 + 2 * border)
    inner = out[border:-border, border:-border]
    assert (inner[0:4, 20:200] == 255).all()
    assert (inner[28:40, 0:6] == 255).all()
    assert (inner[15:45, 40:150] == 0).sum() > 200  # the field itself is kept
    assert set(np.unique(out)) <= {0, 255}
    # light text on a dark band comes out dark on white, like everything else
    flipped = prepare_for_ocr(255 - crop, photos_cfg.ocr)
    assert (flipped == 255).mean() > 0.8
    keep = photos_cfg.ocr.model_copy(update={"clear_edge_ink": False})
    assert (prepare_for_ocr(crop, keep)[border : border + 4, border + 20 : border + 200] == 0).all()


def test_blur_score_drops_with_blur(
    sheet_image: Callable[[int], np.ndarray], print_records: list[PrintNotice]
) -> None:
    sheet = print_records[0].sheets[0]
    sharp = photograph(sheet_image(1), SHEET_DPI, Distortion(perspective=0.03), seed=71)
    soft = photograph(
        sheet_image(1), SHEET_DPI, Distortion(perspective=0.03, blur_sigma=3.0), seed=71
    )
    scores = [
        blur_score(cv2.cvtColor(s.image, cv2.COLOR_RGB2GRAY), s.homographies[0], sheet, 100)
        for s in (sharp, soft)
    ]
    assert scores[0] > 2 * scores[1]
