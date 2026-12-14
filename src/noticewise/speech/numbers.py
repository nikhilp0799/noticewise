"""Numbers as words and back, for English and Spanish.

Writing (``cardinal``, ``ordinal``, ``year``) is used by the verbaliser; reading
(``read_numbers``) is the number part of inverse text normalisation.

Reading turns each run of number words into digits. A run is split into *chunks*, each a
cardinal by the usual grammar ("six hundred thirteen", "dos mil veintiséis"); then:

- if every chunk is one digit ("one eight oh seven", "uno ocho cero siete"), the digits are
  joined ("1807"), the way people read case numbers and phone numbers;
- two chunks of 10 to 99, or one of 10 to 99 followed by "oh" and a digit, are read as a
  year or a four-digit group ("twenty twenty-six" -> 2026, "sixteen fifty" -> 1650);
- every other chunk stays a separate number.

An ordinal ("fourth", "twenty-first", "primero") ends a run, so "December fourth twenty
twenty-six" reads as "December 4 2026". Matching ignores case and accents
("veintiseis" = "veintiséis").
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Final, Literal

Lang = Literal["en", "es"]
LANGS: Final[tuple[Lang, ...]] = ("en", "es")


def as_lang(value: str) -> Lang:
    """``value`` as a supported language code, or ValueError."""
    for lang in LANGS:
        if value == lang:
            return lang
    raise ValueError(f"no verbaliser or ITN for language {value!r} (supported: {list(LANGS)})")


# ------------------------------------------------------------------------- English, writing

_EN_ONES: Final = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_EN_TENS: Final = [
    "_",
    "_",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
]
_EN_SCALES: Final = ((10**9, "billion"), (10**6, "million"), (1000, "thousand"))
_EN_ORDINAL_IRREGULAR: Final = {
    "one": "first",
    "two": "second",
    "three": "third",
    "five": "fifth",
    "eight": "eighth",
    "nine": "ninth",
    "twelve": "twelfth",
}
MAX_NUMBER: Final = 10**12 - 1


def _check(n: int) -> None:
    if not 0 <= n <= MAX_NUMBER:
        raise ValueError(f"cannot say {n} in words (0 to {MAX_NUMBER})")


def _en_below_1000(n: int) -> str:
    parts = []
    if n >= 100:
        parts.append(f"{_EN_ONES[n // 100]} hundred")
        n %= 100
    if n >= 20:
        parts.append(_EN_TENS[n // 10] + (f"-{_EN_ONES[n % 10]}" if n % 10 else ""))
    elif n:
        parts.append(_EN_ONES[n])
    return " ".join(parts)


def _en_cardinal(n: int) -> str:
    if n == 0:
        return "zero"
    parts = []
    for size, name in _EN_SCALES:
        if n >= size:
            parts.append(f"{_en_below_1000(n // size)} {name}")
            n %= size
    if n:
        parts.append(_en_below_1000(n))
    return " ".join(parts)


def _en_ordinal(n: int) -> str:
    words = _en_cardinal(n)
    head, sep, last = words.rpartition(" ")
    stem, hyphen, unit = last.rpartition("-")
    target = unit if hyphen else last
    if target in _EN_ORDINAL_IRREGULAR:
        target = _EN_ORDINAL_IRREGULAR[target]
    elif target.endswith("y"):
        target = target[:-1] + "ieth"
    else:
        target += "th"
    last = f"{stem}-{target}" if hyphen else target
    return f"{head}{sep}{last}"


def _en_year(y: int) -> str:
    if y % 1000 == 0 or 2000 <= y <= 2009 or not 1000 <= y <= 9999:
        return _en_cardinal(y)
    hi, lo = divmod(y, 100)
    if lo == 0:
        return f"{_en_cardinal(hi)} hundred"
    if lo < 10:
        return f"{_en_cardinal(hi)} oh {_EN_ONES[lo]}"
    return f"{_en_cardinal(hi)} {_en_cardinal(lo)}"


# ------------------------------------------------------------------------- Spanish, writing

_ES_ONES: Final = [
    "cero",
    "uno",
    "dos",
    "tres",
    "cuatro",
    "cinco",
    "seis",
    "siete",
    "ocho",
    "nueve",
    "diez",
    "once",
    "doce",
    "trece",
    "catorce",
    "quince",
    "dieciséis",
    "diecisiete",
    "dieciocho",
    "diecinueve",
    "veinte",
    "veintiuno",
    "veintidós",
    "veintitrés",
    "veinticuatro",
    "veinticinco",
    "veintiséis",
    "veintisiete",
    "veintiocho",
    "veintinueve",
]
_ES_TENS: Final = [
    "_",
    "_",
    "_",
    "treinta",
    "cuarenta",
    "cincuenta",
    "sesenta",
    "setenta",
    "ochenta",
    "noventa",
]
_ES_HUNDREDS: Final = [
    "_",
    "ciento",
    "doscientos",
    "trescientos",
    "cuatrocientos",
    "quinientos",
    "seiscientos",
    "setecientos",
    "ochocientos",
    "novecientos",
]


def _es_below_1000(n: int, apocope: bool) -> str:
    if n == 100:
        return "cien"
    parts = []
    if n >= 100:
        parts.append(_ES_HUNDREDS[n // 100])
        n %= 100
    if n >= 30:
        tens, unit = divmod(n, 10)
        parts.append(_ES_TENS[tens] + (f" y {_ES_ONES[unit]}" if unit else ""))
    elif n:
        parts.append(_ES_ONES[n])
    out = " ".join(parts)
    if apocope:
        if out.endswith("veintiuno"):
            out = out[: -len("veintiuno")] + "veintiún"
        elif out == "uno" or out.endswith(" uno"):
            out = out[:-3] + "un"
    return out


def _es_cardinal(n: int, apocope: bool = False) -> str:
    """Spanish words; ``apocope`` gives the form used before a noun ("veintiún dólares")."""
    if n == 0:
        return "cero"
    parts = []
    millions, rest = divmod(n, 10**6)
    if millions:
        parts.append(
            "un millón" if millions == 1 else f"{_es_cardinal(millions, apocope=True)} millones"
        )
    thousands, rest = divmod(rest, 1000)
    if thousands:
        parts.append("mil" if thousands == 1 else f"{_es_below_1000(thousands, True)} mil")
    if rest:
        parts.append(_es_below_1000(rest, apocope))
    return " ".join(parts)


def cardinal(n: int, lang: Lang, *, before_noun: bool = False) -> str:
    _check(n)
    return _en_cardinal(n) if lang == "en" else _es_cardinal(n, apocope=before_noun)


def ordinal(n: int, lang: Lang) -> str:
    """A day of the month as said in a date: "fourth"; Spanish says "primero" for the 1st and
    the cardinal otherwise ("cuatro de diciembre")."""
    _check(n)
    if lang == "en":
        return _en_ordinal(n)
    return "primero" if n == 1 else _es_cardinal(n)


def year(y: int, lang: Lang) -> str:
    _check(y)
    return _en_year(y) if lang == "en" else _es_cardinal(y)


def digits(text: str, lang: Lang) -> str:
    """Each digit as a word: "0709" -> "zero seven zero nine"."""
    ones = _EN_ONES if lang == "en" else _ES_ONES
    return " ".join(ones[int(c)] for c in text if c.isdigit())


# ------------------------------------------------------------------------- reading


def fold(text: str) -> str:
    """Lower case without accents, for matching spoken words."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


