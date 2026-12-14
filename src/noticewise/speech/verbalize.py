"""Written values to the words the TTS reads (decision 8): the TTS never sees a digit.

- **dates** from the ISO date: "Thursday, July ninth, twenty twenty-six" and "jueves nueve
  de julio de dos mil veintiséis". A printed "07/09/2026" never reaches the TTS: in Spanish
  it would mean 7 September;
- **amounts** in words with the currency, cents included when not zero;
- **case numbers and other ids** letter by letter, digits one by one, in the printed groups;
- **phone numbers** digit by digit in 3-3-4 groups; **SSNs** in 3-2-4 groups.

``spoken_digits`` checks the rule: it lists any digit left in a text meant for the TTS.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Final

from noticewise.speech.numbers import Lang, cardinal, digits, ordinal, year

MONTHS: Final = {
    "en": [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ],
    "es": [
        "enero",
        "febrero",
        "marzo",
        "abril",
        "mayo",
        "junio",
        "julio",
        "agosto",
        "septiembre",
        "octubre",
        "noviembre",
        "diciembre",
    ],
}
WEEKDAYS: Final = {
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "es": ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"],
}
_GROUP_RE: Final = re.compile(r"[A-Za-z]+|\d+")
_DIGIT_GROUP: Final = 4
PHONE_DIGITS: Final = 10


def say_date(value: date | str, lang: Lang, *, weekday: bool = True) -> str:
    d = value if isinstance(value, date) else date.fromisoformat(value)
    day = WEEKDAYS[lang][d.weekday()]
    if lang == "en":
        body = f"{MONTHS['en'][d.month - 1]} {ordinal(d.day, 'en')}, {year(d.year, 'en')}"
        return f"{day}, {body}" if weekday else body
    body = f"{ordinal(d.day, 'es')} de {MONTHS['es'][d.month - 1]} de {year(d.year, 'es')}"
    return f"{day} {body}" if weekday else body


def say_money(value: Decimal | str, lang: Lang) -> str:
    amount = Decimal(str(value)).quantize(Decimal("0.01"))
    if amount < 0:
        raise ValueError("negative amounts are not spoken")
    whole = int(amount)
    cents = int((amount - whole) * 100)
    if lang == "en":
        out = f"{cardinal(whole, 'en')} {'dollar' if whole == 1 else 'dollars'}"
        if cents:
            out += f" and {cardinal(cents, 'en')} {'cent' if cents == 1 else 'cents'}"
        return out
    out = f"{cardinal(whole, 'es', before_noun=True)} {'dólar' if whole == 1 else 'dólares'}"
    if cents:
        unit = "centavo" if cents == 1 else "centavos"
        out += f" con {cardinal(cents, 'es', before_noun=True)} {unit}"
    return out


def _say_digit_group(group: str, lang: Lang) -> list[str]:
    return [digits(group[i : i + _DIGIT_GROUP], lang) for i in range(0, len(group), _DIGIT_GROUP)]


def say_id(text: str, lang: Lang) -> str:
    """ "WM-RN-18071659" -> "W M, R N, one eight zero seven, one six five nine"."""
    groups: list[str] = []
    for g in _GROUP_RE.findall(text):
        if g.isdigit():
            groups.extend(_say_digit_group(g, lang))
        else:
            groups.append(" ".join(g.upper()))
    if not groups:
        raise ValueError(f"no letters or digits in {text!r}")
    return ", ".join(groups)


def _say_grouped(number: str, sizes: tuple[int, ...], lang: Lang) -> str:
    out, i = [], 0
    for size in sizes:
        out.append(digits(number[i : i + size], lang))
        i += size
    return ", ".join(out)


def say_phone(value: str, lang: Lang) -> str:
    """A North American number (E.164 or printed), area code first."""
    d = re.sub(r"\D", "", value)
    if len(d) == PHONE_DIGITS + 1 and d.startswith("1"):
        d = d[1:]
    if len(d) != PHONE_DIGITS:
        raise ValueError(f"not a 10-digit phone number: {value!r}")
    return _say_grouped(d, (3, 3, 4), lang)


def say_ssn(value: str, lang: Lang) -> str:
    d = re.sub(r"\D", "", value)
    if len(d) != 9:
        raise ValueError(f"an SSN has 9 digits: {value!r}")
    return _say_grouped(d, (3, 2, 4), lang)


def say_text(text: str, lang: Lang) -> str:
    """Free text (a document name) with every number in words: "the last 60 days"."""
    return re.sub(r"\d+", lambda m: cardinal(int(m.group()), lang), text)


def say_list(items: list[str], lang: Lang) -> str:
    if len(items) <= 1:
        return "".join(items)
    joiner = " and " if lang == "en" else " y "
    return ", ".join(items[:-1]) + joiner + items[-1]


def spoken_digits(text: str) -> list[str]:
    """Digits left in a text bound for the TTS (should always be empty)."""
    return re.findall(r"\d+", text)
