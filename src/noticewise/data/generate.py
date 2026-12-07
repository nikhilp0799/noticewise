"""Generate a run of synthetic notices: PDFs, PNGs, ``ground_truth.jsonl`` and a manifest.

Notice ``i`` depends only on ``(run seed, i)``, the config, the templates and the fonts, so
``--n 10`` produces exactly the first 10 notices of ``--n 200``. Notice types are assigned
round-robin and layouts round-robin within a type, which keeps template counts balanced.
"""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any, Final

import jinja2

from noticewise import __version__
from noticewise.config import ConfigError
from noticewise.data.config import (
    FONTS_DIR,
    SHARED_DIR,
    DataConfig,
    LayoutConfig,
    RequiredField,
    discover_layouts,
    hash_tree,
    load_layout_config,
)
from noticewise.data.consistency import ConsistencyError, check_notice
from noticewise.data.fakes import derive_seed, draw_values
from noticewise.data.locate import LocatedBox, anchors_from_pages, locate_fields, open_pdf
from noticewise.data.render import (
    PrintedField,
    build_printed_fields,
    make_environment,
    render_notice,
)
from noticewise.data.schema import HouseholdRules, Notice

GROUND_TRUTH_FILE: Final = "ground_truth.jsonl"
MANIFEST_FILE: Final = "manifest.json"
PDF_DIR: Final = "pdf"
PNG_DIR: Final = "png"
LIBRARIES: Final = ("weasyprint", "pymupdf", "faker", "jinja2", "pydantic")
RECIPIENT_KEYS: Final = ("recipient_name", "ssn")
LIST_KEY_PREFIXES: Final = {
    "address_lines": "address_line.",
    "requested_documents": "requested_document.",
    "page_numbers": "page_number.",
}


class GenerationError(Exception):
    """The run could not be generated (bad output directory, missing required field, …)."""


@dataclass(frozen=True)
class Layout:
    notice_type: str
    layout_id: str
    config: LayoutConfig
    version: str

    @property
    def template_id(self) -> str:
        return f"{self.notice_type}/{self.layout_id}"


@dataclass(frozen=True)
class RunResult:
    out: Path
    notices: int
    pages: int
    manifest: dict[str, Any]


def notice_id(seed: int, index: int) -> str:
    return f"s{seed}-{index:06d}"


def default_run_id(notice_types: Sequence[str], seed: int, n: int, config_sha: str) -> str:
    types = "+".join(notice_types)
    return f"{types}-s{seed}-n{n}-{config_sha[:8]}"


def load_layouts(cfg: DataConfig, notice_types: Sequence[str]) -> dict[str, list[Layout]]:
    shared = (cfg.templates_dir / SHARED_DIR, cfg.templates_dir / FONTS_DIR)
    layouts: dict[str, list[Layout]] = {}
    for notice_type in notice_types:
        layouts[notice_type] = []
        for layout_id in discover_layouts(cfg.templates_dir, notice_type):
            layout_dir = cfg.templates_dir / notice_type / layout_id
            layouts[notice_type].append(
                Layout(
                    notice_type,
                    layout_id,
                    load_layout_config(layout_dir),
                    hash_tree(layout_dir, *shared),
                )
            )
    return layouts


def _check_required(
    required: tuple[RequiredField, ...],
    printed: dict[str, PrintedField],
    located: dict[str, list[LocatedBox]],
    where: str,
) -> None:
    missing: list[str] = []
    for name in required:
        prefix = LIST_KEY_PREFIXES.get(name)
        keys = [k for k in printed if k.startswith(prefix)] if prefix else [name]
        missing.extend(k for k in keys if k not in located)
    if missing:
        raise GenerationError(f"{where}: required fields not printed: {sorted(missing)}")


# Where each printed-field kind goes in the Notice, and which extra attributes it carries.
_SECTION_BY_KIND: Final = {
    "date": "dates",
    "id": "ids",
    "money": "amounts",
    "quantity": "quantities",
    "phone": "phones",
    "text": "texts",
    "document": "requested_documents",
}