Cls = Literal["unit", "zero", "teen", "tens", "hundred", "hundreds", "scale", "ordinal"]


@dataclass(frozen=True)
class _Word:
    cls: Cls
    value: int


def _lexicon(lang: Lang) -> dict[str, _Word]:
    lex: dict[str, _Word] = {}
    if lang == "en":
        for i, w in enumerate(_EN_ONES):
            lex[w] = _Word("zero" if i == 0 else "unit" if i < 10 else "teen", i)
        lex["oh"] = lex["o"] = _Word("zero", 0)
        for i, w in enumerate(_EN_TENS):
            if w != "_":
                lex[w] = _Word("tens", i * 10)
        lex["hundred"] = _Word("hundred", 100)
        for size, name in _EN_SCALES:
            lex[name] = _Word("scale", size)
        for n in range(1, 32):
            last = _en_ordinal(n).rpartition(" ")[2].rpartition("-")[2]
            if n < 20 or n % 10 == 0:
                lex[last] = _Word("ordinal", n)
        return lex
    for i, w in enumerate(_ES_ONES):
        key = fold(w)
        lex[key] = _Word("zero" if i == 0 else "unit" if i < 10 else "teen", i)
    lex["un"] = lex["una"] = _Word("unit", 1)
    lex["veintiun"] = _Word("teen", 21)
    for i, w in enumerate(_ES_TENS):
        if w != "_":
            lex[fold(w)] = _Word("tens", i * 10)
    lex["cien"] = _Word("hundreds", 100)
    for i, w in enumerate(_ES_HUNDREDS):
        if w != "_":
            lex[fold(w)] = _Word("hundreds", i * 100)
    lex["mil"] = _Word("scale", 1000)
    lex["millon"] = lex["millones"] = _Word("scale", 10**6)
    lex["primero"] = lex["primer"] = _Word("ordinal", 1)
    return lex


