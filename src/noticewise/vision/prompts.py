"""Prompt texts for both pipelines. Changing any text changes its hash and so every cache
key that uses it; old cached outputs are then simply not found.

- Pipeline B (``vlm``): ``schema`` (a short instruction and the field names) or
  ``guarded`` (field definitions, the warning about other dates, and the rule to write
  NOT_ON_PAGE or ILLEGIBLE instead of guessing).
- Pipeline A (``ocr_llm``): always the field definitions (a text model has no picture to
  go by); its prompt knob is how the OCR text is laid out: ``plain`` lines or ``layout``
  lines with their position on the page.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Final, Literal

from noticewise.vision.schema import BOX_SCALE, ILLEGIBLE, NOT_ON_PAGE

VlmPrompt = Literal["schema", "guarded"]
TextPrompt = Literal["plain", "layout"]

FIELD_GUIDE: Final = f"""Fields:
- response_deadline: the date by which the reader must respond or send what is asked for.
  Not the notice date, the printed date, the coverage end date or the hearing deadline.
- deadline_type: received_by if the response must be received by that date, postmarked_by
  if it must be postmarked by then, not_stated if the page does not say.
- hearing_request_deadline: the last day to ask for a fair hearing.
- notice_date: the date of the notice.
- case_number: the case number (not a reference ID or a form number).
- office_phone: the office's main phone number (not a TTY or language line number).
- income_on_file: the monthly household income the agency has on file.
- income_limit: the monthly income limit for the household's size.
- premium: the monthly premium.
- household_size: the household size, as printed.
- ssn: the Social Security number exactly as printed, masking included (some notices
  print only its last four digits after Xs).
- documents: every requested document, each with its own due date when the page gives
  one per document (due is "" otherwise).
Copy every value exactly as printed on this page. Write {NOT_ON_PAGE} as the value when a
field is not on this page and {ILLEGIBLE} when it is printed but you cannot read it.
Never guess, infer or compute a value."""

VLM_SYSTEM: Final = "You read one page of a letter and report what is printed on it as JSON."

_VLM_SCHEMA: Final = (
    "Extract these fields from this page: response_deadline, deadline_type, "
    "hearing_request_deadline, notice_date, case_number, office_phone, income_on_file, "
    "income_limit, premium, household_size, ssn and documents (each requested document "
    "with its due date). Copy each value exactly as printed. bbox_2d is the box of the "
    f"value as [x1, y1, x2, y2] on a 0-{BOX_SCALE} scale. Write {NOT_ON_PAGE} as the value "
    f"when a field is not on this page and {ILLEGIBLE} when it is printed but unreadable."
)

_VLM_GUARDED: Final = (
    "Extract the fields below from this page as JSON.\n"
    f"{FIELD_GUIDE}\n"
    "Notices print several dates. Only the date by which the reader must respond is the "
    "response_deadline. "
    f"bbox_2d is the box of the value as [x1, y1, x2, y2] on a 0-{BOX_SCALE} scale."
)

TEXT_SYSTEM: Final = (
    "You read the OCR text of one page of a letter and report what is printed on it as "
    "JSON. Each line starts with its id in brackets. For every value, lines lists the ids "
    "of the lines it came from.\n" + FIELD_GUIDE
)


def vlm_prompt(name: VlmPrompt) -> tuple[str, str]:
    """(system, user) for pipeline B."""
    return VLM_SYSTEM, _VLM_SCHEMA if name == "schema" else _VLM_GUARDED


def text_lines(
    lines: Sequence[tuple[int, str, tuple[float, float, float, float]]],
    size: tuple[int, int],
    layout: TextPrompt,
) -> str:
    """The OCR text as numbered lines; ``layout`` adds each line's position (0-1000)."""
    width, height = size
    out = []
    for line_id, text, box in lines:
        if layout == "layout":
            x = round(box[0] / width * BOX_SCALE)
            y = round(box[1] / height * BOX_SCALE)
            out.append(f"[{line_id}] (x={x}, y={y}) {text}")
        else:
            out.append(f"[{line_id}] {text}")
    return "\n".join(out)


def text_prompt(user_text: str) -> tuple[str, str]:
    """(system, user) for pipeline A."""
    return TEXT_SYSTEM, "OCR text of the page:\n" + user_text


def sha256(*parts: str) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part.encode())
        digest.update(b"\0")
    return digest.hexdigest()
