"""Number words, the verbaliser and inverse text normalisation (decisions 7 and 8)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from noticewise.speech.itn import (
    SpokenDate,
    extract,
    find_amounts,
    find_dates,
    normalize_spoken,
    score_entity,
    truth_value,
)
from noticewise.speech.numbers import as_lang, cardinal, digits, fold, ordinal, read_numbers, year
from noticewise.speech.verbalize import (
    say_date,
    say_id,
    say_list,
    say_money,
    say_phone,
    say_ssn,
    say_text,
    spoken_digits,
)

# ------------------------------------------------------------------------- writing numbers


@pytest.mark.parametrize(
    ("n", "en", "es"),
    [
        (0, "zero", "cero"),
        (1, "one", "uno"),
        (15, "fifteen", "quince"),
        (16, "sixteen", "dieciséis"),
        (21, "twenty-one", "veintiuno"),
        (22, "twenty-two", "veintidós"),
        (30, "thirty", "treinta"),
        (31, "thirty-one", "treinta y uno"),
        (99, "ninety-nine", "noventa y nueve"),
        (100, "one hundred", "cien"),
        (101, "one hundred one", "ciento uno"),
        (115, "one hundred fifteen", "ciento quince"),
        (500, "five hundred", "quinientos"),
        (700, "seven hundred", "setecientos"),
        (900, "nine hundred", "novecientos"),
        (1000, "one thousand", "mil"),
        (1001, "one thousand one", "mil uno"),
        (1650, "one thousand six hundred fifty", "mil seiscientos cincuenta"),
        (2026, "two thousand twenty-six", "dos mil veintiséis"),
        (21000, "twenty-one thousand", "veintiún mil"),
        (100000, "one hundred thousand", "cien mil"),
        (1000000, "one million", "un millón"),
        (2500000, "two million five hundred thousand", "dos millones quinientos mil"),
    ],
)
def test_cardinals(n: int, en: str, es: str) -> None:
    assert cardinal(n, "en") == en
    assert cardinal(n, "es") == es


@pytest.mark.parametrize(
    ("n", "before_noun"),
    [(1, "un"), (21, "veintiún"), (31, "treinta y un"), (101, "ciento un"), (5, "cinco")],
)
def test_spanish_apocope_before_a_noun(n: int, before_noun: str) -> None:
    assert cardinal(n, "es", before_noun=True) == before_noun


def test_out_of_range_numbers_are_refused() -> None:
    with pytest.raises(ValueError, match="cannot say"):
        cardinal(-1, "en")
    with pytest.raises(ValueError, match="cannot say"):
        cardinal(10**12, "es")


@pytest.mark.parametrize(
    ("n", "en", "es"),
    [
        (1, "first", "primero"),
        (2, "second", "dos"),
        (3, "third", "tres"),
        (5, "fifth", "cinco"),
        (8, "eighth", "ocho"),
        (9, "ninth", "nueve"),
        (12, "twelfth", "doce"),
        (20, "twentieth", "veinte"),
        (21, "twenty-first", "veintiuno"),
        (23, "twenty-third", "veintitrés"),
        (30, "thirtieth", "treinta"),
        (31, "thirty-first", "treinta y uno"),
    ],
)
def test_day_ordinals(n: int, en: str, es: str) -> None:
    assert ordinal(n, "en") == en
    assert ordinal(n, "es") == es


@pytest.mark.parametrize(
    ("y", "en", "es"),
    [
        (2026, "twenty twenty-six", "dos mil veintiséis"),
        (2000, "two thousand", "dos mil"),
        (2007, "two thousand seven", "dos mil siete"),
        (1999, "nineteen ninety-nine", "mil novecientos noventa y nueve"),
        (1905, "nineteen oh five", "mil novecientos cinco"),
        (1900, "nineteen hundred", "mil novecientos"),
    ],
)
def test_years(y: int, en: str, es: str) -> None:
    assert year(y, "en") == en
    assert year(y, "es") == es


def test_digits_and_language_codes() -> None:
    assert digits("0709", "en") == "zero seven zero nine"
    assert digits("07-09", "es") == "cero siete cero nueve"
    assert as_lang("es") == "es"
    with pytest.raises(ValueError, match="no verbaliser"):
        as_lang("ht")
    assert fold("Veintiséis DÓLARES") == "veintiseis dolares"


# ------------------------------------------------------------------------- reading numbers


@pytest.mark.parametrize(
    ("spoken", "written"),
    [
        ("December fourth twenty twenty-six", "December 4 2026"),
        ("the twenty first of July, twenty twenty seven", "the 21 of July, 2027"),
        ("one thousand six hundred fifty dollars", "1650 dollars"),
        ("six hundred thirteen dollars and sixty-three cents", "613 dollars and 63 cents"),
        ("a hundred and five", "105"),
        ("sixteen fifty", "1650"),
        ("nineteen oh five", "1905"),
        ("oh seven oh nine", "0709"),
        ("one eight oh seven one six five nine", "18071659"),
        ("two oh seven, five five five, oh one seven oh", "207, 555, 0170"),
        ("five fifty five", "5 55"),
        ("one million two hundred thousand", "1200000"),
        ("nineteen hundred", "1900"),
        ("twenty one hundred", "2100"),
        ("I have no numbers here", "I have no numbers here"),
        ("WM-RN-18071659", "WM-RN-18071659"),
        ("five and six", "5 and 6"),
    ],
)
def test_reading_english_numbers(spoken: str, written: str) -> None:
    assert read_numbers(spoken, "en") == written


@pytest.mark.parametrize(
    ("spoken", "written"),
    [
        ("el cuatro de diciembre de dos mil veintiséis", "el 4 de diciembre de 2026"),
        ("primero de julio de dos mil veintisiete", "1 de julio de 2027"),
        ("el treinta y uno de enero", "el 31 de enero"),
        ("mil seiscientos cincuenta dólares", "1650 dólares"),
        ("seiscientos trece dólares con sesenta y tres centavos", "613 dólares con 63 centavos"),
        ("treinta y un dólares", "31 dólares"),
        ("veintiún dólares con veintiún centavos", "21 dólares con 21 centavos"),
        ("un dólar con un centavo", "1 dólar con 1 centavo"),
        ("ciento uno", "101"),
        ("cien mil", "100000"),
        ("dos millones quinientos mil", "2500000"),
        ("veintiseis", "26"),  # accents dropped by the recogniser
        ("DIECISÉIS", "16"),
        ("uno ocho cero siete", "1807"),
        ("dos cero siete, cinco cinco cinco, cero uno siete cero", "207, 555, 0170"),
        ("uno y dos", "1 y 2"),
        ("mil novecientos noventa y nueve", "1999"),
    ],
)
def test_reading_spanish_numbers(spoken: str, written: str) -> None:
    assert read_numbers(spoken, "es") == written


# ------------------------------------------------------------------------- the verbaliser


@pytest.mark.parametrize(
    ("iso", "en", "es"),
    [
        (
            "2026-07-09",
            "Thursday, July ninth, twenty twenty-six",
            "jueves nueve de julio de dos mil veintiséis",
        ),
        (
            "2027-12-01",
            "Wednesday, December first, twenty twenty-seven",
            "miércoles primero de diciembre de dos mil veintisiete",
        ),
        (
            "2028-02-29",
            "Tuesday, February twenty-ninth, twenty twenty-eight",
            "martes veintinueve de febrero de dos mil veintiocho",
        ),
    ],
)
def test_dates_are_spoken_from_the_iso_date(iso: str, en: str, es: str) -> None:
    assert say_date(iso, "en") == en
    assert say_date(iso, "es") == es
    assert say_date(date.fromisoformat(iso), "es", weekday=False).startswith(es.split(" ", 1)[1])


@pytest.mark.parametrize(
    ("amount", "en", "es"),
    [
        ("1650.00", "one thousand six hundred fifty dollars", "mil seiscientos cincuenta dólares"),
        (
            "613.63",
            "six hundred thirteen dollars and sixty-three cents",
            "seiscientos trece dólares con sesenta y tres centavos",
        ),
        ("1.01", "one dollar and one cent", "un dólar con un centavo"),
        (
            "21.21",
            "twenty-one dollars and twenty-one cents",
            "veintiún dólares con veintiún centavos",
        ),
        ("0.05", "zero dollars and five cents", "cero dólares con cinco centavos"),
        ("100.00", "one hundred dollars", "cien dólares"),
        ("31.00", "thirty-one dollars", "treinta y un dólares"),
    ],
)
def test_amounts_in_words(amount: str, en: str, es: str) -> None:
    assert say_money(amount, "en") == en
    assert say_money(amount, "es") == es


def test_ids_phones_ssns_lists_and_free_text() -> None:
    assert say_id("WM-RN-18071659", "en") == "W M, R N, one eight zero seven, one six five nine"
    assert say_id("REF6933632039", "es").startswith("R E F, seis nueve tres tres")
    assert say_phone("+12075550170", "en") == "two zero seven, five five five, zero one seven zero"
    assert (
        say_phone("(207) 555-0170", "es")
        == "dos cero siete, cinco cinco cinco, cero uno siete cero"
    )
    assert say_ssn("123-45-6789", "en") == "one two three, four five, six seven eight nine"
    assert say_list(["a", "b", "c"], "en") == "a, b and c"
    assert say_list(["a", "b"], "es") == "a y b"
    assert say_list(["a"], "es") == "a"
    assert say_text("Pay stubs for the last 30 days", "es") == "Pay stubs for the last treinta days"
    with pytest.raises(ValueError, match="10-digit"):
        say_phone("555-0170", "en")
    with pytest.raises(ValueError, match="9 digits"):
        say_ssn("123", "en")
    with pytest.raises(ValueError, match="no letters"):
        say_id("--", "en")
    with pytest.raises(ValueError, match="negative"):
        say_money("-1", "en")


def test_no_digit_reaches_the_tts() -> None:
    texts = [
        say_date("2026-07-09", "es"),
        say_money("1650.63", "es"),
        say_id("WM-RN-18071659", "en"),
        say_phone("+12075550170", "es"),
        say_text("the last 60 days", "en"),
    ]
    assert all(spoken_digits(t) == [] for t in texts)
    assert spoken_digits("due 07/09/2026") == ["07", "09", "2026"]


# ------------------------------------------------------------------------- dates, amounts, ids


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("They need it by December 4, 2026.", ["2026-12-04"]),
        ("They need it by December fourth, twenty twenty-six.", ["2026-12-04"]),
        ("the fourth of December, twenty twenty-six", ["2026-12-04"]),
        ("by the 4th of Dec 2026", ["2026-12-04"]),
        ("4 December 2026", ["2026-12-04"]),
        ("twelve four, twenty twenty-six", ["2026-12-04"]),
        ("eleven sixteen, twenty twenty-six", ["2026-11-16"]),  # not the group 1116
        ("seven three, twenty twenty-six", ["2026-07-03"]),  # not the group 73
        ("eleven sixteen twenty twenty six", ["2026-11-16"]),
        ("12/04/2026", ["2026-12-04"]),
        ("2026-12-04", ["2026-12-04"]),
        ("December fourth", ["--12-04"]),
        ("Sept. 9, 2026", ["2026-09-09"]),
        ("February thirtieth, twenty twenty-six", []),  # not a date
        ("between July 1, 2026 and July 9, 2026", ["2026-07-01", "2026-07-09"]),
    ],
)
def test_english_dates(text: str, expected: list[str]) -> None:
    assert extract("date", text, "en") == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("tengo hasta el cuatro de diciembre de dos mil veintiséis", ["2026-12-04"]),
        ("el 4 de diciembre de 2026", ["2026-12-04"]),
        ("el 4 de diciembre del 2026", ["2026-12-04"]),
        ("el 4 de diciembre, 2026", ["2026-12-04"]),
        ("primero de julio de dos mil veintisiete", ["2027-07-01"]),
        ("el primer de julio de dos mil veintisiete", ["2027-07-01"]),
        ("el veintinueve de febrero de dos mil veintiocho", ["2028-02-29"]),
        ("el nueve de setiembre de dos mil veintiséis", ["2026-09-09"]),
        ("el nueve de SEPTIEMBRE de dos mil veintiséis", ["2026-09-09"]),
        ("cuatro de diciembre", ["--12-04"]),
        ("vence el miércoles uno de diciembre de dos mil veintisiete", ["2027-12-01"]),
        ("2026-12-04", ["2026-12-04"]),
        ("el treinta de febrero de dos mil veintiséis", []),
    ],
)
def test_spanish_dates(text: str, expected: list[str]) -> None:
    assert extract("date", text, "es") == expected


def test_a_slash_date_means_different_days_in_english_and_spanish() -> None:
    """The reason the verbaliser exists: 07/09 is July 9 in English, 7 September in Spanish."""
    assert extract("date", "due 07/09/2026", "en") == ["2026-07-09"]
    assert extract("date", "vence el 07/09/2026", "es") == ["2026-09-07"]
    wrong = score_entity("date", "2026-07-09", "vence el 07/09/2026", "es")
    assert wrong.outcome == "wrong"
    assert wrong.passed_on_wrong


@pytest.mark.parametrize(
    ("text", "lang", "expected"),
    [
        ("$1,650.00", "en", ["1650.00"]),
        ("$613.63 and $20", "en", ["613.63", "20.00"]),
        ("1650 dollars and 63 cents", "en", ["1650.63"]),
        ("six hundred thirteen dollars and sixty-three cents", "en", ["613.63"]),
        ("one thousand six hundred fifty dollars", "en", ["1650.00"]),
        ("sixteen fifty dollars", "en", ["1650.00"]),
        ("zero dollars and five cents", "en", ["0.05"]),
        ("1650.5 dollars", "en", ["1650.50"]),
        ("mil seiscientos cincuenta dólares", "es", ["1650.00"]),
        ("seiscientos trece dólares con sesenta y tres centavos", "es", ["613.63"]),
        ("seiscientos trece dolares con sesenta y tres centavos", "es", ["613.63"]),
        ("un dólar con un centavo", "es", ["1.01"]),
        ("veintiún dólares", "es", ["21.00"]),
        ("cien dólares", "es", ["100.00"]),
        ("cero dólares con cinco centavos", "es", ["0.05"]),
        ("1650.00", "es", ["1650.00"]),
        # Heard from Whisper in the 2026-12-13 smoke run (filler words before the cents):
        ("y su prima mensual es de 613 dólares y es con 63 centavos", "es", ["613.63"]),
        ("no amount here", "en", []),
    ],
)
def test_amounts(text: str, lang: str, expected: list[str]) -> None:
    assert extract("money", text, as_lang(lang)) == expected


def test_ids_and_phones() -> None:
    assert extract("id", "My case number is WM-RN-18071659.", "en") == ["WMRN18071659"]
    assert extract(
        "id", "my case number is W M R N one eight oh seven one six five nine", "en"
    ) == ["WMRN18071659"]
    assert extract("id", "es la doble uve eme, erre ene, uno ocho cero siete", "es") == ["WMRN1807"]
    assert extract("id", "no digits here", "en") == []
    assert extract("phone", "call two oh seven, five five five, oh one seven oh", "en") == [
        "+12075550170"
    ]
    assert extract(
        "phone", "llame al uno dos cero siete cinco cinco cinco cero uno siete cero", "es"
    ) == ["+12075550170"]
    assert extract("phone", "call 555 0170", "en") == []
    assert find_amounts("") == []
    assert find_dates("nothing", "en") == []
    assert SpokenDate(None, 12, 4).iso() is None
    assert normalize_spoken("doble u", "en") == "doble u"


def test_entity_outcomes() -> None:
    assert (
        score_entity(
            "money", "613.63", "six hundred thirteen dollars and sixty-three cents", "en"
        ).outcome
        == "correct"
    )
    assert score_entity("money", "613.63", "six hundred thirty dollars", "en").outcome == "wrong"
    assert score_entity("money", "613.63", "I didn't catch it", "en").outcome == "missed"
    both = score_entity("money", "613.63", "$613.63 or $630.00", "en")
    assert both.outcome == "ambiguous"
    assert not both.passed_on_wrong
    no_year = score_entity("date", "2026-12-04", "December fourth", "en", year_said=False)
    assert no_year.outcome == "correct"
    assert truth_value("phone", "(207) 555-0170") == "+12075550170"
    assert truth_value("id", "wm-rn-1807") == "WMRN1807"


# ------------------------------------------------------------------------- round trips

DAYS = st.dates(min_value=date(1990, 1, 1), max_value=date(2099, 12, 31))
CENTS = st.integers(min_value=0, max_value=99_999_999)


@settings(max_examples=300, deadline=None)
@given(day=DAYS, lang=st.sampled_from(["en", "es"]), weekday=st.booleans())
def test_every_date_round_trips(day: date, lang: str, weekday: bool) -> None:
    code = as_lang(lang)
    assert extract("date", say_date(day, code, weekday=weekday), code) == [day.isoformat()]


@settings(max_examples=300, deadline=None)
@given(cents=CENTS, lang=st.sampled_from(["en", "es"]))
def test_every_amount_round_trips_to_the_cent(cents: int, lang: str) -> None:
    code = as_lang(lang)
    amount = (Decimal(cents) / 100).quantize(Decimal("0.01"))
    assert extract("money", say_money(amount, code), code) == [str(amount)]


@settings(max_examples=200, deadline=None)
@given(
    text=st.from_regex(r"[A-Z]{2}-[A-Z]{2}-[0-9]{8}", fullmatch=True),
    lang=st.sampled_from(["en", "es"]),
)
def test_every_case_number_round_trips(text: str, lang: str) -> None:
    code = as_lang(lang)
    assert extract("id", f"My case number is {say_id(text, code)}.", code) == [
        text.replace("-", "")
    ]


@settings(max_examples=200, deadline=None)
@given(
    d=st.from_regex(r"[2-9][0-9]{2}[2-9][0-9]{6}", fullmatch=True),
    lang=st.sampled_from(["en", "es"]),
)
def test_every_phone_number_round_trips(d: str, lang: str) -> None:
    code = as_lang(lang)
    assert extract("phone", say_phone(d, code), code) == [f"+1{d}"]


@settings(max_examples=200, deadline=None)
@given(n=st.integers(min_value=0, max_value=999_999_999), lang=st.sampled_from(["en", "es"]))
def test_every_cardinal_reads_back(n: int, lang: str) -> None:
    code = as_lang(lang)
    assert read_numbers(cardinal(n, code), code) == str(n)


@settings(max_examples=100, deadline=None)
@given(
    digits_text=st.from_regex(r"[0-9]{2,12}", fullmatch=True), lang=st.sampled_from(["en", "es"])
)
def test_every_digit_string_reads_back(digits_text: str, lang: str) -> None:
    code = as_lang(lang)
    assert read_numbers(digits(digits_text, code), code) == digits_text


@settings(max_examples=300, deadline=None)
@given(day=DAYS)
def test_every_numeric_english_date_round_trips(day: date) -> None:
    from noticewise.speech.data.scripts import date_forms

    for text, year_said in date_forms(day.isoformat(), "en").values():
        want = day.isoformat() if year_said else f"--{day.month:02d}-{day.day:02d}"
        assert extract("date", f"I have until {text}.", "en") == [want], text


def test_consecutive_days_never_read_the_same() -> None:
    start = date(2026, 1, 1)
    for lang in ("en", "es"):
        seen = {
            extract("date", say_date(start + timedelta(days=i), lang), lang)[0] for i in range(366)
        }  # type: ignore[arg-type]
        assert len(seen) == 366
