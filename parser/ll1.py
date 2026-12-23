"""LL(1) predictive parsing table construction and conflict reporting.

Algorithm: Constructing a predictive parsing table using FIRST and FOLLOW
sets (Aho, Lam, Sethi, Ullman — Dragon Book, 2nd ed., Algorithm 4.31).
"""

from __future__ import annotations

from typing import Any

from grammar.first_follow import (
    compute_first_sets,
    compute_follow_sets,
    first_of_sequence,
)
from grammar.grammar import EOF, EPSILON, Grammar


def find_direct_left_recursion(grammar: Grammar) -> list[str]:
    """Return non-terminals that have at least one direct left-recursive rule."""
    result: list[str] = []
    for nt in grammar.non_terminals:
        if any(prod.rhs and prod.rhs[0] == nt for prod in grammar.productions_for(nt)):
            result.append(nt)
    return result


def build_ll1_table(grammar: Grammar) -> dict[str, Any]:
    """Build the LL(1) table for grammar and report every conflict and reason."""
    first = compute_first_sets(grammar)
    follow = compute_follow_sets(grammar, first)
    left_rec = find_direct_left_recursion(grammar)

    terminals = list(grammar.terminals) + [EOF]
    table: dict[str, dict[str, list[str]]] = {
        nt: {} for nt in grammar.non_terminals
    }
    conflicts: list[dict[str, Any]] = []

    for prod in grammar.productions:
        alpha_first = first_of_sequence(prod.rhs, first, grammar.terminal_set)
        targets = set(alpha_first - {EPSILON})
        if EPSILON in alpha_first:
            targets.update(follow[prod.lhs])

        rule_str = prod.format_rule()
        for term in sorted(targets):
            cell = table[prod.lhs].setdefault(term, [])
            if rule_str not in cell:
                if cell:
                    conflicts.append(
                        {
                            "non_terminal": prod.lhs,
                            "terminal": term,
                            "entries": list(cell) + [rule_str],
                            "reason": (
                                f"Multiple productions compete in M[{prod.lhs}, {term}]: "
                                f"{', '.join(cell + [rule_str])}."
                            ),
                        }
                    )
                cell.append(rule_str)

    reasons: list[str] = []
    if left_rec:
        reasons.append(
            f"Grammar has direct left recursion in: {', '.join(left_rec)}."
        )
    if conflicts:
        reasons.append(
            f"Found {len(conflicts)} LL(1) table conflict(s) (multiple entries per cell)."
        )

    return {
        "name": "LL(1)",
        "states": len(grammar.non_terminals),
        "conflict_count": len(conflicts),
        "is_conflict_free": len(conflicts) == 0 and len(left_rec) == 0,
        "left_recursive_non_terminals": left_rec,
        "conflicts": conflicts,
        "reasons": reasons,
        "terminals": terminals,
        "non_terminals": list(grammar.non_terminals),
        "table": table,
    }
