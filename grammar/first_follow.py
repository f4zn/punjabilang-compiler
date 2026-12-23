"""Iterative fixed-point computation of FIRST and FOLLOW sets.

Algorithm: Textbook fixed-point FIRST and FOLLOW set computation
(Aho, Lam, Sethi, Ullman — Dragon Book, 2nd ed., Section 4.4.2).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from grammar.grammar import EOF, EPSILON, Grammar


def first_of_sequence(
    symbols: Sequence[str],
    first_sets: dict[str, set[str]],
    terminal_set: frozenset[str],
) -> set[str]:
    """Compute FIRST(X1 X2 ... Xk), including ε iff every symbol is nullable."""
    result: set[str] = set()
    if not symbols:
        result.add(EPSILON)
        return result

    all_nullable = True
    for sym in symbols:
        if sym == EPSILON:
            continue
        if sym in terminal_set or sym == EOF:
            result.add(sym)
            all_nullable = False
            break
        sym_first = first_sets[sym]
        result.update(sym_first - {EPSILON})
        if EPSILON not in sym_first:
            all_nullable = False
            break

    if all_nullable:
        result.add(EPSILON)
    return result


def compute_first_sets(grammar: Grammar) -> dict[str, set[str]]:
    """Compute FIRST(A) for every non-terminal A by fixed-point iteration."""
    first: dict[str, set[str]] = {nt: set() for nt in grammar.non_terminals}

    changed = True
    while changed:
        changed = False
        for prod in grammar.productions:
            rhs_first = first_of_sequence(prod.rhs, first, grammar.terminal_set)
            before = len(first[prod.lhs])
            first[prod.lhs].update(rhs_first)
            if len(first[prod.lhs]) > before:
                changed = True

    return first


def compute_follow_sets(
    grammar: Grammar,
    first_sets: dict[str, set[str]],
) -> dict[str, set[str]]:
    """Compute FOLLOW(A) for every non-terminal A by fixed-point iteration."""
    follow: dict[str, set[str]] = {nt: set() for nt in grammar.non_terminals}
    follow[grammar.start_symbol].add(EOF)

    changed = True
    while changed:
        changed = False
        for prod in grammar.productions:
            rhs = prod.rhs
            for i, sym in enumerate(rhs):
                if sym not in grammar.non_terminal_set:
                    continue
                beta = rhs[i + 1 :]
                beta_first = first_of_sequence(beta, first_sets, grammar.terminal_set)

                before = len(follow[sym])
                follow[sym].update(beta_first - {EPSILON})
                if EPSILON in beta_first:
                    follow[sym].update(follow[prod.lhs])
                if len(follow[sym]) > before:
                    changed = True

    return follow


def _sort_symbols(symbols: set[str], grammar: Grammar) -> list[str]:
    """Order terminals consistently, placing ε and $ last."""
    order = {t: idx for idx, t in enumerate(grammar.terminals)}
    order[EPSILON] = len(order) + 1
    order[EOF] = len(order) + 2
    return sorted(symbols, key=lambda s: (order.get(s, len(order)), s))


def compute_first_follow(grammar: Grammar) -> dict[str, Any]:
    """Return JSON-serialisable FIRST and FOLLOW tables for every non-terminal."""
    first = compute_first_sets(grammar)
    follow = compute_follow_sets(grammar, first)

    rows: list[dict[str, Any]] = []
    for nt in grammar.non_terminals:
        rows.append(
            {
                "non_terminal": nt,
                "first": _sort_symbols(first[nt], grammar),
                "follow": _sort_symbols(follow[nt], grammar),
            }
        )

    return {
        "first": {nt: _sort_symbols(first[nt], grammar) for nt in grammar.non_terminals},
        "follow": {nt: _sort_symbols(follow[nt], grammar) for nt in grammar.non_terminals},
        "table": rows,
    }
