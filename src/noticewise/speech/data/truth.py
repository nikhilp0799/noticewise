"""The questions and facts of a ground-truth notice, from the 2C question specs.

Data tooling, not product code: it builds on ``noticewise.data.dataset.questions``, which
reaches the 2C photo tooling and with it PyMuPDF (AGPL, a reviewed exception for data
tooling only; tests/test_licences.py). The product side (``noticewise.speech.answers``,
the cascade, the session) only receives ``NoticeQuestion`` values.

The questions are the 2C question specs of the whole notice (``specs_for``): unlike Step 3
there is no image, so a value is answerable when the notice prints it anywhere (a masked
or absent SSN is not).
"""

from __future__ import annotations

from noticewise.data.dataset.questions import specs_for
from noticewise.data.schema import Notice
from noticewise.speech.answers import DUE_PREFIX, NOT_SHOWN, NoticeQuestion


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
