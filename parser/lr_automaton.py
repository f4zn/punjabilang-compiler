"""Canonical LR(0), CLR(1), and core-merged LALR(1) automaton construction.

Algorithm: Canonical LR(0) item-set collection (Algorithm 4.46), canonical
LR(1) item-set collection (Algorithm 4.53), and LALR(1) state merging by
identical LR(0) cores (Aho, Lam, Sethi, Ullman — Dragon Book, 2nd ed.,
Sections 4.6–4.7).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any

from grammar.first_follow import compute_first_sets, first_of_sequence
from grammar.grammar import EOF, Grammar, Production

LR0Item = tuple[int, int]            # (aug_prod_index, dot)
LR1Item = tuple[int, int, str]       # (aug_prod_index, dot, lookahead)


def format_lr0_item(prod: Production, dot: int) -> str:
    """Format an LR(0) item as 'A -> α • β'."""
    rhs = list(prod.rhs)
    rhs.insert(dot, "•")
    return f"{prod.lhs} -> {' '.join(rhs)}"


def format_lr1_item(prod: Production, dot: int, lookahead: str) -> str:
    """Format an LR(1) item as '[A -> α • β, a]'."""
    return f"[{format_lr0_item(prod, dot)}, {lookahead}]"


def format_grouped_lr1_items(
    items: frozenset[LR1Item],
    aug_prods: list[Production],
) -> list[str]:
    """Group identical LR(0) cores and join their lookaheads with '/'."""
    grouped: dict[LR0Item, set[str]] = {}
    for pid, dot, la in items:
        grouped.setdefault((pid, dot), set()).add(la)
    out: list[str] = []
    for (pid, dot) in sorted(grouped):
        las = "/".join(sorted(grouped[(pid, dot)]))
        out.append(f"{format_lr0_item(aug_prods[pid], dot)}, {las}")
    return out


@dataclass
class LR0Automaton:
    """Canonical LR(0) automaton built from the augmented grammar."""

    aug_prods: list[Production]
    states: list[frozenset[LR0Item]]
    transitions: dict[int, dict[str, int]]

    def to_dict(self) -> dict[str, Any]:
        state_rows = []
        edges = []
        for sid, items in enumerate(self.states):
            trans = self.transitions.get(sid, {})
            state_rows.append(
                {
                    "state": sid,
                    "label": f"I{sid}",
                    "items": [
                        format_lr0_item(self.aug_prods[pid], dot)
                        for pid, dot in sorted(items)
                    ],
                    "transitions": {sym: f"I{dst}" for sym, dst in trans.items()},
                }
            )
            for sym, dst in trans.items():
                edges.append({"from": f"I{sid}", "to": f"I{dst}", "symbol": sym})
        return {
            "state_count": len(self.states),
            "start_state": "I0",
            "states": state_rows,
            "edges": edges,
        }


@dataclass
class LR1Automaton:
    """Canonical LR(1) or merged LALR(1) automaton built from augmented grammar."""

    aug_prods: list[Production]
    states: list[frozenset[LR1Item]]
    transitions: dict[int, dict[str, int]]
    kind: str  # "CLR(1)" or "LALR(1)"
    merged_from: dict[int, int] | None = None

    def to_dict(self) -> dict[str, Any]:
        state_rows = []
        edges = []
        for sid, items in enumerate(self.states):
            trans = self.transitions.get(sid, {})
            state_rows.append(
                {
                    "state": sid,
                    "label": f"I{sid}",
                    "items": format_grouped_lr1_items(items, self.aug_prods),
                    "transitions": {sym: f"I{dst}" for sym, dst in trans.items()},
                }
            )
            for sym, dst in trans.items():
                edges.append({"from": f"I{sid}", "to": f"I{dst}", "symbol": sym})
        return {
            "kind": self.kind,
            "merged_from": self.merged_from,
            "state_count": len(self.states),
            "start_state": "I0",
            "states": state_rows,
            "edges": edges,
        }


def _index_by_lhs(aug_prods: list[Production]) -> dict[str, list[Production]]:
    by_lhs: dict[str, list[Production]] = {}
    for prod in aug_prods:
        by_lhs.setdefault(prod.lhs, []).append(prod)
    return by_lhs


def build_lr0_automaton(grammar: Grammar) -> LR0Automaton:
    """Construct the canonical LR(0) collection of item sets."""
    aug_prods = grammar.augmented_productions()
    by_lhs = _index_by_lhs(aug_prods)
    nt_set = grammar.non_terminal_set

    def closure(seed: set[LR0Item]) -> frozenset[LR0Item]:
        items = set(seed)
        queue: deque[LR0Item] = deque(seed)
        while queue:
            pid, dot = queue.popleft()
            rhs = aug_prods[pid].rhs
            if dot >= len(rhs):
                continue
            sym = rhs[dot]
            if sym not in nt_set:
                continue
            for prod in by_lhs.get(sym, ()):
                new_item: LR0Item = (prod.index, 0)
                if new_item not in items:
                    items.add(new_item)
                    queue.append(new_item)
        return frozenset(items)

    def goto(items: frozenset[LR0Item], symbol: str) -> frozenset[LR0Item]:
        moved: set[LR0Item] = set()
        for pid, dot in items:
            rhs = aug_prods[pid].rhs
            if dot < len(rhs) and rhs[dot] == symbol:
                moved.add((pid, dot + 1))
        return closure(moved) if moved else frozenset()

    start_state = closure({(0, 0)})
    state_to_id: dict[frozenset[LR0Item], int] = {start_state: 0}
    states: list[frozenset[LR0Item]] = [start_state]
    transitions: dict[int, dict[str, int]] = {}
    grammar_symbols = list(grammar.non_terminals) + list(grammar.terminals)

    queue: deque[int] = deque([0])
    while queue:
        sid = queue.popleft()
        items = states[sid]
        transitions[sid] = {}
        active_symbols = {
            aug_prods[pid].rhs[dot]
            for pid, dot in items
            if dot < len(aug_prods[pid].rhs)
        }
        for sym in grammar_symbols:
            if sym not in active_symbols:
                continue
            target = goto(items, sym)
            if not target:
                continue
            if target not in state_to_id:
                new_id = len(states)
                state_to_id[target] = new_id
                states.append(target)
                queue.append(new_id)
            transitions[sid][sym] = state_to_id[target]

    return LR0Automaton(aug_prods=aug_prods, states=states, transitions=transitions)


def build_clr1_automaton(grammar: Grammar) -> LR1Automaton:
    """Construct the canonical LR(1) collection of item sets."""
    aug_prods = grammar.augmented_productions()
    by_lhs = _index_by_lhs(aug_prods)
    first_sets = compute_first_sets(grammar)
    nt_set = grammar.non_terminal_set
    term_set = grammar.terminal_set

    def closure(seed: set[LR1Item]) -> frozenset[LR1Item]:
        items = set(seed)
        queue: deque[LR1Item] = deque(seed)
        while queue:
            pid, dot, la = queue.popleft()
            rhs = aug_prods[pid].rhs
            if dot >= len(rhs):
                continue
            sym = rhs[dot]
            if sym not in nt_set:
                continue
            beta_a = rhs[dot + 1 :] + (la,)
            lookaheads = first_of_sequence(beta_a, first_sets, term_set)
            for prod in by_lhs.get(sym, ()):
                for b in lookaheads:
                    new_item: LR1Item = (prod.index, 0, b)
                    if new_item not in items:
                        items.add(new_item)
                        queue.append(new_item)
        return frozenset(items)

    def goto(items: frozenset[LR1Item], symbol: str) -> frozenset[LR1Item]:
        moved: set[LR1Item] = set()
        for pid, dot, la in items:
            rhs = aug_prods[pid].rhs
            if dot < len(rhs) and rhs[dot] == symbol:
                moved.add((pid, dot + 1, la))
        return closure(moved) if moved else frozenset()

    start_state = closure({(0, 0, EOF)})
    state_to_id: dict[frozenset[LR1Item], int] = {start_state: 0}
    states: list[frozenset[LR1Item]] = [start_state]
    transitions: dict[int, dict[str, int]] = {}
    grammar_symbols = list(grammar.non_terminals) + list(grammar.terminals)

    queue: deque[int] = deque([0])
    while queue:
        sid = queue.popleft()
        items = states[sid]
        transitions[sid] = {}
        active_symbols = {
            aug_prods[pid].rhs[dot]
            for pid, dot, _ in items
            if dot < len(aug_prods[pid].rhs)
        }
        for sym in grammar_symbols:
            if sym not in active_symbols:
                continue
            target = goto(items, sym)
            if not target:
                continue
            if target not in state_to_id:
                new_id = len(states)
                state_to_id[target] = new_id
                states.append(target)
                queue.append(new_id)
            transitions[sid][sym] = state_to_id[target]

    return LR1Automaton(
        aug_prods=aug_prods,
        states=states,
        transitions=transitions,
        kind="CLR(1)",
    )


def merge_clr1_to_lalr1(clr1: LR1Automaton) -> LR1Automaton:
    """Merge canonical LR(1) states that share the same LR(0) core into LALR(1)."""
    core_to_id: dict[frozenset[LR0Item], int] = {}
    old_to_new: dict[int, int] = {}
    merged_sets: list[set[LR1Item]] = []

    for sid, items in enumerate(clr1.states):
        core = frozenset((pid, dot) for pid, dot, _ in items)
        if core not in core_to_id:
            core_to_id[core] = len(merged_sets)
            merged_sets.append(set())
        nid = core_to_id[core]
        old_to_new[sid] = nid
        merged_sets[nid].update(items)

    transitions: dict[int, dict[str, int]] = {nid: {} for nid in range(len(merged_sets))}
    for old_sid, trans in clr1.transitions.items():
        new_sid = old_to_new[old_sid]
        for sym, old_dst in trans.items():
            transitions[new_sid][sym] = old_to_new[old_dst]

    return LR1Automaton(
        aug_prods=clr1.aug_prods,
        states=[frozenset(s) for s in merged_sets],
        transitions=transitions,
        kind="LALR(1)",
        merged_from=old_to_new,
    )
