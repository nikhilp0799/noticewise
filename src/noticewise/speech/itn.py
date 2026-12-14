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

**A partial parse never returns a value.** Each extractor must account for every token of
a number phrase of its kind; if it cannot, the reading is ``unparseable`` and carries no
value. Whisper once heard "613 dólares y es con 63 centavos": that is unparseable, not
613.00, because a value passed on is acted on and a wrong one is the dangerous error.

``score_entity`` compares the values found with the truth after the 2C normalisers:
``correct``, ``wrong``, ``ambiguous`` (several values), ``unparseable`` or ``missed``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final, Literal

from noticewise.evals.answers import InvalidAnswerError, normalize_id, normalize_phone
from noticewise.speech.numbers import Lang, fold, read_numbers
from noticewise.speech.schema import EntityKind
from noticewise.speech.verbalize import MONTHS

EntityOutcome = Literal["correct", "wrong", "ambiguous", "unparseable", "missed"]
ENTITY_OUTCOMES: Final[tuple[EntityOutcome, ...]] = (
    "correct",
    "wrong",
    "ambiguous",
    "unparseable",
    "missed",
)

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


# ------------------------------------------------------------------------- readings


@dataclass(frozen=True)
class Reading:
    """What an extractor read: the values, or the number phrases it could not read whole.

    A partial parse never returns a value: if any token of a number phrase of the kind is
    left unexplained, ``values`` is empty and ``unparseable`` holds the phrases. "613
    dólares y es con 63 centavos" is unparseable, never 613.00.
    """

    values: tuple[str, ...] = ()
    unparseable: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.values and self.unparseable:
            raise ValueError("a reading with an unparseable phrase carries no value")

    @classmethod
    def of(cls, values: Sequence[str], unparseable: Sequence[str]) -> Reading:
        if unparseable:
            return cls((), tuple(unparseable))
        out: list[str] = []
        for v in values:
            if v not in out:
                out.append(v)
        return cls(tuple(out), ())


@dataclass(frozen=True)
class _Tok:
    kind: str
    text: str
    start: int
    end: int


def _tokens(pattern: re.Pattern[str], text: str) -> list[_Tok]:
    out = []
    for m in pattern.finditer(text):
        kind = m.lastgroup
        if kind is None:  # pragma: no cover - every alternative is a named group
            continue
        out.append(_Tok(kind, m.group(), m.start(), m.end()))
    return out


def _phrases(tokens: Sequence[_Tok], content: frozenset[str]) -> list[list[int]]:
    """Runs of token indexes between ``brk`` tokens, trimmed to their content tokens."""
    out: list[list[int]] = []
    current: list[int] = []
    for i, t in enumerate([*tokens, _Tok("brk", "", -1, -1)]):
        if t.kind != "brk":
            current.append(i)
            continue
        kept = [j for j in current if tokens[j].kind in content]
        if kept:
            out.append(list(range(kept[0], kept[-1] + 1)))
        current = []
    return out


def _span(text: str, tokens: Sequence[_Tok], phrase: Sequence[int]) -> str:
    return text[tokens[phrase[0]].start : tokens[phrase[-1]].end]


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
# Tokens of a date phrase: numbers (with an ordinal suffix), month names, and the glue a
# spoken or written date has between them. Any other word or a sentence stop ends it.
_DATE_TOKEN_RE: Final = re.compile(
    rf"(?P<num>\d+{_SUFFIX})(?![^\W\d_])"
    rf"|(?P<month>\b(?:{_MONTH_ALT})\b\.?)"
    r"|(?P<glue>\b(?:of|the|de|del)\b|[/\-,]|\.(?=\s*\d))"
    r"|(?P<brk>[^\W_]+|[.!?;:])"
)
_DATE_CONTENT: Final = frozenset({"num", "month"})


def _date_matches(text: str, lang: Lang) -> list[tuple[int, int, SpokenDate]]:
    found: list[tuple[int, int, SpokenDate]] = []
    for pattern, form in _DATE_PATTERNS[lang]:
        for m in pattern.finditer(text):
            if any(m.start() < e and s < m.end() for s, e, _ in found):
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
                found.append((m.start(), m.end(), parsed))
    return sorted(found, key=lambda x: x[0])


