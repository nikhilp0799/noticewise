"""What a voice turn can be asked about a notice, and the spoken answer (decision 5).

The questions are the 2C question specs of the whole notice (``specs_for``): unlike Step 3
there is no image, so a value is answerable when the notice prints it anywhere (a masked
or absent SSN is not). The answer comes from ground truth through a fixed template per
question type and language; the value goes through the verbaliser (decision 8) unless the
``verbalizer_off`` ablation hands the TTS the printed text instead.

The first sentence holds the value, so the value is what the TTS streams first.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

from noticewise.data.dataset.questions import specs_for
from noticewise.data.schema import Notice
from noticewise.evals.answers import Kind
from noticewise.speech.numbers import Lang
from noticewise.speech.schema import EntityKind
from noticewise.speech.verbalize import (
    say_date,
    say_id,
    say_list,
    say_money,
    say_phone,
    say_ssn,
    say_text,
)

ENTITY_OF: Final[dict[Kind, EntityKind | None]] = {
    "date": "date",
    "deadline": "date",
    "money": "money",
    "id": "id",
    "phone": "phone",
    "ssn": "id",
    "documents": None,
}

TEMPLATES: Final[dict[str, dict[str, str]]] = {
    "en": {
        "received_by": "Your response must be received by {value}.",
        "postmarked_by": "Your response must be postmarked by {value}.",
        "hearing_request_deadline": "The last day to ask for a fair hearing is {value}.",
        "requested_documents": "They are asking for: {value}.",
        "income_on_file": "The notice lists your monthly household income as {value}.",
        "income_limit": "The monthly income limit for your household is {value}.",
        "premium": "Your monthly premium is {value}.",
        "case_number": "Your case number is {value}.",
        "office_phone": "The office phone number is {value}.",
        "ssn": "The Social Security number on the notice is {value}.",
        "earliest_item_deadline": "The first item is due {value}.",
        "item_deadline": "That item is due {value}.",
        "not_on_notice": "I can't find that on this notice.",
        "unclear": "Sorry, I didn't catch that. Could you say it again?",
    },
    # Machine-written, not yet reviewed by a native speaker.
    "es": {
        "received_by": "Su respuesta tiene que llegar a más tardar el {value}.",
        "postmarked_by": "Su respuesta tiene que tener matasellos a más tardar del {value}.",
        "hearing_request_deadline": (
            "El último día para pedir una audiencia imparcial es el {value}."
        ),
        "requested_documents": "Le piden: {value}.",
        "income_on_file": "El aviso indica un ingreso mensual del hogar de {value}.",
        "income_limit": "El límite de ingreso mensual para su hogar es de {value}.",
        "premium": "Su prima mensual es de {value}.",
        "case_number": "Su número de caso es {value}.",
        "office_phone": "El teléfono de la oficina es {value}.",
        "ssn": "El número de Seguro Social del aviso es {value}.",
        "earliest_item_deadline": "El primer documento vence el {value}.",
        "item_deadline": "Ese documento vence el {value}.",
        "not_on_notice": "No encuentro eso en este aviso.",
        "unclear": "Perdón, no le entendí. ¿Puede repetirlo?",
    },
}


@dataclass(frozen=True)
class NoticeQuestion:
    """One thing that can be asked about one notice, with its ground truth."""

    qtype: str
    kind: Kind
    answer: Any  # the 2C answer; None when the notice does not print it
    printed: tuple[str, ...]  # the value as printed, for the verbaliser-off ablation
    document: str | None = None

    @property
    def answerable(self) -> bool:
        return self.answer is not None

    @property
    def entity_kind(self) -> EntityKind | None:
        return ENTITY_OF[self.kind]

    @property
    def entity_value(self) -> str | None:
        """The value as the entity scorer expects it (ISO date, amount, id, E.164)."""
        if self.answer is None or self.entity_kind is None:
            return None
        if self.kind == "deadline":
            return str(self.answer["date"])
        return str(self.answer)

    @property
    def key(self) -> str:
        return self.qtype if self.document is None else f"{self.qtype}:{self.document}"


def notice_questions(notice: Notice) -> list[NoticeQuestion]:
    out = []
    for spec in specs_for(notice):
        answer = None if spec.forced_reason is not None else spec.answer
        document = spec.params.get("document")
        out.append(
            NoticeQuestion(
                qtype=spec.type,
                kind=spec.kind,
                answer=answer,
                printed=spec.answer_text,
                document=None if document is None else str(document),
            )
        )
    return out


def documents_of(notice: Notice) -> tuple[str, ...]:
    return tuple(d.text for d in notice.fields.requested_documents)


def _spoken_value(q: NoticeQuestion, lang: Lang) -> str:
    a = q.answer
    if q.kind == "deadline":
        return say_date(a["date"], lang)
    if q.kind == "date":
        return say_date(a, lang)
    if q.kind == "money":
        return say_money(a, lang)
    if q.kind == "phone":
        return say_phone(a, lang)
    if q.kind == "ssn":
        return say_ssn(a, lang)
    if q.kind == "id":
        return say_id(a, lang)
    return say_list([say_text(str(x), lang) for x in a], lang)


def _printed_value(q: NoticeQuestion, lang: Lang) -> str:
    if q.kind == "documents":
        return say_list(list(q.printed), lang)
    return q.printed[0] if q.printed else str(q.answer)


def _template(q: NoticeQuestion, lang: Lang) -> str:
    if q.kind == "deadline":
        return TEMPLATES[lang][str(q.answer["deadline_type"])]
    return TEMPLATES[lang][q.qtype]


def spoken_answer(q: NoticeQuestion | None, lang: Lang, *, verbalize: bool = True) -> str:
    """The text the TTS reads for ``q`` (None: the question was unclear)."""
    if q is None:
        return TEMPLATES[lang]["unclear"]
    if not q.answerable:
        return TEMPLATES[lang]["not_on_notice"]
    value = _spoken_value(q, lang) if verbalize else _printed_value(q, lang)
    return _template(q, lang).format(value=value)


def find_question(
    questions: list[NoticeQuestion], qtype: str, document: str | None
) -> NoticeQuestion | None:
    """The notice question an intent points at; None if it does not exist on this notice."""
    for q in questions:
        if q.qtype == qtype and (qtype != "item_deadline" or q.document == document):
            return q
    return None


DUE_PREFIX: Final = "due date for: "
NOT_SHOWN: Final = "not shown on this letter"


def facts_text(notice: Notice) -> str:
    """The notice's facts as written lines, the end-to-end model's context."""
    lines = []
    for q in notice_questions(notice):
        label = q.qtype.replace("_", " ")
        if q.document is not None:
            label = f"{DUE_PREFIX}{q.document}"
        if not q.answerable:
            lines.append(f"- {label}: {NOT_SHOWN}")
        elif q.kind == "deadline":
            printed = q.printed[0] if q.printed else q.answer["date"]
            lines.append(f"- {label}: {printed} ({q.answer['deadline_type']})")
        elif q.kind == "documents":
            lines.append(f"- {label}: {'; '.join(q.answer)}")
        else:
            lines.append(f"- {label}: {q.printed[0] if q.printed else q.answer}")
    return "\n".join(lines)
