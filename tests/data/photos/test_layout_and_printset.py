"""Fiducial layout, QR payloads and print mode."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
import yaml

from noticewise.config import ConfigError
from noticewise.data import pdfops
from noticewise.data.config import DataConfig
from noticewise.data.generate import GROUND_TRUTH_FILE, generate_run
from noticewise.data.locate import open_pdf
from noticewise.data.photos.config import (
    PANEL_NAMES,
    POINTS_PER_IN,
    PhotosConfig,
    load_photos_config,
    non_collinear,
)
from noticewise.data.photos.fiducials import (
    Payload,
    PayloadError,
    decode_payload,
    marker_bits,
    qr_bits,
)
from noticewise.data.photos.printset import (
    CHECKLIST_FILE,
    MANIFEST_FILE,
    NOTICES_DIR,
    PRINT_GT_FILE,
    PRINTSET_PDF,
    PrintsetError,
    PrintsetResult,
    assign_sheets,
    build_printset,
)
from noticewise.data.photos.schema import PrintNotice, Sheet
from tests.conftest import REPO_ROOT
from tests.data.photos.conftest import PRINTSET_N

PHOTOS_YAML = REPO_ROOT / "configs" / "photos.yaml"
OVERLAP_DPI = 100
WHITE = 250


# ------------------------------------------------------------------------- layout


def test_every_trifold_panel_has_four_non_collinear_markers(photos_cfg: PhotosConfig) -> None:
    p = photos_cfg.printset
    for panel in PANEL_NAMES:
        centres = [(m.x, m.y) for m in p.markers if p.panel_of(m.y) == panel]
        assert len(centres) >= 4, panel
        assert non_collinear(centres), panel
    # and no marker crosses a crease
    for m in p.markers:
        _, y0, _, y1 = p.marker_rect_in(m)
        assert p.panel_of(y0) == p.panel_of(y1) == p.panel_of(m.y), m.name


def test_collinear_helper() -> None:
    assert not non_collinear([(0, 0), (1, 0), (2, 0), (3, 0)])
    assert non_collinear([(0, 0), (1, 0), (0, 1), (1, 1)])


def _raw() -> dict[str, Any]:
    data = yaml.safe_load(PHOTOS_YAML.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _marker(raw: dict[str, Any], mid: int, **update: float) -> None:
    raw["printset"]["markers"][mid].update(update)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda r: _marker(r, 3, y=3.66), "too close to the crease"),
        (lambda r: _marker(r, 13, x=1.2), "notice content"),
        (lambda r: _marker(r, 0, x=0.2), "outside the printable area"),
        (lambda r: _marker(r, 1, x=2.55), "overlaps qr top"),
        (lambda r: r["printset"]["markers"][1].update(id=0), "marker ids must be"),
        (
            lambda r: r["printset"].update(
                markers=[m for m in r["printset"]["markers"] if m["id"] not in (4, 5)]
            ),
            "marker ids must be",
        ),
        (lambda r: r["printset"].update(min_markers_per_panel=6), "trifold panel 'top' has 5"),
        (lambda r: r["capture"]["conditions"].reverse(), "destructive conditions"),
        (
            lambda r: r["calibration"].update(thresholds_calibrated=True, photo_ids=[]),
            "needs the calibration photo_ids",
        ),
        (lambda r: r["calibration"].update(photo_ids=["IMG_0001"]), "ph_<12 hex>"),
        (lambda r: r["provenance"].update(source="user_uploads"), "Input should be"),
        (lambda r: r["ingest"].update(min_markers=2), "greater than or equal to 3"),
    ],
)
def test_invalid_photo_configs(tmp_path: Path, mutate: Any, message: str) -> None:
    raw = copy.deepcopy(_raw())
    mutate(raw)
    bad = tmp_path / "photos.yaml"
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ConfigError, match=message):
        load_photos_config(bad, root=REPO_ROOT)


def test_middle_panel_without_side_markers_is_rejected(tmp_path: Path) -> None:
    raw = copy.deepcopy(_raw())
    for m in raw["printset"]["markers"]:
        if m["name"].endswith("mid_2"):
            m["y"] = 8.0  # move both into the bottom panel
    bad = tmp_path / "photos.yaml"
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ConfigError, match="trifold panel 'middle' has 2 marker"):
        load_photos_config(bad, root=REPO_ROOT)


# ------------------------------------------------------------------------- payload & bits


def test_payload_round_trip_and_rejections() -> None:
    p = Payload("0123abcd", "s0-000007", 1, 2)
    text = p.encode()
    assert decode_payload(text) == p
    assert len(text) < 42  # fits QR version 3-M
    corrupted = text[:-1] + ("0" if text[-1] != "0" else "1")
    with pytest.raises(PayloadError, match="checksum mismatch"):
        decode_payload(corrupted)
    with pytest.raises(PayloadError, match="checksum mismatch"):
        decode_payload(text.replace("S0-000007", "S0-000008"))
    with pytest.raises(PayloadError, match="not recognised"):
        decode_payload("hello")
    with pytest.raises(PayloadError, match="out of range"):
        decode_payload(Payload("0123abcd", "s0-000007", 2, 2).encode())


def test_marker_and_qr_bits() -> None:
    patterns = {marker_bits("DICT_4X4_50", i).tobytes() for i in range(14)}
    assert len(patterns) == 14
    bits = marker_bits("DICT_4X4_50", 0)
    assert bits.shape == (6, 6)
    assert bits[0].all()  # black border
    assert bits[-1].all()
    text = Payload("0123abcd", "s1-000002", 0, 1).encode()
    qr = qr_bits(text)
    img = np.kron(~qr, np.ones((8, 8), dtype=bool)).astype(np.uint8) * 255
    decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(np.pad(img, 16, constant_values=255))
    assert decoded == text


# ------------------------------------------------------------------------- print mode


def test_printset_files_and_structure(
    printset: PrintsetResult, print_records: list[PrintNotice]
) -> None:
    for name in (PRINTSET_PDF, PRINT_GT_FILE, MANIFEST_FILE, CHECKLIST_FILE):
        assert (printset.out / name).is_file()
    assert printset.notices == PRINTSET_N
    assert {r.layout for r in print_records} == {
        "layout_a_letter",
        "layout_b_summary_box",
        "layout_c_prefilled_form",
        "layout_d_action_table",
        "layout_e_two_column",
        "layout_f_staggered_table",
    }
    sheets = [s.sheet for r in print_records for s in r.sheets]
    assert sheets == list(range(1, printset.sheets + 1))
    with open_pdf((printset.out / PRINTSET_PDF).read_bytes()) as doc:
        assert doc.page_count == printset.sheets
    for r in print_records:
        for s in r.sheets:
            assert len(s.markers) == 14
            assert {m.panel for m in s.markers} == {"top", "middle", "bottom"}
            for q in s.qr:
                payload = decode_payload(q.payload)
                assert (payload.notice_id, payload.page, payload.pages) == (
                    r.notice.notice_id,
                    s.page,
                    r.notice.page_count,
                )
                # never any personal field in the QR
                assert r.notice.recipient.name.text not in q.payload
                assert all(a.text not in q.payload for a in r.notice.recipient.address_lines)


def test_printset_notices_equal_a_normal_2a_run(
    data_cfg: DataConfig, printset: PrintsetResult, tmp_path: Path
) -> None:
    normal = generate_run(data_cfg, n=PRINTSET_N, seed=0, out=tmp_path / "normal")
    inside = printset.out / NOTICES_DIR
    assert (inside / GROUND_TRUTH_FILE).read_bytes() == (
        normal.out / GROUND_TRUTH_FILE
    ).read_bytes()
    for pdf in sorted((normal.out / "pdf").glob("*.pdf")):
        assert (inside / "pdf" / pdf.name).read_bytes() == pdf.read_bytes()


def test_printset_is_deterministic(
    data_cfg: DataConfig, photos_cfg: PhotosConfig, printset: PrintsetResult, tmp_path: Path
) -> None:
    again = build_printset(data_cfg, photos_cfg, n=PRINTSET_N, seed=0, out=tmp_path / "again")
    assert again.printset_id == printset.printset_id
    for name in (PRINTSET_PDF, PRINT_GT_FILE, MANIFEST_FILE, CHECKLIST_FILE):
        assert (again.out / name).read_bytes() == (printset.out / name).read_bytes(), name


def test_printset_refuses_foreign_or_existing_output(
    data_cfg: DataConfig, photos_cfg: PhotosConfig, tmp_path: Path
) -> None:
    foreign = tmp_path / "mine"
    foreign.mkdir()
    (foreign / "notes.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(PrintsetError, match="not empty"):
        build_printset(data_cfg, photos_cfg, n=1, seed=0, out=foreign)
    with pytest.raises(PrintsetError, match="does not look like a printset"):
        build_printset(data_cfg, photos_cfg, n=1, seed=0, out=foreign, overwrite=True)
    assert (foreign / "notes.txt").read_text(encoding="utf-8") == "keep"


def _zone_pixels(
    img: np.ndarray, rect_pt: tuple[float, float, float, float], pad_pt: float
) -> np.ndarray:
    k = OVERLAP_DPI / POINTS_PER_IN
    x0, y0, x1, y1 = rect_pt
    return img[
        max(0, int((y0 - pad_pt) * k)) : int((y1 + pad_pt) * k) + 1,
        max(0, int((x0 - pad_pt) * k)) : int((x1 + pad_pt) * k) + 1,
    ]


def _zones(sheet: Sheet) -> list[tuple[float, float, float, float]]:
    zones = [
        (
            min(p[0] for p in m.corners_pt),
            min(p[1] for p in m.corners_pt),
            max(p[0] for p in m.corners_pt),
            max(p[1] for p in m.corners_pt),
        )
        for m in sheet.markers
    ]
    return zones + [q.rect_pt for q in sheet.qr] + [sheet.footer_rect_pt]


def test_fiducials_never_overlap_notice_content_on_any_layout(
    photos_cfg: PhotosConfig, printset: PrintsetResult, print_records: list[PrintNotice]
) -> None:
    """Rasterise each sheet's notice content alone: every fiducial zone, widened by the
    clearance, must be blank paper. Covers all 6 layouts and their second pages."""
    place = print_records[0].placement
    pad = photos_cfg.printset.content_clearance_in * POINTS_PER_IN
    checked = 0
    for record in print_records:
        notice_pdf = printset.out / NOTICES_DIR / record.notice.pdf_path
        with open_pdf(notice_pdf.read_bytes()) as source:
            for sheet in record.sheets:
                doc = pdfops.new_document()
                page = pdfops.new_page(doc, 612, 792)
                rect = (place.tx, place.ty, 612 - place.tx, 792 - place.ty)
                pdfops.show_page(page, rect, source, sheet.page)
                img = pdfops.rasterize(page, OVERLAP_DPI)
                assert img.min() < WHITE  # the notice did render
                for zone in _zones(sheet):
                    assert _zone_pixels(img, zone, pad).min() >= WHITE, (
                        record.layout,
                        sheet.page,
                        zone,
                    )
                checked += 1
    assert checked == sum(len(r.sheets) for r in print_records)


def test_fiducials_are_actually_printed(
    printset: PrintsetResult, print_records: list[PrintNotice]
) -> None:
    with open_pdf((printset.out / PRINTSET_PDF).read_bytes()) as doc:
        img = pdfops.rasterize(doc[0], OVERLAP_DPI)
    for zone in _zones(print_records[0].sheets[0])[:-1]:
        assert _zone_pixels(img, zone, 0).min() < 50


def test_checklist_assignment(photos_cfg: PhotosConfig, print_records: list[PrintNotice]) -> None:
    conditions = photos_cfg.capture.conditions
    # a full-size printset: 7 copies of the 6 notices with renumbered sheets (77 sheets)
    big: list[PrintNotice] = []
    sheet_no = 0
    for copy_no in range(7):
        for r in print_records:
            sheets = []
            for s in r.sheets:
                sheet_no += 1
                sheets.append(s.model_copy(update={"sheet": sheet_no}))
            notice = r.notice.model_copy(update={"notice_id": f"s{copy_no}-{r.notice.index:06d}"})
            big.append(r.model_copy(update={"notice": notice, "sheets": tuple(sheets)}))
    plan = assign_sheets(big, conditions)
    assert not plan.second_copy
    destructive = {c.name for c in conditions if c.destructive}
    used_destructive = [s.sheet for name in destructive for s in plan.sheets[name]]
    used_other = {
        s.sheet for name, refs in plan.sheets.items() if name not in destructive for s in refs
    }
    assert len(used_destructive) == len(set(used_destructive))  # each damaged sheet once
    assert not set(used_destructive) & used_other  # damaged sheets used nowhere else
    for c in conditions:
        refs = plan.sheets[c.name]
        if not c.destructive:
            assert len(refs) == c.photos
            assert {r.layout for r in refs} == {r.layout for r in print_records}
    assert any(s.page == 1 for refs in plan.sheets.values() for s in refs)  # page-2 sheets used
    small = assign_sheets(print_records[:1], conditions)
    assert small.second_copy
