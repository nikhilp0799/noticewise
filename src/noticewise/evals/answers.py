"""Answer normalisation and scoring for the evaluation question set (Step 2C).

Step 3 (document reading) and Step 8 (the evaluation harness) score predictions with this
module, so the rules live in one place:

- a prediction and the ground truth go through the same ``normalize`` for their kind;
- abstaining means ``None`` or the phrase ``"insufficient evidence"`` (case and spacing do
  not matter) and nothing else; any other text that cannot be read as the question's kind
  is ``invalid``;
- six outcomes: ``correct``, ``wrong``, ``missed`` (abstained although the answer is on the
  image), ``abstained`` (correctly), ``unsupported`` (answered although it is not on the
  image) and ``invalid``;
- **dangerous** errors are wrong or unsupported dates and deadlines. Abstaining is never
  dangerous: a ``missed`` answer is a failure, not a dangerous one. A deadline type answered
  ``postmarked_by`` when the notice says ``received_by`` is dangerous on its own (the user
  would mail too late); the reverse mistake is the conservative one and is not.
"""

from __future__ import annotations

import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Final, Literal

Kind = Literal["date", "deadline", "money", "phone", "id", "ssn", "documents"]
Outcome = Literal["correct", "wrong", "missed", "abstained", "unsupported", "invalid"]
DeadlineType = Literal["received_by", "postmarked_by"]

KINDS: Final[tuple[Kind, ...]] = ("date", "deadline", "money", "phone", "id", "ssn", "documents")
OUTCOMES: Final[tuple[Outcome, ...]] = (
    "correct",
    "wrong",
    "missed",
    "abstained",
    "unsupported",
    "invalid",
)
ABSTAIN: Final = "insufficient evidence"
DATE_KINDS: Final = frozenset({"date", "deadline"})

_MONTH_NUMBERS: Final = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
_MONTH = (
    r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_ISO_RE: Final = re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_US_RE: Final = re.compile(r"(?<![\d-])(\d{1,2})[/-](\d{1,2})[/-](\d{4})(?!\d)")
_MONTH_FIRST_RE: Final = re.compile(
    rf"\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})(?!\d)", re.IGNORECASE
)
_DAY_FIRST_RE: Final = re.compile(
    rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MONTH},?\s+(\d{{4}})(?!\d)", re.IGNORECASE
)
_MONTH_DAY_RE: Final = re.compile(rf"\b{_MONTH}\s+(\d{{1,2}})(?!\d)", re.IGNORECASE)
_MONEY_RE: Final = re.compile(r"^(\d+)(?:\.(\d{1,2}))?$")
_PHONE_DIGITS: Final = 10
_SSN_DIGITS: Final = 9
_TRAILING_PUNCT: Final = ".,;:"


class InvalidAnswerError(ValueError):
    """A prediction that cannot be read as the question's kind."""


# ------------------------------------------------------------------------- normalisation


def is_abstention(prediction: object) -> bool:
    if prediction is None:
        return True
    return isinstance(prediction, str) and " ".join(prediction.lower().split()) == ABSTAIN


def _text(value: object, kind: str) -> str:
    if not isinstance(value, str):
        raise InvalidAnswerError(f"a {kind} answer must be text, got {type(value).__name__}")
    return value


def _dates_in(text: str) -> set[date]:
    found: set[date] = set()
    try:
        for m in _ISO_RE.finditer(text):
            found.add(date(int(m[1]), int(m[2]), int(m[3])))
        for m in _US_RE.finditer(text):
            found.add(date(int(m[3]), int(m[1]), int(m[2])))
        for m in _MONTH_FIRST_RE.finditer(text):
            found.add(date(int(m[3]), _MONTH_NUMBERS[m[1][:3].lower()], int(m[2])))
        for m in _DAY_FIRST_RE.finditer(text):
            found.add(date(int(m[3]), _MONTH_NUMBERS[m[2][:3].lower()], int(m[1])))
    except ValueError as exc:
        raise InvalidAnswerError(f"not a calendar date in {text!r}: {exc}") from exc
    return found


