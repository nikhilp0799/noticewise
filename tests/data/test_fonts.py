"""No tofu: every character the generator prints exists in the committed font that draws it."""

from __future__ import annotations

import random
from collections import defaultdict
from pathlib import Path

import pytest
from typer.testing import CliRunner

from noticewise.cli import app
from noticewise.data.config import DataConfig
from noticewise.data.fakes import derive_seed, draw_name
from noticewise.data.fonts import (
    CJK_CHARS_RELPATH,
    CJK_FAMILY,
    CJK_SUBSET_RELPATH,
    EMBEDDED_FONT_FILES,
    cjk_chars_in,
    font_cmap,
    is_cjk,
    missing_glyphs,
    subset_cjk_font,
    template_files,
)
from noticewise.data.generate import RunResult
from noticewise.data.locate import open_pdf, page_rawdict
from noticewise.data.schema import Notice

LATIN_FACES = ("NW-Sans", "NW-Sans-Bold", "NW-Serif", "NW-Serif-Bold", "NW-Mono", "NW-Mono-Bold")
NAME_SAMPLES_PER_SOURCE = 300


def _fonts_dir(cfg: DataConfig) -> Path:
    return cfg.templates_dir / "_fonts"


def test_every_rendered_character_is_in_the_font_that_drew_it(
    data_cfg: DataConfig, session_run: RunResult, session_notices: list[Notice]
) -> None:
    cmaps = {
        name: font_cmap(_fonts_dir(data_cfg) / path) for name, path in EMBEDDED_FONT_FILES.items()
    }
    drawn: dict[str, set[str]] = defaultdict(set)
    for notice in session_notices:
        with open_pdf((session_run.out / notice.pdf_path).read_bytes()) as doc:
            for page in doc:
                for block in page_rawdict(page)["blocks"]:
                    for line in block.get("lines", []):
                        for span in line["spans"]:
                            drawn[span["font"]].update(c["c"] for c in span["chars"])
    unknown = sorted(set(drawn) - set(cmaps))
    assert not unknown, f"text drawn with fonts that are not committed: {unknown}"
    for font, chars in drawn.items():
        text = "".join(chars)
        assert "�" not in text
        assert missing_glyphs(text, cmaps[font]) == "", font
    # The boilerplate exercises every script: Latin, Vietnamese, CJK and Arabic.
    assert {"NW-CJK", "NW-Arabic"} <= set(drawn)


def test_every_name_source_renders_in_every_latin_face(data_cfg: DataConfig) -> None:
    cmaps = {
        face: font_cmap(_fonts_dir(data_cfg) / EMBEDDED_FONT_FILES[face]) for face in LATIN_FACES
    }
    for source in data_cfg.recipient_names:
        if source.kind == "lists":
            names = [*source.given, *source.family]
        else:
            names = [
                draw_name(random.Random(i), derive_seed(9, i), (source,))[0]  # noqa: S311
                for i in range(NAME_SAMPLES_PER_SOURCE)
            ]
        text = "".join(names)
        for face, cmap in cmaps.items():
            assert missing_glyphs(text, cmap) == "", (source.locale, face)


def test_name_sources_include_accented_characters(data_cfg: DataConfig) -> None:
    lists = "".join(n for s in data_cfg.recipient_names for n in (*s.given, *s.family))
    assert {"ễ", "ư", "ạ", "Đ", "é", "è"} <= set(lists)


def test_cjk_subset_is_current_and_complete(data_cfg: DataConfig) -> None:
    fonts = _fonts_dir(data_cfg)
    template_chars = cjk_chars_in(template_files(data_cfg.templates_dir))
    assert template_chars, "the Chinese tagline should use CJK characters"
    recorded = (fonts / CJK_CHARS_RELPATH).read_text(encoding="utf-8").strip()
    assert recorded == template_chars, (
        "template CJK text changed: run `noticewise data subset-cjk-font <NotoSansSC[wght].ttf>`"
    )
    assert missing_glyphs(template_chars, font_cmap(fonts / CJK_SUBSET_RELPATH)) == ""


def test_subset_is_deterministic_and_renamed(data_cfg: DataConfig, tmp_path: Path) -> None:
    source = _fonts_dir(data_cfg) / CJK_SUBSET_RELPATH
    first, second = tmp_path / "a.ttf", tmp_path / "b.ttf"
    subset_cjk_font(source, first, "中文")
    subset_cjk_font(source, second, "中文")
    assert first.read_bytes() == second.read_bytes()
    cmap = font_cmap(first)
    assert missing_glyphs("中文", cmap) == ""
    assert ord("免") not in cmap  # only the requested characters were kept
    from fontTools.ttLib import TTFont

    with TTFont(first) as font:
        families = {r.toUnicode() for r in font["name"].names if r.nameID == 1}
    assert families == {CJK_FAMILY}


def test_is_cjk() -> None:
    assert is_cjk("中")
    assert is_cjk("\uff0c")  # full-width comma
    assert not is_cjk("a")
    assert not is_cjk("ễ")
    assert not is_cjk("ع")


def test_subset_cli(data_cfg: DataConfig, tmp_path: Path) -> None:
    source = _fonts_dir(data_cfg) / CJK_SUBSET_RELPATH
    result = CliRunner().invoke(
        app, ["data", "subset-cjk-font", str(source), "--fonts-dir", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    assert (tmp_path / CJK_SUBSET_RELPATH).is_file()
    written = (tmp_path / CJK_CHARS_RELPATH).read_text(encoding="utf-8").strip()
    assert written == cjk_chars_in(template_files(data_cfg.templates_dir))


@pytest.mark.parametrize("face", sorted(EMBEDDED_FONT_FILES))
def test_every_committed_font_file_exists(data_cfg: DataConfig, face: str) -> None:
    assert (_fonts_dir(data_cfg) / EMBEDDED_FONT_FILES[face]).is_file()