def _field_record(pf: PrintedField, boxes: list[dict[str, Any]]) -> dict[str, Any]:
    record: dict[str, Any] = {"text": pf.text, "value": pf.value, "boxes": boxes}
    if pf.kind == "document":
        record["kind"] = pf.doc_kind
    else:
        record["role"] = pf.role
    if pf.kind == "money":
        record["label"] = pf.label
    if pf.item is not None:
        record["item"] = pf.item
    return record


def build_notice(
    *,
    index: int,
    run_seed: int,
    seed: int,
    layout: Layout,
    language: str,
    printed: dict[str, PrintedField],
    located: dict[str, list[LocatedBox]],
    page_count: int,
    deadline_type: str,
    household_rules: HouseholdRules | None = None,
) -> Notice:
    """Assemble and validate a :class:`Notice` from the fields that were actually printed.

    Records are built as plain data and validated in one go by ``Notice.model_validate``,
    so every schema rule (roles, SSN and phone ranges, date ordering, …) applies.
    """
    nid = notice_id(run_seed, index)
    sections: dict[str, list[dict[str, Any]]] = {s: [] for s in _SECTION_BY_KIND.values()}
    recipient: dict[str, Any] = {"address_lines": [], "ssn": None}
    for key, pf in sorted(printed.items(), key=lambda item: _key_order(item[0])):
        if key not in located:
            continue
        boxes = [
            {
                "page": b.page,
                "occurrence": b.occurrence,
                "x0": b.rect[0],
                "y0": b.rect[1],
                "x1": b.rect[2],
                "y1": b.rect[3],
            }
            for b in located[key]
        ]
        record = _field_record(pf, boxes)
        if pf.kind == "ssn":
            recipient["ssn"] = record
        elif pf.role == "recipient_name":
            recipient["name"] = record
        elif pf.role == "address_line":
            recipient["address_lines"].append(record)
        else:
            sections[_SECTION_BY_KIND[pf.kind]].append(record)
    return Notice.model_validate(
        {
            "notice_id": nid,
            "index": index,
            "seed": seed,
            "notice_type": layout.notice_type,
            "template_id": layout.template_id,
            "template_version": layout.version,
            "language": language,
            "page_count": page_count,
            "pdf_path": f"{PDF_DIR}/{nid}.pdf",
            "png_paths": [f"{PNG_DIR}/{nid}_p{p}.png" for p in range(page_count)],
            "recipient": recipient,
            "fields": {"deadline_type": deadline_type, **sections},
            "household_rules": household_rules,
        }
    )


def _key_order(key: str) -> tuple[str, int]:
    """Sort list keys numerically (``address_line.10`` after ``address_line.9``)."""
    base, _, number = key.partition(".")
    return (base, int(number) if number else -1)


@dataclass(frozen=True)
class GeneratedNotice:
    notice: Notice
    pdf: bytes
    pngs: list[bytes]


def generate_notice(
    cfg: DataConfig,
    env: jinja2.Environment,
    layout: Layout,
    *,
    run_seed: int,
    index: int,
) -> GeneratedNotice:
    """Draw, render, locate and validate one notice. Raises on any ambiguity."""
    spec = cfg.notice_types[layout.notice_type]
    seed = derive_seed(run_seed, index)
    values = draw_values(seed, cfg, layout.notice_type, staggered=layout.config.staggered_deadlines)
    printed = build_printed_fields(values, layout.config)
    nid = notice_id(run_seed, index)
    rendered = render_notice(
        env,
        cfg.templates_dir,
        layout.notice_type,
        layout.layout_id,
        layout.config,
        values,
        printed,
        dpi=cfg.render.dpi,
        identifier_seed=f"{nid}:{seed}:{layout.version}",
    )
    where = f"{nid} ({layout.template_id})"
    if rendered.page_count != layout.config.pages:
        raise GenerationError(
            f"{where}: rendered {rendered.page_count} page(s), "
            f"layout declares {layout.config.pages}"
        )
    anchors = anchors_from_pages(rendered.page_anchors)
    with open_pdf(rendered.pdf) as doc:
        located = locate_fields(
            doc, anchors, {k: v.text for k, v in printed.items()}, cfg.render.anchor_tolerance_pt
        )
    _check_required(spec.required_fields, printed, located, where)
    notice = build_notice(
        index=index,
        run_seed=run_seed,
        seed=seed,
        layout=layout,
        language=spec.languages[0],
        printed=printed,
        located=located,
        page_count=rendered.page_count,
        deadline_type=values.deadline_type,
        household_rules=values.household_rules,
    )
    try:
        check_notice(notice, spec.household)
    except ConsistencyError as exc:
        raise GenerationError(str(exc)) from exc
    return GeneratedNotice(notice, rendered.pdf, rendered.pngs)