def read_dates(normalized: str, lang: Lang) -> tuple[list[SpokenDate], list[str]]:
    """(distinct dates in order, date phrases not read whole).

    A date phrase is a run of numbers, month names and date glue ("of", "de", "/", ...)
    that holds a month name, three or more numbers, or a matched date. Every number and
    month in it must belong to a valid date: "December 4 20 26", "February 30, 2026" and
    "1600 and 50 of May" are unparseable. A month named without a number ("you may") is
    no date phrase.
    """
    text = fold(normalized)
    matches = _date_matches(text, lang)
    tokens = _tokens(_DATE_TOKEN_RE, text)
    bad: list[str] = []
    for phrase in _phrases(tokens, _DATE_CONTENT):
        content = [tokens[i] for i in phrase if tokens[i].kind in _DATE_CONTENT]
        nums = sum(t.kind == "num" for t in content)
        months = sum(t.kind == "month" for t in content)
        covered = [any(s <= t.start and t.end <= e for s, e, _ in matches) for t in content]
        if nums == 0 or not (months or nums >= 3 or any(covered)):
            continue
        if not all(covered):
            bad.append(_span(text, tokens, phrase))
    out: list[SpokenDate] = []
    for _, _, d in matches:
        if d not in out:
            out.append(d)
    return out, bad


def find_dates(normalized: str, lang: Lang) -> list[SpokenDate]:
    """The dates of a normalised transcript, or none if any date phrase is unparseable."""
    dates, bad = read_dates(normalized, lang)
    return [] if bad else dates


def _date_reading(normalized: str, lang: Lang) -> Reading:
    dates, bad = read_dates(normalized, lang)
    return Reading.of([d.iso() or f"--{d.month:02d}-{d.day:02d}" for d in dates], bad)


# ------------------------------------------------------------------------- money

# Tokens of an amount phrase. A comma between digits is glue (a mis-heard thousands or
# decimal comma: "613,63" is two numbers, so unparseable); any other comma ends the phrase.
_MONEY_TOKEN_RE: Final = re.compile(
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\d,])|\d+(?:\.\d+)?)"
    r"|(?P<sign>\$)"
    r"|(?P<unit>\b(?:us\s+)?(?:dollars?|dolares|dolar)\b)"
    r"|(?P<cents>\b(?:cents?|centavos?)\b)"
    r"|(?P<conj>\b(?:and|y|con)\b)"
    r"|(?P<glue>,(?=\s*\d))"
    r"|(?P<brk>[^\W\d_]+|[.!?;:,])"
)
_MONEY_CONTENT: Final = frozenset({"num", "sign", "unit", "cents"})
_CENTS_DIGITS: Final = 2


def _decimals(num: str) -> int:
    return len(num.partition(".")[2])


def _amount_at(tokens: Sequence[_Tok], i: int) -> tuple[int, Decimal] | None:
    """``[$] NUM [dollars] [[and] NUM cents]`` from token ``i``: (end index, value)."""
    n, j = len(tokens), i
    sign = tokens[j].kind == "sign"
    if sign:
        j += 1
    if j >= n or tokens[j].kind != "num" or _decimals(tokens[j].text) > _CENTS_DIGITS:
        return None
    whole = tokens[j].text.replace(",", "")
    j += 1
    unit = j < n and tokens[j].kind == "unit"
    if unit:
        j += 1
    if not (sign or unit):
        return None
    value = Decimal(whole)
    k = j + 1 if j < n and tokens[j].kind == "conj" else j
    if (
        "." not in whole
        and k + 1 < n
        and tokens[k].kind == "num"
        and tokens[k + 1].kind == "cents"
        and tokens[k].text.isdigit()
        and len(tokens[k].text) <= _CENTS_DIGITS
    ):
        value += Decimal(int(tokens[k].text)) / 100
        j = k + 2
    return j, value


def read_amounts(normalized: str) -> tuple[list[str], list[str]]:
    """(distinct amounts as 2-decimal strings, amount phrases not read whole).

    The forms read: "$1,650.00", "$1650 and 63 cents", "1650 dollars and 63 cents", "1650
    dólares con 63 centavos" and a bare "1650.63". An amount phrase (a run of numbers,
    "$", dollar and cent words and "and/y/con") must be read to its last token: cents on
    their own are no amount here (every amount on these notices is in dollars), so stray
    cents, a number left over ("1600 and 50 dollars") or a phrase broken by other words
    ("613 dólares y es con 63 centavos") make the reading unparseable.
    """
    text = fold(normalized)
    tokens = _tokens(_MONEY_TOKEN_RE, text)
    used = [False] * len(tokens)
    found: list[tuple[int, str]] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        hit = _amount_at(tokens, i)
        if hit is not None:
            end, value = hit
            found.append((t.start, str(value.quantize(Decimal("0.01")))))
            for j in range(i, end):
                used[j] = True
            i = end
            continue
        if t.kind == "num" and _decimals(t.text) == _CENTS_DIGITS:
            neighbours = [tokens[j].kind for j in (i - 1, i + 1) if 0 <= j < len(tokens)]
            if not {"sign", "unit", "cents"} & set(neighbours):
                found.append((t.start, str(Decimal(t.text.replace(",", "")))))
                used[i] = True
        i += 1
    bad = []
    for phrase in _phrases(tokens, _MONEY_CONTENT):
        content = [i for i in phrase if tokens[i].kind in _MONEY_CONTENT]
        money = any(tokens[i].kind != "num" or used[i] for i in content)
        if money and not all(used[i] for i in content):
            bad.append(_span(text, tokens, phrase))
    return [v for _, v in sorted(found)], bad


