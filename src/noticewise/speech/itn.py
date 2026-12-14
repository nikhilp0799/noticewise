"""Spoken to written (inverse text normalisation) and entity extraction, English and Spanish.

``normalize_spoken`` turns number words into digits (``noticewise.speech.numbers``) and
spelled letter names into letters. The extractors then find the values of one kind in a
normalised transcript, in the forms people say them:

- **dates:** "December 4 2026", "the 4 of December, 2026", "4 December 2026",
  "12/4/2026" and "12 4 2026" (month first in English); "4 de diciembre de 2026",
  "4/12/2026" and "4 12 2026" (day first in Spanish); ISO dates in either language. A date
  without a year is returned with ``year=None``;
- **amounts:** "$1,650.00", "1650 dollars and 63 cents", "1650 dólares con 63 centavos",
  "1650.63";
- **phone numbers:** all the digits of the text, when there are 10 (or 11 starting with 1);
- **ids** (case numbers): the run of letter groups and digit groups that ends with the last
  digit, so "my case number is W M R N 18071659" gives "WMRN18071659".

``score_entity`` compares the values found with the truth after the 2C normalisers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final, Literal

from noticewise.evals.answers import InvalidAnswerError, normalize_id, normalize_phone
from noticewise.speech.numbers import Lang, fold, read_numbers
from noticewise.speech.schema import EntityKind
from noticewise.speech.verbalize import MONTHS

EntityOutcome = Literal["correct", "wrong", "ambiguous", "missed"]
ENTITY_OUTCOMES: Final[tuple[EntityOutcome, ...]] = ("correct", "wrong", "ambiguous", "missed")

_MONTH_NUMBER: Final = {
    **{fold(m): i + 1 for lang in MONTHS for i, m in enumerate(MONTHS[lang])},
    **{fold(m[:3]): i + 1 for i, m in enumerate(MONTHS["en"])},
    "sept": 9,
    "setiembre": 9,
}
_MONTH_ALT: Final = "|".join(sorted(_MONTH_NUMBER, key=len, reverse=True))
_SUFFIX: Final = r"(?:st|nd|rd|th|º|°)?"
_YEAR: Final = r"(\d{4})"

_LETTER_NAMES: Final = {
    "en": {"double u": "W", "double-u": "W", "zed": "Z", "zee": "Z"},
    "es": {
        "uve doble": "W",
        "doble uve": "W",
        "doble ve": "W",
        "doble u": "W",
        "ve chica": "V",
        "ve corta": "V",
        "be larga": "B",
        "be grande": "B",
        "eme": "M",
        "ene": "N",
        "ere": "R",
        "erre": "R",
        "efe": "F",
        "ele": "L",
        "ese": "S",
        "jota": "J",
        "zeta": "Z",
        "equis": "X",
        "hache": "H",
        "cu": "Q",
    },
}


@dataclass(frozen=True)
class SpokenDate:
    year: int | None
    month: int
    day: int

    def iso(self) -> str | None:
        if self.year is None:
            return None
        return date(self.year, self.month, self.day).isoformat()


def _letters(text: str, lang: Lang) -> str:
    out = text
    for name, letter in sorted(_LETTER_NAMES[lang].items(), key=lambda kv: -len(kv[0])):
        out = re.sub(rf"(?i)(?<![\w]){re.escape(name)}(?![\w])", letter, out)
    return out


def normalize_spoken(text: str, lang: Lang, *, dates: bool = False) -> str:
    """Digits for number words and letters for spelled letter names."""
    return read_numbers(_letters(text, lang), lang, dates=dates)


# ------------------------------------------------------------------------- dates


def _valid(y: int | None, m: int, d: int) -> SpokenDate | None:
    try:
        date(y if y is not None else 2000, m, d)  # 2000 is a leap year: 29 Feb is valid
    except ValueError:
        return None
    return SpokenDate(y, m, d)


def _date_patterns(lang: Lang) -> list[tuple[re.Pattern[str], str]]:
    month = rf"({_MONTH_ALT})\.?"
    day = rf"(\d{{1,2}}){_SUFFIX}"
    sep = r"[\s,]*"
    common = [
        (re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)"), "ymd"),
    ]
    if lang == "en":
        return [
            *common,
            (re.compile(rf"\b{month}{sep}(?:the\s+)?{day}(?:{sep}{_YEAR})?(?!\d)"), "mdy_name"),
            (re.compile(rf"(?<!\d){day}\s+(?:of\s+)?{month}(?:{sep}{_YEAR})?(?!\d)"), "dmy_name"),
            (
                re.compile(
                    r"(?<![\d/])(\d{1,2})\s*[/\-.\s]\s*(\d{1,2})\s*[,/\-.\s]\s*(\d{4})(?!\d)"
                ),
                "mdy",
            ),
        ]
    return [
        *common,
        (
            re.compile(rf"(?<!\d){day}\s+de\s+{month}(?:\s*(?:de|del|,)\s*{_YEAR})?(?!\d)"),
            "dmy_name",
        ),
        (
            re.compile(r"(?<![\d/])(\d{1,2})\s*[/\-.\s]\s*(\d{1,2})\s*[,/\-.\s]\s*(\d{4})(?!\d)"),
            "dmy",
        ),
    ]


_DATE_PATTERNS: Final = {lang: _date_patterns(lang) for lang in ("en", "es")}


def find_dates(normalized: str, lang: Lang) -> list[SpokenDate]:
    """Distinct dates in a normalised transcript, in order of appearance."""
    text = fold(normalized)
    found: list[tuple[int, SpokenDate]] = []
    taken: list[tuple[int, int]] = []
    for pattern, form in _DATE_PATTERNS[lang]:
        for m in pattern.finditer(text):
            if any(m.start() < e and s < m.end() for s, e in taken):
                continue
            g = m.groups()
            if form == "ymd":
                parsed = _valid(int(g[0]), int(g[1]), int(g[2]))
            elif form == "mdy_name":
                parsed = _valid(int(g[2]) if g[2] else None, _MONTH_NUMBER[g[0]], int(g[1]))
            elif form == "dmy_name":
                parsed = _valid(int(g[2]) if g[2] else None, _MONTH_NUMBER[g[1]], int(g[0]))
            elif form == "mdy":
                parsed = _valid(int(g[2]), int(g[0]), int(g[1]))
            else:  # dmy
                parsed = _valid(int(g[2]), int(g[1]), int(g[0]))
            if parsed is not None:
                found.append((m.start(), parsed))
                taken.append((m.start(), m.end()))
    out: list[SpokenDate] = []
    for _, d in sorted(found, key=lambda x: x[0]):
        if d not in out:
            out.append(d)
    return out


# ------------------------------------------------------------------------- money

_MONEY_PATTERNS: Final = (
    re.compile(r"\$\s*(\d[\d,]*)(?:\.(\d{1,2}))?(?!\d)"),
    re.compile(
        r"(?<![\d.])(\d[\d,]*)(?:\.(\d{1,2}))?\s*(?:us\s+)?(?:dollars?|dolares?|dolar)"
        r"(?:(?:\s+[a-z]+){0,2}?\s*(?:and|y|con)\s*(\d{1,2})\s*(?:cents?|centavos?))?"
    ),
    re.compile(r"(?<![\d.$])(\d[\d,]*)\.(\d{2})(?!\d)"),
)


def find_amounts(normalized: str) -> list[str]:
    """Distinct amounts as 2-decimal strings, in order of appearance."""
    text = fold(normalized)
    found: list[tuple[int, str]] = []
    taken: list[tuple[int, int]] = []
    for pattern in _MONEY_PATTERNS:
        for m in pattern.finditer(text):
            if any(m.start() < e and s < m.end() for s, e in taken):
                continue
            whole = m.group(1).replace(",", "")
            frac = m.group(2)
            value = Decimal(f"{whole}.{frac}") if frac else Decimal(whole)
            said_cents = m.groups()[2] if len(m.groups()) > 2 else None
            if said_cents:
                value += Decimal(int(said_cents)) / 100
            found.append((m.start(), str(value.quantize(Decimal("0.01")))))
            taken.append((m.start(), m.end()))
    out: list[str] = []
    for _, v in sorted(found):
        if v not in out:
            out.append(v)
    return out


# ------------------------------------------------------------------------- phone, id


def find_phones(normalized: str) -> list[str]:
    try:
        return [normalize_phone(normalized)]
    except InvalidAnswerError:
        return []


_ID_TOKEN_RE: Final = re.compile(r"[A-Za-z]+|\d+")


def find_ids(normalized: str) -> list[str]:
    """The id run ending at the last digit group; letters only in upper case or single."""
    tokens = list(_ID_TOKEN_RE.finditer(normalized))
    last_digit = max((i for i, t in enumerate(tokens) if t.group().isdigit()), default=None)
    if last_digit is None:
        return []
    run: list[str] = []
    for t in reversed(tokens[: last_digit + 1]):
        tok = t.group()
        if tok.isdigit() or len(tok) == 1 or (tok.isupper() and len(tok) <= 3):
            run.append(tok)
            continue
        break
    value = normalize_id("".join(reversed(run)))
    return [value]


# ------------------------------------------------------------------------- scoring


def extract(kind: EntityKind, transcript: str, lang: Lang) -> list[str]:
    """Normalised values of ``kind`` in a raw transcript (dates as ISO, or ``--MM-DD`` when no
    year was said)."""
    text = normalize_spoken(transcript, lang)
    if kind == "date":
        found = find_dates(text, lang) or find_dates(
            normalize_spoken(transcript, lang, dates=True), lang
        )
        return [d.iso() or f"--{d.month:02d}-{d.day:02d}" for d in found]
    if kind == "money":
        return find_amounts(text)
    if kind == "phone":
        return find_phones(text)
    return find_ids(text)


def truth_value(kind: EntityKind, value: str, *, year_said: bool = True) -> str:
    """The truth in the form ``extract`` returns."""
    if kind == "date":
        d = date.fromisoformat(value)
        return d.isoformat() if year_said else f"--{d.month:02d}-{d.day:02d}"
    if kind == "money":
        return str(Decimal(value).quantize(Decimal("0.01")))
    if kind == "phone":
        return normalize_phone(value)
    return normalize_id(value)


@dataclass(frozen=True)
class EntityScore:
    outcome: EntityOutcome
    heard: tuple[str, ...]

    @property
    def passed_on_wrong(self) -> bool:
        """A single wrong value: the cascade would act on it."""
        return self.outcome == "wrong"


def score_entity(
    kind: EntityKind, truth: str, transcript: str, lang: Lang, *, year_said: bool = True
) -> EntityScore:
    heard = tuple(extract(kind, transcript, lang))
    gold = truth_value(kind, truth, year_said=year_said)
    if not heard:
        return EntityScore("missed", heard)
    if len(heard) == 1:
        return EntityScore("correct" if heard[0] == gold else "wrong", heard)
    return EntityScore("ambiguous", heard)
