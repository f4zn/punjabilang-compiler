"""Context-free grammar representation and canonical grammar hashing.

Algorithm: Augmented context-free grammar G' = (N, T, P', S') representation
with deterministic SHA-256 content hashing (Aho, Lam, Sethi, Ullman —
Dragon Book, 2nd ed., Sections 4.2 & 4.6.2).
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any

EPSILON: str = "ε"
EOF: str = "$"


@dataclass(frozen=True)
class Production:
    """A single context-free production LHS -> RHS (empty rhs denotes ε)."""

    index: int
    lhs: str
    rhs: tuple[str, ...]

    def format_rhs(self) -> str:
        """Return RHS formatted with spaces, or ε for empty production."""
        return EPSILON if not self.rhs else " ".join(self.rhs)

    def format_rule(self) -> str:
        """Return production as 'LHS -> RHS'."""
        return f"{self.lhs} -> {self.format_rhs()}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "lhs": self.lhs,
            "rhs": list(self.rhs),
            "display": self.format_rule(),
        }


class Grammar:
    """Ordered context-free grammar preserving exact declaration order."""

    def __init__(
        self,
        start_symbol: str,
        productions: list[tuple[str, tuple[str, ...]]],
        *,
        augmented_start: str | None = None,
    ) -> None:
        self.start_symbol = start_symbol
        self.augmented_start = augmented_start or f"{start_symbol}'"
        self.productions: list[Production] = [
            Production(index=i, lhs=lhs, rhs=rhs)
            for i, (lhs, rhs) in enumerate(productions)
        ]

        # Ordered unique non-terminals (all LHS symbols in appearance order).
        seen_nt: list[str] = []
        nt_set: set[str] = set()
        for prod in self.productions:
            if prod.lhs not in nt_set:
                nt_set.add(prod.lhs)
                seen_nt.append(prod.lhs)
        self.non_terminals: tuple[str, ...] = tuple(seen_nt)
        self.non_terminal_set: frozenset[str] = frozenset(nt_set)

        # Ordered unique terminals (all RHS symbols that are not non-terminals).
        seen_t: list[str] = []
        t_set: set[str] = set()
        for prod in self.productions:
            for sym in prod.rhs:
                if sym not in nt_set and sym != EPSILON and sym not in t_set:
                    t_set.add(sym)
                    seen_t.append(sym)
        self.terminals: tuple[str, ...] = tuple(seen_t)
        self.terminal_set: frozenset[str] = frozenset(t_set)

        self._by_lhs: dict[str, list[Production]] = {nt: [] for nt in self.non_terminals}
        for prod in self.productions:
            self._by_lhs[prod.lhs].append(prod)

    def productions_for(self, non_terminal: str) -> list[Production]:
        """Return all productions whose LHS equals non_terminal."""
        return self._by_lhs.get(non_terminal, [])

    def augmented_productions(self) -> list[Production]:
        """Return productions with S' -> S at index 0 and original rules shifted by +1."""
        aug = [Production(index=0, lhs=self.augmented_start, rhs=(self.start_symbol,))]
        for prod in self.productions:
            aug.append(Production(index=prod.index + 1, lhs=prod.lhs, rhs=prod.rhs))
        return aug

    def grammar_hash(self) -> str:
        """Return a deterministic SHA-256 hex digest of this grammar."""
        payload = {
            "start": self.start_symbol,
            "productions": [[p.lhs, list(p.rhs)] for p in self.productions],
        }
        encoded = json.dumps(payload, sort_keys=False, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def grouped_display(self) -> list[dict[str, Any]]:
        """Return productions grouped by LHS as textbook 'A -> α | β' rows."""
        rows: list[dict[str, Any]] = []
        for nt in self.non_terminals:
            alts = [p.format_rhs() for p in self.productions_for(nt)]
            rows.append(
                {
                    "lhs": nt,
                    "alternatives": alts,
                    "display": f"{nt} -> {' | '.join(alts)}",
                }
            )
        return rows

    def to_dict(self) -> dict[str, Any]:
        return {
            "start_symbol": self.start_symbol,
            "augmented_start": self.augmented_start,
            "grammar_hash": self.grammar_hash(),
            "production_count": len(self.productions),
            "terminal_count": len(self.terminals),
            "non_terminal_count": len(self.non_terminals),
            "non_terminals": list(self.non_terminals),
            "terminals": list(self.terminals),
            "productions": [p.to_dict() for p in self.productions],
            "grouped": self.grouped_display(),
        }


def build_punjabilang_grammar() -> Grammar:
    """Return the exact PunjabiLang CFG specified in AGENTS.md (unchanged)."""
    raw: list[tuple[str, tuple[str, ...]]] = [
        ("Program", ("shuru", "StmtList", "mukao")),
        ("StmtList", ("StmtList", "Stmt")),
        ("StmtList", ()),
        ("Stmt", ("Decl",)),
        ("Stmt", ("Assign",)),
        ("Stmt", ("Print",)),
        ("Stmt", ("If",)),
        ("Stmt", ("Loop",)),
        ("Stmt", ("Break",)),
        ("Stmt", ("Block",)),
        ("Decl", ("rakh", "Type", "id", "=", "Expr", ";")),
        ("Type", ("ginti",)),
        ("Type", ("ashari",)),
        ("Type", ("lafz",)),
        ("Type", ("faisla",)),
        ("Assign", ("badal", "id", "=", "Expr", ";")),
        ("Print", ("dass", "Expr", ";")),
        ("If", ("vekh", "(", "Expr", ")", "Block", "Else")),
        ("Else", ("warna", "Block")),
        ("Else", ("warna", "If")),
        ("Else", ()),
        ("Loop", ("dohra", "(", "Expr", ")", "Block")),
        ("Break", ("ruk", ";")),
        ("Block", ("{", "StmtList", "}")),
        ("Expr", ("Expr", "||", "And")),
        ("Expr", ("And",)),
        ("And", ("And", "&&", "Eq")),
        ("And", ("Eq",)),
        ("Eq", ("Eq", "==", "Rel")),
        ("Eq", ("Eq", "!=", "Rel")),
        ("Eq", ("Rel",)),
        ("Rel", ("Rel", "<", "Add")),
        ("Rel", ("Rel", ">", "Add")),
        ("Rel", ("Rel", "<=", "Add")),
        ("Rel", ("Rel", ">=", "Add")),
        ("Rel", ("Add",)),
        ("Add", ("Add", "+", "Term")),
        ("Add", ("Add", "-", "Term")),
        ("Add", ("Term",)),
        ("Term", ("Term", "*", "Unary")),
        ("Term", ("Term", "/", "Unary")),
        ("Term", ("Term", "%", "Unary")),
        ("Term", ("Unary",)),
        ("Unary", ("-", "Unary")),
        ("Unary", ("!", "Unary")),
        ("Unary", ("Primary",)),
        ("Primary", ("(", "Expr", ")")),
        ("Primary", ("id",)),
        ("Primary", ("int",)),
        ("Primary", ("float",)),
        ("Primary", ("string",)),
        ("Primary", ("sach",)),
        ("Primary", ("jhoot",)),
    ]
    return Grammar(start_symbol="Program", productions=raw)