def find_amounts(normalized: str) -> list[str]:
    """The amounts of a normalised transcript, or none if any amount phrase is unparseable."""
    values, bad = read_amounts(normalized)
    return [] if bad else list(dict.fromkeys(values))


# ------------------------------------------------------------------------- phone, id


def _phone_reading(normalized: str) -> Reading:
    """All the digits of the text must make one phone number (10 digits, or 11 starting
    with 1); digits that do not ("call 555 0170", "207 555 0170 between 9 and 5") are
    unparseable."""
    digits = re.sub(r"\D", "", normalized)
    if not digits:
        return Reading()
    try:
        return Reading.of([normalize_phone(digits)], [])
    except InvalidAnswerError:
        return Reading.of([], [normalized.strip()])


def find_phones(normalized: str) -> list[str]:
    return list(_phone_reading(normalized).values)


_ID_TOKEN_RE: Final = re.compile(r"[A-Za-z]+|\d+")


def _id_reading(normalized: str) -> Reading:
    """The id run ending at the last digit group.

    The run takes digit groups, single letters, upper-case groups of up to three letters,
    and any letters written against the next group, with no gap or a hyphen
    ("WMRN18071659", "WMRN-18071659"). Every digit group of
    the text must be in that run: "W M R N 1807 and 1659" is unparseable (a broken id),
    never 1659.
    """
    tokens = list(_ID_TOKEN_RE.finditer(normalized))
    last_digit = max((i for i, t in enumerate(tokens) if t.group().isdigit()), default=None)
    if last_digit is None:
        return Reading()
    first = last_digit
    for i in range(last_digit, -1, -1):
        tok = tokens[i].group()
        glued = i < last_digit and normalized[tokens[i].end() : tokens[i + 1].start()] in ("", "-")
        if not (tok.isdigit() or len(tok) == 1 or (tok.isupper() and len(tok) <= 3) or glued):
            break
        first = i
    if any(t.group().isdigit() for t in tokens[:first]):
        return Reading.of([], [normalized[tokens[0].start() : tokens[last_digit].end()]])
    run = "".join(t.group() for t in tokens[first : last_digit + 1])
    return Reading.of([normalize_id(run)], [])


def find_ids(normalized: str) -> list[str]:
    return list(_id_reading(normalized).values)


# ------------------------------------------------------------------------- scoring


def extract(kind: EntityKind, transcript: str, lang: Lang) -> Reading:
    """The values of ``kind`` in a raw transcript (dates as ISO, or ``--MM-DD`` when no
    year was said), or the phrases that could not be read whole.

    Dates are read a second way when the first finds no clean date: with the number words
    read as date parts ("eleven sixteen" as 11 16, not 1116). Either reading must account
    for every token of its date phrases.
    """
    text = normalize_spoken(transcript, lang)
    if kind == "date":
        first = _date_reading(text, lang)
        if first.values:
            return first
        second = _date_reading(normalize_spoken(transcript, lang, dates=True), lang)
        if second.values:
            return second
        return first if first.unparseable else second
    if kind == "money":
        values, bad = read_amounts(text)
        return Reading.of(values, bad)
    if kind == "phone":
        return _phone_reading(text)
    return _id_reading(text)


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
    """``heard`` holds the values read, or for ``unparseable`` the phrases not read whole."""

    outcome: EntityOutcome
    heard: tuple[str, ...]

    @property
    def passed_on_wrong(self) -> bool:
        """A single wrong value: the cascade would act on it."""
        return self.outcome == "wrong"


def outcome_of(reading: Reading, gold: str) -> EntityScore:
    """correct, wrong, ambiguous (several values), unparseable or missed (nothing heard)."""
    if reading.unparseable:
        return EntityScore("unparseable", reading.unparseable)
    if not reading.values:
        return EntityScore("missed", ())
    if len(reading.values) == 1:
        return EntityScore("correct" if reading.values[0] == gold else "wrong", reading.values)
    return EntityScore("ambiguous", reading.values)


def score_entity(
    kind: EntityKind, truth: str, transcript: str, lang: Lang, *, year_said: bool = True
) -> EntityScore:
    return outcome_of(
        extract(kind, transcript, lang), truth_value(kind, truth, year_said=year_said)
    )