_LEXICONS: Final = {lang: _lexicon(lang) for lang in LANGS}
_CONNECTORS: Final = {"en": frozenset({"and"}), "es": frozenset({"y"})}
_ARTICLE_ONE: Final = {"en": frozenset({"a"}), "es": frozenset()}


@dataclass
class _Chunk:
    total: int = 0
    current: int = 0
    last: Cls | None = None
    last_scale: int = 10**13
    words: int = 0

    @property
    def value(self) -> int:
        return self.total + self.current

    def extends(self, w: _Word, lang: Lang) -> bool:
        last = self.last
        if last is None:
            return True
        if w.cls in ("zero", "ordinal") and last is not None:
            return w.cls == "ordinal" and last == "tens" and w.value < 10
        if w.cls == "unit":
            return last in ("tens", "hundred", "hundreds", "scale") and self.current % 10 == 0
        if w.cls in ("teen", "tens"):
            return last in ("hundred", "hundreds", "scale") and self.current % 100 == 0
        if w.cls == "hundred":
            return last in ("unit", "teen", "tens") and 0 < self.current < 100
        if w.cls == "hundreds":
            return last == "scale" and lang == "es"
        # a scale word; Spanish says a bare "mil" after millions ("dos millones mil")
        if last == "scale":
            return lang == "es" and w.value == 1000 and w.value < self.last_scale
        return self.value > 0 and w.value < self.last_scale

    def add(self, w: _Word) -> None:
        if w.cls == "hundred":
            self.current *= 100
        elif w.cls == "scale":
            self.total += max(self.current, 1) * w.value
            self.current = 0
            self.last_scale = w.value
        else:
            self.current += w.value
        self.last = w.cls
        self.words += 1


def _render(chunks: list[_Chunk], pair_from: int = 0) -> str:
    """Digits for one run; four-digit groups are only formed from chunk ``pair_from`` on."""
    values = [c.value for c in chunks]
    digit_string = all(c.words == 1 and c.value < 10 for c in chunks)
    if len(values) > 1 and digit_string and pair_from == 0:
        return "".join(str(v) for v in values)
    out: list[str] = [str(v) for v in values[:pair_from]]
    i = pair_from
    while i < len(values):
        v = values[i]
        nxt = values[i + 1] if i + 1 < len(values) else None
        if 10 <= v <= 99 and nxt is not None and 10 <= nxt <= 99:
            out.append(f"{v}{nxt:02d}")
            i += 2
            continue
        after = values[i + 2] if i + 2 < len(values) else None
        if (
            10 <= v <= 99
            and nxt == 0
            and after is not None
            and 0 < after < 10
            and chunks[i + 1].words == 1
        ):
            out.append(f"{v}0{after}")
            i += 3
            continue
        out.append(str(v))
        i += 1
    return " ".join(out)


