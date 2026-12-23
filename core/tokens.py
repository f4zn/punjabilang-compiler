"""Lexical token representation and keyword table lookup.

Algorithm: Reserved-word recognition via identifier scanning followed by
table lookup (Aho, Lam, Sethi, Ullman — Dragon Book, 2nd ed., Section 3.4).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

KEYWORDS: tuple[str, ...] = (
    "shuru",
    "mukao",
    "rakh",
    "badal",
    "dass",
    "vekh",
    "warna",
    "dohra",
    "ruk",
    "ginti",
    "ashari",
    "lafz",
    "faisla",
    "sach",
    "jhoot",
)

KEYWORD_SET: frozenset[str] = frozenset(KEYWORDS)

TYPE_KEYWORDS: frozenset[str] = frozenset({"ginti", "ashari", "lafz", "faisla"})

OPERATOR_TERMINALS: tuple[str, ...] = (
    "==",
    "!=",
    "<=",
    ">=",
    "&&",
    "||",
    "=",
    "+",
    "-",
    "*",
    "/",
    "%",
    "<",
    ">",
    "!",
)

DELIMITER_TERMINALS: tuple[str, ...] = ("(", ")", "{", "}", ";")

EOF_TERMINAL: str = "$"


def keyword_lookup(lexeme: str) -> str:
    """Return the keyword terminal if lexeme is reserved, otherwise 'id'."""
    return lexeme if lexeme in KEYWORD_SET else "id"


@dataclass(frozen=True)
class Token:
    """A single lexical token with its real 1-based source position."""

    token_type: str
    lexeme: str
    value: str | int | float | bool | None
    line: int
    column: int
    accepting_state: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dictionary representation."""
        return {
            "token_type": self.token_type,
            "lexeme": self.lexeme,
            "value": self.value,
            "line": self.line,
            "column": self.column,
            "accepting_state": self.accepting_state,
        }
