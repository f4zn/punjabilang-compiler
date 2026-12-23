"""Direct DFA construction from followpos over disjoint character classes.

Algorithm: Constructing a DFA directly from a regular expression using
Dstates and Dtran (Aho, Lam, Sethi, Ullman — Dragon Book, 2nd ed.,
Section 3.9.5, Algorithm 3.36).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any

from lexer.regex_tree import AugmentedRegexTree, CHAR_CLASSES, build_lexer_regex_tree


@dataclass
class LexerDFA:
    """Deterministic finite automaton built directly from followpos."""

    start_state: int
    states: list[frozenset[int]]
    transitions: dict[int, dict[str, int]]
    accepting: dict[int, str]
    accepting_categories: dict[int, str]
    regex_tree: AugmentedRegexTree

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable representation of the DFA and transition table."""
        state_rows: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []

        for sid, pos_set in enumerate(self.states):
            trans = self.transitions.get(sid, {})
            state_rows.append(
                {
                    "state": sid,
                    "positions": sorted(pos_set),
                    "is_start": sid == self.start_state,
                    "is_accepting": sid in self.accepting,
                    "accepts": self.accepting.get(sid),
                    "category": self.accepting_categories.get(sid),
                    "transitions": dict(trans),
                }
            )
            # Group parallel edges with identical destination for compact diagrams.
            grouped: dict[int, list[str]] = {}
            for cls, target in trans.items():
                grouped.setdefault(target, []).append(cls)
            for target in sorted(grouped):
                edges.append(
                    {
                        "from": sid,
                        "to": target,
                        "labels": grouped[target],
                    }
                )

        return {
            "start_state": self.start_state,
            "state_count": len(self.states),
            "char_classes": list(CHAR_CLASSES),
            "states": state_rows,
            "edges": edges,
        }


def build_followpos_dfa(tree: AugmentedRegexTree | None = None) -> LexerDFA:
    """Construct the lexer DFA directly from followpos (Algorithm 3.36)."""
    if tree is None:
        tree = build_lexer_regex_tree()

    rule_category = {rule.token_kind: rule.category for rule in tree.rules}

    start_set = frozenset(tree.root.firstpos)
    state_to_id: dict[frozenset[int], int] = {start_set: 0}
    states: list[frozenset[int]] = [start_set]
    transitions: dict[int, dict[str, int]] = {}
    accepting: dict[int, str] = {}
    accepting_categories: dict[int, str] = {}

    queue: deque[int] = deque([0])
    while queue:
        sid = queue.popleft()
        pos_set = states[sid]
        transitions[sid] = {}

        # If multiple endmarkers appear in one state, lowest priority index wins.
        best_end: tuple[int, str] | None = None
        for p in pos_set:
            if p in tree.pos_to_endmarker:
                kind, prio = tree.pos_to_endmarker[p]
                if best_end is None or prio < best_end[0]:
                    best_end = (prio, kind)
        if best_end is not None:
            accepting[sid] = best_end[1]
            accepting_categories[sid] = rule_category[best_end[1]]

        # Compute move(pos_set, cls) via followpos union for each disjoint class.
        for cls in CHAR_CLASSES:
            target_positions: set[int] = set()
            for p in pos_set:
                if tree.pos_to_symbol[p] == cls:
                    target_positions |= tree.followpos[p]
            if not target_positions:
                continue
            target_set = frozenset(target_positions)
            if target_set not in state_to_id:
                new_id = len(states)
                state_to_id[target_set] = new_id
                states.append(target_set)
                queue.append(new_id)
            transitions[sid][cls] = state_to_id[target_set]

    return LexerDFA(
        start_state=0,
        states=states,
        transitions=transitions,
        accepting=accepting,
        accepting_categories=accepting_categories,
        regex_tree=tree,
    )
