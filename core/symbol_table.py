"""Scoped symbol-table snapshotting across compiler phases.

Algorithm: Scoped symbol-table snapshot model (Aho, Lam, Sethi, Ullman —
Dragon Book, 2nd ed., Section 2.7 & Section 6.3).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.tokens import Token

SYMBOL_TABLE_COLUMNS: tuple[str, ...] = (
    "Symbol",
    "Category",
    "Terminal",
    "Scope",
    "First Seen",
    "Phase Status",
    "DFA States",
    "Data Type",
    "Value",
)

UNCHANGED_GRAMMAR_MESSAGE: str = (
    "Symbol table unchanged: this phase works on the grammar, not on your program."
)


PHASE_STATUS_LEXICAL: str = "Registered in Lexical Phase"
PHASE_STATUS_SYNTAX: str = "Parsed in Syntax Phase"
PHASE_STATUS_SEMANTIC: str = "Checked in Semantic Phase"
PHASE_STATUS_EXECUTION: str = "Evaluated in Execution Phase"


def format_lexer_state(state_id: int) -> str:
    """Format a lexer DFA state id as S<n>."""
    return f"S{state_id}"


def format_lr_state(state_id: int) -> str:
    """Format an LR automaton state id as I<n>."""
    return f"I{state_id}"


def format_ashari(value: float) -> str:
    """Format an ashari float to <=4 decimals, keeping at least one decimal."""
    rounded = round(float(value), 4)
    text = f"{rounded:.4f}".rstrip("0")
    if text.endswith("."):
        text += "0"
    if text == "-0.0":
        return "0.0"
    return text


def format_value(value: Any, data_type: str | None = None) -> str:
    """Format a runtime value for dass output and the phase 6 symbol table."""
    if value is None:
        return "Unassigned"
    if data_type == "faisla" or isinstance(value, bool):
        return "sach" if bool(value) else "jhoot"
    if data_type == "ashari" or isinstance(value, float):
        return format_ashari(float(value))
    if data_type == "ginti" or isinstance(value, int):
        return str(int(value))
    return str(value)


@dataclass
class SymbolTableRow:
    """A single row of a symbol-table snapshot."""

    symbol: str
    first_seen: str
    phase_status: str
    dfa_states: list[str] = field(default_factory=list)
    scope: str = "Pending"
    data_type: str = "Pending"
    value: str = "Unassigned"
    category: str = "Identifier"
    terminal: str = "id"

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dict keyed by the 9 required columns."""
        return {
            "Symbol": self.symbol,
            "Category": self.category,
            "Terminal": self.terminal,
            "Scope": self.scope,
            "First Seen": self.first_seen,
            "Phase Status": self.phase_status,
            "DFA States": ", ".join(self.dfa_states),
            "Data Type": self.data_type,
            "Value": self.value,
        }


@dataclass
class SymbolTableSnapshot:
    """Immutable snapshot of the symbol table captured after a phase."""

    phase: int
    phase_name: str
    rows: list[SymbolTableRow] = field(default_factory=list)
    message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dictionary representation."""
        return {
            "phase": self.phase,
            "phase_name": self.phase_name,
            "columns": list(SYMBOL_TABLE_COLUMNS),
            "rows": [row.to_dict() for row in self.rows],
            "message": self.message,
        }


def make_unchanged_snapshot(phase: int, phase_name: str) -> SymbolTableSnapshot:
    """Return the required unchanged-table message for phases 2 and 3."""
    return SymbolTableSnapshot(
        phase=phase,
        phase_name=phase_name,
        rows=[],
        message=UNCHANGED_GRAMMAR_MESSAGE,
    )


def build_lexical_snapshot(tokens: list[Token]) -> SymbolTableSnapshot:
    """Build the phase 1 snapshot grouped by identifier name (only id tokens)."""
    grouped: dict[str, SymbolTableRow] = {}
    for tok in tokens:
        if tok.token_type != "id":
            continue
        state_label = (
            format_lexer_state(tok.accepting_state)
            if tok.accepting_state is not None
            else None
        )
        if tok.lexeme not in grouped:
            states = [state_label] if state_label is not None else []
            grouped[tok.lexeme] = SymbolTableRow(
                symbol=tok.lexeme,
                first_seen=f"Line {tok.line}, Col {tok.column}",
                phase_status=PHASE_STATUS_LEXICAL,
                dfa_states=states,
                scope="Pending",
                data_type="Pending",
                value="Unassigned",
            )
        elif (
            state_label is not None
            and state_label not in grouped[tok.lexeme].dfa_states
        ):
            grouped[tok.lexeme].dfa_states.append(state_label)
            grouped[tok.lexeme].dfa_states.sort(key=lambda label: int(label[1:]))

    return SymbolTableSnapshot(
        phase=1,
        phase_name="Lexical",
        rows=list(grouped.values()),
    )