_TOKEN_RE: Final = re.compile(r"\S+")
_EDGE_PUNCT: Final = ".,;:!?¿¡\"'()[]"
_BREAK_PUNCT: Final = frozenset(".,;:!?")


@dataclass
class _Run:
    chunks: list[_Chunk] = field(default_factory=list)
    start: int = 0
    end: int = 0
    pending: list[tuple[int, int]] = field(default_factory=list)  # connector spans


def _date_pair_from(chunks: list[_Chunk], before_comma: bool) -> int:
    """For numeric dates ("eleven sixteen, twenty twenty-six"): a run cut by a comma is a
    month and day, and a longer run pairs only its last two chunks (the year)."""
    if before_comma:
        return len(chunks)
    return max(0, len(chunks) - 2)


def read_numbers(text: str, lang: Lang, *, dates: bool = False) -> str:
    """``text`` with every run of number words replaced by digits (module docstring).

    ``dates`` reads numeric dates instead: four-digit groups only at the end of a run that
    is not cut by a comma, so "eleven sixteen, twenty twenty-six" is "11 16, 2026" rather
    than "1116, 2026". Entity extraction falls back to it when the usual reading finds no
    date.
    """
    lex = _LEXICONS[lang]
    out: list[str] = []
    pos = 0
    run: _Run | None = None

    def close(before_comma: bool = False) -> None:
        nonlocal pos, run
        if run is not None and run.chunks:
            out.append(text[pos : run.start])
            pair_from = _date_pair_from(run.chunks, before_comma) if dates else 0
            out.append(_render(run.chunks, pair_from))
            pos = run.end
        run = None

    tokens = list(_TOKEN_RE.finditer(text))
    for ti, m in enumerate(tokens):
        raw = m.group()
        core = raw.strip(_EDGE_PUNCT)
        lead = len(raw) - len(raw.lstrip(_EDGE_PUNCT))
        start = m.start() + lead
        end = start + len(core)
        parts = fold(core).split("-") if core else [""]
        words = [lex.get(p) for p in parts]
        nxt_raw = tokens[ti + 1].group() if ti + 1 < len(tokens) else ""
        nxt_word = lex.get(fold(nxt_raw.strip(_EDGE_PUNCT)).split("-")[0])
        folded = fold(core)
        if (
            run is not None
            and run.chunks
            and folded in _CONNECTORS[lang]
            and nxt_word is not None
            and nxt_word.cls != "ordinal"
            and run.chunks[-1].extends(nxt_word, lang)
            and raw == core
        ):
            continue  # "one hundred and five", "treinta y uno"
        if (
            folded in _ARTICLE_ONE[lang]
            and nxt_word is not None
            and nxt_word.cls
            in (
                "hundred",
                "scale",
            )
        ):
            words = [_Word("unit", 1)]
        known = [w for w in words if w is not None]
        if core == "O" and run is None:
            known = []  # a spelled letter O ("A O 1 2"); "oh" and an O inside a run are zero
        if not core or len(known) != len(words):
            close()
            continue
        if run is None:
            run = _Run(start=start)
        ended = False
        for w in known:
            if run.chunks and run.chunks[-1].extends(w, lang):
                run.chunks[-1].add(w)
            else:
                chunk = _Chunk()
                chunk.add(w)
                run.chunks.append(chunk)
            if w.cls == "ordinal":
                ended = True
        run.end = end
        trail = raw[len(raw.rstrip(_EDGE_PUNCT)) :]
        if ended or set(trail) & _BREAK_PUNCT:
            close(before_comma="," in trail)
    close()
    out.append(text[pos:])
    return "".join(out)