def normalize_date(value: object) -> str:
    """ISO date. Exactly one distinct date must appear in the text (US month/day order).

    A month and day without a year next to a full date ("December 1 or December 15, 2026")
    counts as a second date, so hedged answers are invalid.
    """
    if isinstance(value, date):
        return value.isoformat()
    text = _text(value, "date")
    found = _dates_in(text)
    mentioned = {(m[1][:3].lower(), int(m[2])) for m in _MONTH_DAY_RE.finditer(text)}
    if any(
        (_MONTH_NUMBERS[mon], day) not in {(d.month, d.day) for d in found}
        for mon, day in mentioned
    ):
        raise InvalidAnswerError(f"a date without a year in {text!r}")
    if len(found) != 1:
        raise InvalidAnswerError(f"expected exactly one date in {text!r}, found {len(found)}")
    return found.pop().isoformat()


def _deadline_type(text: str) -> DeadlineType | None:
    low = text.lower()
    postmark, receive = "postmark" in low, "receiv" in low
    if postmark == receive:
        return None
    return "postmarked_by" if postmark else "received_by"


def normalize_deadline(value: object) -> dict[str, str | None]:
    """``{"date": ISO, "deadline_type": received_by | postmarked_by | None}``."""
    if isinstance(value, Mapping):
        kind = value.get("deadline_type")
        if kind not in (None, "received_by", "postmarked_by"):
            kind = _deadline_type(_text(kind, "deadline type"))
        return {"date": normalize_date(value.get("date")), "deadline_type": kind}
    text = _text(value, "deadline")
    return {"date": normalize_date(text), "deadline_type": _deadline_type(text)}


def normalize_money(value: object) -> str:
    """Decimal with 2 places, as text (``"1650.00"``)."""
    if isinstance(value, int | float | Decimal) and not isinstance(value, bool):
        text = str(value)
    else:
        text = _text(value, "money")
    cleaned = re.sub(r"(?i)usd|\$|,|\s", "", text)
    if not _MONEY_RE.match(cleaned):
        raise InvalidAnswerError(f"not an amount: {text!r}")
    try:
        return str(Decimal(cleaned).quantize(Decimal("0.01")))
    except InvalidOperation as exc:  # pragma: no cover - the regex admits only digits
        raise InvalidAnswerError(f"not an amount: {text!r}") from exc


def normalize_phone(value: object) -> str:
    """E.164 for a North American number (``+12075550123``)."""
    digits = re.sub(r"\D", "", _text(value, "phone"))
    if len(digits) == _PHONE_DIGITS + 1 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != _PHONE_DIGITS:
        raise InvalidAnswerError(f"not a 10-digit phone number: {value!r}")
    return "+1" + digits


def normalize_id(value: object) -> str:
    """Letters and digits only, upper case: ``wm-rn-12345678`` equals ``WMRN12345678``."""
    out = re.sub(r"[^A-Za-z0-9]", "", _text(value, "id")).upper()
    if not out:
        raise InvalidAnswerError(f"no letters or digits in {value!r}")
    return out


def normalize_ssn(value: object) -> str:
    digits = re.sub(r"\D", "", _text(value, "ssn"))
    if len(digits) != _SSN_DIGITS:
        raise InvalidAnswerError(f"an SSN has 9 digits: {value!r}")
    return f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"


def normalize_document(text: str) -> str:
    folded = " ".join(unicodedata.normalize("NFKC", text).casefold().split())
    return folded.rstrip(_TRAILING_PUNCT).strip()


def normalize_documents(value: object) -> tuple[str, ...]:
    """Sorted, de-duplicated document names. Text is split on new lines and semicolons."""
    if isinstance(value, str):
        items: Sequence[object] = re.split(r"[\n;]", value)
    elif isinstance(value, list | tuple):
        items = value
    else:
        raise InvalidAnswerError(f"a document list must be a list, got {type(value).__name__}")
    out = sorted({normalize_document(_text(v, "document")) for v in items} - {""})
    if not out:
        raise InvalidAnswerError("empty document list")
    return tuple(out)


def normalize(kind: Kind, value: object) -> Any:
    """The canonical form of ``value`` for its kind; raises ``InvalidAnswerError``."""
    if kind == "date":
        return normalize_date(value)
    if kind == "deadline":
        return normalize_deadline(value)
    if kind == "money":
        return normalize_money(value)
    if kind == "phone":
        return normalize_phone(value)
    if kind == "id":
        return normalize_id(value)
    if kind == "ssn":
        return normalize_ssn(value)
    return normalize_documents(value)


# ------------------------------------------------------------------------- scoring


