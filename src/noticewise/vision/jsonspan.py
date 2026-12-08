"""A JSON parser that remembers where every string value is in the raw text.

The confidence of a value is computed from the tokens that produced *its characters*
(``noticewise.vision.confidence``), so the parser must return each string together with
its character span in the model output. Only what a constrained decoder can emit is
supported: objects, arrays, strings, numbers, ``true``, ``false`` and ``null``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Final

_WS: Final = " \t\n\r"
_NUMBER_CHARS: Final = "+-0123456789.eE"
_LITERALS: Final = {"true": True, "false": False, "null": None}


class JsonSpanError(ValueError):
    """The text is not one complete JSON value."""


@dataclass(frozen=True)
class Span:
    """A string value and the character range of its content (quotes excluded)."""

    value: str
    start: int
    end: int


Node = dict[str, "Node"] | list["Node"] | Span | int | float | bool | None


class _Parser:
    def __init__(self, text: str) -> None:
        self.text = text
        self.pos = 0

    def _skip(self) -> None:
        while self.pos < len(self.text) and self.text[self.pos] in _WS:
            self.pos += 1

    def _peek(self) -> str:
        self._skip()
        if self.pos >= len(self.text):
            raise JsonSpanError("unexpected end of output")
        return self.text[self.pos]

    def _expect(self, char: str) -> None:
        if self._peek() != char:
            raise JsonSpanError(f"expected {char!r} at {self.pos}, got {self.text[self.pos]!r}")
        self.pos += 1

    def value(self) -> Node:
        char = self._peek()
        if char == "{":
            return self._object()
        if char == "[":
            return self._array()
        if char == '"':
            return self._string()
        for word, literal in _LITERALS.items():
            if self.text.startswith(word, self.pos):
                self.pos += len(word)
                return literal
        return self._number()

    def _object(self) -> dict[str, Node]:
        self._expect("{")
        out: dict[str, Node] = {}
        if self._peek() == "}":
            self.pos += 1
            return out
        while True:
            key = self._string().value
            self._expect(":")
            out[key] = self.value()
            if self._peek() == ",":
                self.pos += 1
                continue
            self._expect("}")
            return out

    def _array(self) -> list[Node]:
        self._expect("[")
        out: list[Node] = []
        if self._peek() == "]":
            self.pos += 1
            return out
        while True:
            out.append(self.value())
            if self._peek() == ",":
                self.pos += 1
                continue
            self._expect("]")
            return out

    def _string(self) -> Span:
        self._expect('"')
        start = self.pos
        escaped = False
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                end = self.pos
                self.pos += 1
                try:
                    decoded = json.loads(self.text[start - 1 : self.pos])
                except json.JSONDecodeError as exc:
                    raise JsonSpanError(f"bad string at {start}: {exc}") from exc
                return Span(str(decoded), start, end)
            self.pos += 1
        raise JsonSpanError("unterminated string")

    def _number(self) -> int | float:
        start = self.pos
        while self.pos < len(self.text) and self.text[self.pos] in _NUMBER_CHARS:
            self.pos += 1
        raw = self.text[start : self.pos]
        try:
            number = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise JsonSpanError(f"bad value at {start}: {raw!r}") from exc
        if not isinstance(number, int | float):  # pragma: no cover - the charset admits numbers
            raise JsonSpanError(f"bad value at {start}: {raw!r}")
        return number


def parse(text: str) -> Node:
    """Parse one JSON value; trailing whitespace is allowed, anything else is an error."""
    parser = _Parser(text)
    node = parser.value()
    parser._skip()
    if parser.pos != len(text):
        raise JsonSpanError(f"trailing text at {parser.pos}")
    return node


def plain(node: Node) -> Any:
    """The node as ordinary Python values (spans become their strings)."""
    if isinstance(node, Span):
        return node.value
    if isinstance(node, dict):
        return {k: plain(v) for k, v in node.items()}
    if isinstance(node, list):
        return [plain(v) for v in node]
    return node