def _prepare_out(out: Path, overwrite: bool) -> None:
    if out.exists() and any(out.iterdir()):
        if not overwrite:
            raise GenerationError(f"{out} is not empty; pass --overwrite to replace a previous run")
        if not (out / MANIFEST_FILE).is_file():
            raise GenerationError(
                f"refusing to overwrite {out}: it has no {MANIFEST_FILE}, so it does not look "
                "like a previous generator run"
            )
        shutil.rmtree(out)
    (out / PDF_DIR).mkdir(parents=True, exist_ok=True)
    (out / PNG_DIR).mkdir(parents=True, exist_ok=True)


def _font_hashes(templates_dir: Path) -> dict[str, str]:
    fonts = templates_dir / FONTS_DIR
    return {
        p.relative_to(fonts).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(fonts.rglob("*.ttf"))
    }


def generate_run(
    cfg: DataConfig,
    *,
    n: int,
    seed: int,
    out: Path,
    notice_types: Sequence[str] | None = None,
    overwrite: bool = False,
) -> RunResult:
    """Generate ``n`` notices into ``out``. See the module docstring for determinism rules."""
    if n < 1:
        raise GenerationError("n must be at least 1")
    types = sorted(notice_types) if notice_types else sorted(cfg.notice_types)
    unknown = [t for t in types if t not in cfg.notice_types]
    if unknown:
        raise ConfigError(
            f"unknown notice type(s) {unknown}; configured: {sorted(cfg.notice_types)}"
        )
    layouts = load_layouts(cfg, types)
    env = make_environment(cfg.templates_dir)
    _prepare_out(out, overwrite)

    template_counts: Counter[str] = Counter()
    pages = 0
    lines: list[str] = []
    for index in range(n):
        notice_type = types[index % len(types)]
        type_layouts = layouts[notice_type]
        layout = type_layouts[(index // len(types)) % len(type_layouts)]
        generated = generate_notice(cfg, env, layout, run_seed=seed, index=index)
        notice = generated.notice
        (out / notice.pdf_path).write_bytes(generated.pdf)
        for png_path, png in zip(notice.png_paths, generated.pngs, strict=True):
            (out / png_path).write_bytes(png)
        lines.append(notice.model_dump_json())
        template_counts[layout.template_id] += 1
        pages += notice.page_count

    ground_truth = "".join(f"{line}\n" for line in lines).encode("utf-8")
    (out / GROUND_TRUTH_FILE).write_bytes(ground_truth)
    manifest: dict[str, Any] = {
        "generator": "noticewise.data.generate",
        "noticewise_version": __version__,
        "seed": seed,
        "n": n,
        "notice_types": types,
        "config_sha256": cfg.sha256(),
        "dpi": cfg.render.dpi,
        "templates": {
            layout.template_id: {
                "version": layout.version,
                "pages": layout.config.pages,
                "count": template_counts[layout.template_id],
            }
            for type_layouts in layouts.values()
            for layout in type_layouts
        },
        "counts": {"notices": n, "pages": pages},
        "fonts_sha256": _font_hashes(cfg.templates_dir),
        # Every dataset carries the provenance of its tagline translations.
        "tagline_translations": cfg.tagline_translations.model_dump(mode="json"),
        "libraries": {
            "python": platform.python_version(),
            **{lib: version(lib) for lib in LIBRARIES},
        },
        "ground_truth_sha256": hashlib.sha256(ground_truth).hexdigest(),
    }
    (out / MANIFEST_FILE).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return RunResult(out, n, pages, manifest)