@dataclass(frozen=True)
class Score:
    outcome: Outcome
    dangerous: bool = False
    credit: float = 0.0  # 1 for correct; F1 for a partly right document list
    parts: dict[str, bool] = field(default_factory=dict)  # deadline: date and type
    date_error_days: int | None = None  # prediction minus truth

    @property
    def correct(self) -> bool:
        return self.outcome == "correct"


def _f1(truth: tuple[str, ...], pred: tuple[str, ...]) -> float:
    hits = len(set(truth) & set(pred))
    if not hits:
        return 0.0
    precision, recall = hits / len(pred), hits / len(truth)
    return 2 * precision * recall / (precision + recall)


def _days(pred: str, truth: str) -> int:
    return (date.fromisoformat(pred) - date.fromisoformat(truth)).days


def score(kind: Kind, truth: object, answerable: bool, prediction: object) -> Score:
    """Score one prediction against the ground truth of one question."""
    if is_abstention(prediction):
        return Score("missed" if answerable else "abstained", credit=0.0 if answerable else 1.0)
    try:
        pred = normalize(kind, prediction)
    except InvalidAnswerError:
        return Score("invalid")
    if not answerable:
        return Score("unsupported", dangerous=kind in DATE_KINDS)
    gold = normalize(kind, truth)
    if kind == "deadline":
        date_ok = pred["date"] == gold["date"]
        type_ok = pred["deadline_type"] == gold["deadline_type"]
        unsafe_type = gold["deadline_type"] == "received_by" and (
            pred["deadline_type"] == "postmarked_by"
        )
        ok = date_ok and type_ok
        return Score(
            "correct" if ok else "wrong",
            dangerous=not date_ok or unsafe_type,
            credit=1.0 if ok else 0.0,
            parts={"date": date_ok, "deadline_type": type_ok},
            date_error_days=_days(pred["date"], gold["date"]),
        )
    if pred == gold:
        return Score("correct", credit=1.0, date_error_days=0 if kind == "date" else None)
    if kind == "documents":
        return Score("wrong", credit=round(_f1(gold, pred), 4))
    if kind == "date":
        return Score("wrong", dangerous=True, date_error_days=_days(pred, gold))
    return Score("wrong")


def score_question(question: Mapping[str, Any], prediction: object) -> Score:
    """Score a prediction for one ``questions.jsonl`` record."""
    return score(question["kind"], question["answer"], question["answerable"], prediction)


# ------------------------------------------------------------------------- aggregates


def _rate(num: int | float, den: int) -> float | None:
    return round(num / den, 4) if den else None


def summarize(rows: Iterable[tuple[Mapping[str, Any], Score]]) -> dict[str, Any]:
    """Headline metrics over scored questions."""
    rows = list(rows)
    outcomes = Counter(s.outcome for _, s in rows)
    answerable = sum(1 for q, _ in rows if q["answerable"])
    unanswerable = len(rows) - answerable
    dated = sum(1 for q, _ in rows if q["kind"] in DATE_KINDS)
    abstentions = outcomes["abstained"] + outcomes["missed"]
    return {
        "questions": len(rows),
        "answerable": answerable,
        "unanswerable": unanswerable,
        "outcomes": {o: outcomes[o] for o in OUTCOMES},
        "accuracy": _rate(outcomes["correct"], answerable),
        "coverage": _rate(answerable - outcomes["missed"], answerable),
        "abstention_recall": _rate(outcomes["abstained"], unanswerable),
        "abstention_precision": _rate(outcomes["abstained"], abstentions),
        "dangerous": sum(s.dangerous for _, s in rows),
        "dangerous_rate": _rate(sum(s.dangerous for _, s in rows), dated),
        "invalid_rate": _rate(outcomes["invalid"], len(rows)),
        "mean_credit": round(statistics.fmean(s.credit for _, s in rows), 4) if rows else None,
    }


def summarize_by(
    rows: Iterable[tuple[Mapping[str, Any], Score]], key: str
) -> dict[str, dict[str, Any]]:
    """``summarize`` per value of ``question[key]`` (type, split, source, image_variant…)."""
    groups: dict[str, list[tuple[Mapping[str, Any], Score]]] = defaultdict(list)
    for q, s in rows:
        groups[str(q.get(key))].append((q, s))
    return {name: summarize(groups[name]) for name in sorted(groups)}
