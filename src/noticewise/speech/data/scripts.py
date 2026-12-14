"""Prompts to speak: questions about notices and sentences that state one value.

Prompts come from the 2C notices of one split, so test values stay in test: a speaker
assigned to val reads val prompts. The 2C split ``test_unseen_layout`` counts as test here.

- **questions:** every question the notice supports (answerable or not), worded with a 2C
  template (English) or its Spanish translation (machine-written, flagged unreviewed);
- **entities:** a short sentence stating one value in a spoken form, written in words so a
  person or a TTS voice says exactly that form. Forms vary the way people say values:
  "December fourth, twenty twenty-six", "the fourth of December, twenty twenty-six",
  "twelve four, twenty twenty-six" and "December fourth" (no year), and so on per type.

The prompt id is a hash of its content, so a rebuilt script keeps its ids.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Final, Literal

from noticewise.data.schema import Notice
from noticewise.speech.answers import NoticeQuestion
from noticewise.speech.data.truth import notice_questions
from noticewise.speech.numbers import Lang, cardinal, ordinal, year
from noticewise.speech.schema import EntityKind
from noticewise.speech.verbalize import MONTHS, say_id, say_money, say_phone, say_text

SpeechSplit = Literal["val", "test"]
SPEECH_SPLIT_OF: Final[dict[str, SpeechSplit]] = {
    "val": "val",
    "test": "test",
    "test_unseen_layout": "test",
}

ENTITY_SENTENCES: Final[dict[str, dict[EntityKind, tuple[str, ...]]]] = {
    "en": {
        "date": (
            "The letter says I have until {value}.",
            "My deadline is {value}.",
            "They need it by {value}.",
        ),
        "money": ("They say my income is {value}.", "The premium is {value} a month."),
        "id": ("My case number is {value}.",),
        "phone": ("The number to call is {value}.",),
    },
    # Machine-written, not yet reviewed by a native speaker.
    "es": {
        "date": (
            "La carta dice que tengo hasta el {value}.",
            "Mi fecha límite es el {value}.",
            "Lo necesitan para el {value}.",
        ),
        "money": ("Dicen que mi ingreso es de {value}.", "La prima es de {value} al mes."),
        "id": ("Mi número de caso es {value}.",),
        "phone": ("El número para llamar es el {value}.",),
    },
}


@dataclass(frozen=True)
class Prompt:
    prompt_id: str
    split: SpeechSplit
    language: Lang
    kind: Literal["question", "entity"]
    notice_id: str
    text: str
    style: str
    qtype: str | None = None
    document: str | None = None
    answerable: bool | None = None
    entity_kind: EntityKind | None = None
    entity_value: str | None = None
    year_said: bool = True
    machine_translated: bool = False

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> Prompt:
        return cls(**data)


def _digest(*parts: object) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()


def _pick(options: Sequence[str], *key: object) -> str:
    return options[int(_digest(*key)[:8], 16) % len(options)]


def _prompt_id(lang: str, kind: str, notice_id: str, text: str) -> str:
    return "sp_" + _digest(lang, kind, notice_id, text)[:12]


# ------------------------------------------------------------------------- spoken forms


def date_forms(value: str, lang: Lang) -> dict[str, tuple[str, bool]]:
    """{style: (spoken date, year said)} for one ISO date."""
    d = date.fromisoformat(value)
    month = MONTHS[lang][d.month - 1]
    if lang == "en":
        return {
            "month_day_year": (f"{month} {ordinal(d.day, 'en')}, {year(d.year, 'en')}", True),
            "day_of_month_year": (
                f"the {ordinal(d.day, 'en')} of {month}, {year(d.year, 'en')}",
                True,
            ),
            "numeric": (
                f"{cardinal(d.month, 'en')} {cardinal(d.day, 'en')}, {year(d.year, 'en')}",
                True,
            ),
            "month_day": (f"{month} {ordinal(d.day, 'en')}", False),
        }
    return {
        "day_month_year": (f"{ordinal(d.day, 'es')} de {month} de {year(d.year, 'es')}", True),
        "day_month": (f"{ordinal(d.day, 'es')} de {month}", False),
    }


def money_forms(value: str, lang: Lang) -> dict[str, tuple[str, bool]]:
    forms = {"words": (say_money(value, lang), True)}
    amount = Decimal(value)
    whole = int(amount)
    if lang == "en" and amount == whole and whole % 100 == 0 and 1000 < whole < 10000:
        forms["hundreds"] = (f"{cardinal(whole // 100, 'en')} hundred dollars", True)
    return forms


def id_forms(value: str, lang: Lang) -> dict[str, tuple[str, bool]]:
    return {"grouped": (say_id(value, lang), True)}


def phone_forms(value: str, lang: Lang) -> dict[str, tuple[str, bool]]:
    forms = {"grouped": (say_phone(value, lang), True)}
    if lang == "en":
        forms["oh"] = (say_phone(value, lang).replace("zero", "oh"), True)
    return forms


FORMS: Final = {"date": date_forms, "money": money_forms, "id": id_forms, "phone": phone_forms}


# ------------------------------------------------------------------------- prompts


def _question_text(
    q: NoticeQuestion,
    lang: Lang,
    templates_en: Mapping[str, Sequence[str]],
    templates_es: Mapping[str, Sequence[str]],
    notice_id: str,
) -> str:
    templates = templates_en if lang == "en" else templates_es
    template = _pick(templates[q.qtype], notice_id, q.key, lang)
    return template.format(document=say_text(q.document or "", lang))


def question_prompts(
    notice: Notice,
    split: SpeechSplit,
    lang: Lang,
    templates_en: Mapping[str, Sequence[str]],
    templates_es: Mapping[str, Sequence[str]],
) -> list[Prompt]:
    out = []
    for q in notice_questions(notice):
        text = _question_text(q, lang, templates_en, templates_es, notice.notice_id)
        out.append(
            Prompt(
                prompt_id=_prompt_id(lang, "question", notice.notice_id, text),
                split=split,
                language=lang,
                kind="question",
                notice_id=notice.notice_id,
                text=text,
                style="template",
                qtype=q.qtype,
                document=q.document,
                answerable=q.answerable,
                machine_translated=lang != "en",
            )
        )
    return out


def entity_values(notice: Notice) -> list[tuple[EntityKind, str]]:
    """One value per entity type the notice prints, from its question specs."""
    out: list[tuple[EntityKind, str]] = []
    seen: set[tuple[EntityKind, str]] = set()
    for q in notice_questions(notice):
        kind, value = q.entity_kind, q.entity_value
        if kind is None or value is None or q.qtype == "ssn" or (kind, value) in seen:
            continue
        if q.qtype in ("hearing_request_deadline", "item_deadline", "earliest_item_deadline"):
            continue  # the response deadline is the date; one date per notice is enough
        seen.add((kind, value))
        out.append((kind, value))
    return out


def entity_prompts(notice: Notice, split: SpeechSplit, lang: Lang) -> list[Prompt]:
    out = []
    for kind, value in entity_values(notice):
        forms = FORMS[kind](value, lang)
        style = _pick(sorted(forms), notice.notice_id, kind, lang, "style")
        spoken, year_said = forms[style]
        sentence = _pick(ENTITY_SENTENCES[lang][kind], notice.notice_id, kind, lang, "sentence")
        text = sentence.format(value=spoken)
        out.append(
            Prompt(
                prompt_id=_prompt_id(lang, "entity", notice.notice_id, text),
                split=split,
                language=lang,
                kind="entity",
                notice_id=notice.notice_id,
                text=text,
                style=f"{kind}:{style}",
                entity_kind=kind,
                entity_value=value,
                year_said=year_said,
                machine_translated=lang != "en",
            )
        )
    return out


def build_prompts(
    notices: Iterable[tuple[Notice, str]],
    languages: Sequence[Lang],
    templates_en: Mapping[str, Sequence[str]],
    templates_es: Mapping[str, Sequence[str]],
) -> list[Prompt]:
    """Every prompt for ``(notice, 2C split)`` pairs of the evaluation splits, sorted."""
    out: list[Prompt] = []
    for notice, split_2c in notices:
        split = SPEECH_SPLIT_OF.get(split_2c)
        if split is None:
            continue  # train and calibration notices never become speech prompts
        for lang in languages:
            out += question_prompts(notice, split, lang, templates_en, templates_es)
            out += entity_prompts(notice, split, lang)
    return sorted(out, key=lambda p: (p.split, p.language, p.notice_id, p.kind, p.prompt_id))


def digits_check(prompts: Iterable[Prompt]) -> list[str]:
    """Prompt ids whose text has a digit (a reader would choose the spoken form)."""
    return [p.prompt_id for p in prompts if any(c.isdigit() for c in p.text)]


def dumps(prompts: Iterable[Prompt]) -> str:
    return "".join(
        json.dumps(p.to_json(), sort_keys=True, ensure_ascii=False) + "\n" for p in prompts
    )
