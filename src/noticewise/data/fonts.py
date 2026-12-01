"""Committed fonts: glyph coverage checks and the CJK subset.

The templates use only fonts committed under ``data/templates/_fonts/`` (see FONTS.md).
Chinese needs a CJK font, but the upstream Noto Sans SC file is 17 MB, so a subset holding
only the CJK characters the templates use is committed instead. When template text changes,
rebuild it with ``noticewise data subset-cjk-font <path to NotoSansSC[wght].ttf>``; a test
fails until that is done.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Final

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

# CJK punctuation, CJK ideographs (incl. extension A) and full-width forms.
CJK_RANGES: Final = ((0x3000, 0x303F), (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xFF00, 0xFFEF))
CJK_WEIGHT: Final = 400.0
CJK_FAMILY: Final = "NW CJK Subset"
CJK_POSTSCRIPT: Final = "NWCJKSubset-Regular"
CJK_SUBSET_RELPATH: Final = Path("notosanssc") / "NWCJKSubset-Regular.ttf"
CJK_CHARS_RELPATH: Final = Path("notosanssc") / "SUBSET_CHARS.txt"
# name IDs: 1 family, 3 unique ID, 4 full name, 6 PostScript name, 16/17 typographic names.
_RENAMED_IDS: Final = {1: CJK_FAMILY, 3: CJK_POSTSCRIPT, 4: CJK_FAMILY, 6: CJK_POSTSCRIPT}
_DROPPED_IDS: Final = (16, 17)
TEMPLATE_SUFFIXES: Final = (".j2", ".html", ".yaml")
# Name each committed font gets inside a rendered PDF (from base.css @font-face) -> its file
# under _fonts/. Used to check that every drawn character exists in the font that drew it.
EMBEDDED_FONT_FILES: Final = {
    "NW-Sans": Path("bevietnampro/BeVietnamPro-Regular.ttf"),
    "NW-Sans-Bold": Path("bevietnampro/BeVietnamPro-Bold.ttf"),
    "NW-Serif": Path("noticiatext/NoticiaText-Regular.ttf"),
    "NW-Serif-Bold": Path("noticiatext/NoticiaText-Bold.ttf"),
    "NW-Mono": Path("ibmplexmono/IBMPlexMono-Regular.ttf"),
    "NW-Mono-Bold": Path("ibmplexmono/IBMPlexMono-Bold.ttf"),
    "NW-Arabic": Path("tajawal/Tajawal-Regular.ttf"),
    "NW-Arabic-Bold": Path("tajawal/Tajawal-Bold.ttf"),
    "NW-CJK": CJK_SUBSET_RELPATH,
}


def is_cjk(char: str) -> bool:
    code = ord(char)
    return any(low <= code <= high for low, high in CJK_RANGES)


def cjk_chars_in(paths: Iterable[Path]) -> str:
    """Sorted, de-duplicated CJK characters found in the given text files."""
    found: set[str] = set()
    for path in paths:
        found.update(c for c in path.read_text(encoding="utf-8") if is_cjk(c))
    return "".join(sorted(found))


def template_files(templates_dir: Path) -> list[Path]:
    return sorted(
        p
        for p in templates_dir.rglob("*")
        if p.is_file() and p.suffix in TEMPLATE_SUFFIXES and "_fonts" not in p.parts
    )


def font_cmap(path: Path) -> frozenset[int]:
    """Code points the font has a glyph for."""
    with TTFont(path, lazy=True) as font:
        cmap: dict[int, str] = font.getBestCmap()
    return frozenset(cmap)


def missing_glyphs(text: str, cmap: frozenset[int]) -> str:
    """Characters of ``text`` (whitespace excluded) the font cannot draw, sorted."""
    return "".join(sorted({c for c in text if not c.isspace() and ord(c) not in cmap}))


def subset_cjk_font(source: Path, dest: Path, chars: str) -> None:
    """Instance ``source`` at weight 400, keep only ``chars``, rename it, save to ``dest``.

    The output is deterministic (no timestamp update), so rebuilding from the same upstream
    file and characters gives the same bytes.
    """
    font = TTFont(source)
    if "fvar" in font:
        instanced: TTFont = instancer.instantiateVariableFont(font, {"wght": CJK_WEIGHT})
        font = instanced
    options = subset.Options()
    options.name_IDs = ["*"]
    options.notdef_outline = True
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(text=chars)
    subsetter.subset(font)
    names = font["name"]
    for record in list(names.names):
        if record.nameID in _DROPPED_IDS:
            names.removeNames(nameID=record.nameID)
        elif record.nameID in _RENAMED_IDS:
            record.string = _RENAMED_IDS[record.nameID]
    dest.parent.mkdir(parents=True, exist_ok=True)
    font.recalcTimestamp = False
    font.save(dest)
