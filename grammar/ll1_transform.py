"""Display-only LL(1) grammar transformations (left-recursion removal & left factoring).

Algorithm: Direct left-recursion elimination (Algorithm 4.19) and left
factoring (Algorithm 4.20) (Aho, Lam, Sethi, Ullman — Dragon Book, 2nd ed.,
Sections 4.3.3–4.3.4).
"""

from __future__ import annotations

from typing import Any

from grammar.grammar import Grammar


def _fresh_name(base: str, used: set[str]) -> str:
    """Choose a fresh non-terminal name that does not collide with existing ones."""
    candidate = f"{base}Tail"
    if candidate not in used:
        used.add(candidate)
        return candidate
    suffix = 2
    while f"{candidate}{suffix}" in used:
        suffix += 1
    name = f"{candidate}{suffix}"
    used.add(name)
    return name


def remove_direct_left_recursion(grammar: Grammar, log=None) -> tuple[Grammar, list[str]]:
    """Eliminate direct left recursion A -> A α | β into A -> β A', A' -> α A' | ε."""
    used = set(grammar.non_terminals)
    new_prods: list[tuple[str, tuple[str, ...]]] = []
    transformed_nts: list[str] = []

    for nt in grammar.non_terminals:
        prods = grammar.productions_for(nt)
        recursive: list[tuple[str, ...]] = []
        non_recursive: list[tuple[str, ...]] = []
        for prod in prods:
            if prod.rhs and prod.rhs[0] == nt:
                recursive.append(prod.rhs[1:])
            else:
                non_recursive.append(prod.rhs)

        if not recursive:
            for prod in prods:
                new_prods.append((prod.lhs, prod.rhs))
            continue

        transformed_nts.append(nt)
        tail = f"{nt}'"
        while tail in used:
            tail += "'"
        used.add(tail)

        if log is not None:
            log.append({
                "before": [p.format_rule() for p in prods],
                "why": f"{nt} starts its own alternative. Move the repeated suffix "
                       f"α = {_alternatives(recursive)} into {tail}. Start with "
                       f"β = {_alternatives(non_recursive)}. Choose ε in {tail} to stop.",
                "after": [f"{nt} → {_alternatives([b + (tail,) for b in non_recursive])}",
                          f"{tail} → {_alternatives([a + (tail,) for a in recursive])} | ε"],
            })
        for beta in non_recursive:
            new_prods.append((nt, beta + (tail,)))
        for alpha in recursive:
            new_prods.append((tail, alpha + (tail,)))
        new_prods.append((tail, ()))

    return Grammar(grammar.start_symbol, new_prods), transformed_nts


def _alternatives(parts):
    return " | ".join(" ".join(part) or "ε" for part in parts)


def left_factor(grammar: Grammar, log=None) -> tuple[Grammar, list[str]]:
    """Factor shared leading prefixes (e.g., Else -> warna ElseTail | ε)."""
    used = set(grammar.non_terminals)
    work_prods: dict[str, list[tuple[str, ...]]] = {
        nt: [p.rhs for p in grammar.productions_for(nt)] for nt in grammar.non_terminals
    }
    order: list[str] = list(grammar.non_terminals)
    factored_nts: list[str] = []

    idx = 0
    while idx < len(order):
        nt = order[idx]
        alts = work_prods[nt]

        # Group non-empty alternatives by their first symbol.
        by_first: dict[str, list[tuple[str, ...]]] = {}
        for rhs in alts:
            if rhs:
                by_first.setdefault(rhs[0], []).append(rhs)

        prefix_groups = [grp for grp in by_first.values() if len(grp) > 1]
        if not prefix_groups:
            idx += 1
            continue

        group = prefix_groups[0]
        # Compute longest common prefix across the group.
        prefix_len = 0
        min_len = min(len(rhs) for rhs in group)
        while prefix_len < min_len and len({rhs[prefix_len] for rhs in group}) == 1:
            prefix_len += 1
        prefix = group[0][:prefix_len]

        tail = _fresh_name(nt, used)
        if nt not in factored_nts:
            factored_nts.append(nt)

        group_set = set(group)
        updated_alts: list[tuple[str, ...]] = []
        inserted = False
        for rhs in alts:
            if rhs in group_set:
                if not inserted:
                    updated_alts.append(prefix + (tail,))
                    inserted = True
            else:
                updated_alts.append(rhs)

        work_prods[nt] = updated_alts
        work_prods[tail] = [rhs[prefix_len:] for rhs in group]
        if log is not None:
            log.append({
                "before": [f"{nt} → {_alternatives(alts)}"],
                "why": f"Read the shared prefix {' '.join(prefix)} once. "
                       f"Use {tail} to choose between the remaining suffixes.",
                "after": [f"{nt} → {_alternatives(updated_alts)}",
                          f"{tail} → {_alternatives(work_prods[tail])}"],
            })
        order.insert(idx + 1, tail)
        # Re-check nt in case another prefix group remains.

    flattened: list[tuple[str, tuple[str, ...]]] = []
    for nt in order:
        for rhs in work_prods[nt]:
            flattened.append((nt, rhs))

    return Grammar(grammar.start_symbol, flattened), factored_nts


def build_ll1_display_steps(grammar: Grammar) -> dict[str, Any]:
    """Return all three display-only LL(1) transformation stages as Grammar objects."""
    recursion, factoring = [], []
    no_lr, lr_nts = remove_direct_left_recursion(grammar, recursion)
    factored, factored_nts = left_factor(no_lr, factoring)
    return {
        "recursion": recursion,
        "factoring": factoring,
        "original": grammar,
        "left_recursion_removed": no_lr,
        "left_recursion_eliminated_for": lr_nts,
        "left_factored": factored,
        "left_factored_for": factored_nts,
    }
