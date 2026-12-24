"""LR(0), SLR(1), LALR(1), and CLR(1) ACTION/GOTO table construction.

Algorithm: LR parsing table construction with shift/reduce and reduce/reduce
conflict detection (Aho, Lam, Sethi, Ullman — Dragon Book, 2nd ed.,
Algorithms 4.46, 4.56, and 4.59).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from grammar.first_follow import compute_first_sets, compute_follow_sets
from grammar.grammar import EOF, Grammar, Production
from parser.lr_automaton import (
    LR0Automaton,
    LR1Automaton,
    format_grouped_lr1_items,
    format_lr0_item,
)


@dataclass
class LRParserTable:
    """Built ACTION/GOTO table and conflict report for one LR parser family."""

    name: str
    aug_prods: list[Production]
    terminals: list[str]
    non_terminals: list[str]
    state_count: int
    action: dict[int, dict[str, str]]
    goto: dict[int, dict[str, int]]
    conflicts: list[dict[str, Any]]
    automaton_dict: dict[str, Any]

    @property
    def is_conflict_free(self) -> bool:
        return len(self.conflicts) == 0

    def to_dict(self) -> dict[str, Any]:
        reasons = (
            [
                f"Found {len(self.conflicts)} {self.name} conflict(s) in ACTION table."
            ]
            if self.conflicts
            else []
        )
        return {
            "name": self.name,
            "states": self.state_count,
            "conflict_count": len(self.conflicts),
            "is_conflict_free": self.is_conflict_free,
            "conflicts": self.conflicts,
            "reasons": reasons,
            "terminals": self.terminals,
            "non_terminals": self.non_terminals,
            "action": {
                f"I{sid}": dict(row) for sid, row in sorted(self.action.items())
            },
            "goto": {
                f"I{sid}": {nt: f"I{dst}" for nt, dst in row.items()}
                for sid, row in sorted(self.goto.items())
            },
            "automaton": {
                **self.automaton_dict,
                "accepting_state": next((f"I{sid}" for sid, row in self.action.items()
                                         if row.get(EOF) == "acc"), None),
            },
        }


def _record_action(
    raw_action: dict[int, dict[str, list[str]]],
    sid: int,
    term: str,
    act: str,
) -> None:
    entries = raw_action.setdefault(sid, {}).setdefault(term, [])
    if act not in entries:
        entries.append(act)


def _finalize_table(
    name: str,
    aug_prods: list[Production],
    terminals: list[str],
    non_terminals: list[str],
    state_count: int,
    raw_action: dict[int, dict[str, list[str]]],
    goto: dict[int, dict[str, int]],
    state_items_formatter: list[list[str]],
    automaton_dict: dict[str, Any],
) -> LRParserTable:
    action: dict[int, dict[str, str]] = {sid: {} for sid in range(state_count)}
    conflicts: list[dict[str, Any]] = []

    for sid in range(state_count):
        row = raw_action.get(sid, {})
        for term, entries in sorted(row.items()):
            if len(entries) == 1:
                action[sid][term] = entries[0]
            else:
                has_shift = any(e.startswith("s") for e in entries)
                reduce_entries = [e for e in entries if e.startswith("r")]
                if has_shift and reduce_entries:
                    ctype = "shift/reduce"
                elif len(reduce_entries) > 1:
                    ctype = "reduce/reduce"
                else:
                    ctype = "conflict"

                described = []
                for e in entries:
                    if e.startswith("s"):
                        described.append(f"shift I{e[1:]}")
                    elif e.startswith("r"):
                        p = aug_prods[int(e[1:])]
                        described.append(f"reduce r{p.index} ({p.format_rule()})")
                    else:
                        described.append(e)

                conflicts.append(
                    {
                        "state": f"I{sid}",
                        "terminal": term,
                        "conflict_type": ctype,
                        "entries": entries,
                        "descriptions": described,
                        "items": state_items_formatter[sid],
                        "reason": (
                            f"{ctype} conflict at state I{sid} on terminal '{term}': "
                            + " vs ".join(described)
                        ),
                    }
                )
                # Conflicted tables are display-only. Preserve every candidate.
                action[sid][term] = " / ".join(entries)

    return LRParserTable(
        name=name,
        aug_prods=aug_prods,
        terminals=terminals,
        non_terminals=non_terminals,
        state_count=state_count,
        action=action,
        goto=goto,
        conflicts=conflicts,
        automaton_dict=automaton_dict,
    )


def build_lr0_table(grammar: Grammar, automaton: LR0Automaton) -> LRParserTable:
    """Build the LR(0) parsing table (reduces on all terminals including $)."""
    terminals = list(grammar.terminals) + [EOF]
    non_terminals = list(grammar.non_terminals)
    raw_action: dict[int, dict[str, list[str]]] = {}
    goto: dict[int, dict[str, int]] = {
        sid: {} for sid in range(len(automaton.states))
    }

    for sid, items in enumerate(automaton.states):
        trans = automaton.transitions.get(sid, {})
        for sym, dst in trans.items():
            if sym in grammar.terminal_set:
                _record_action(raw_action, sid, sym, f"s{dst}")
            elif sym in grammar.non_terminal_set:
                goto[sid][sym] = dst

        for pid, dot in items:
            prod = automaton.aug_prods[pid]
            if dot < len(prod.rhs):
                continue
            if pid == 0:
                _record_action(raw_action, sid, EOF, "acc")
            else:
                for term in terminals:
                    _record_action(raw_action, sid, term, f"r{pid}")

    formatted_items = [
        [format_lr0_item(automaton.aug_prods[p], d) for p, d in sorted(items)]
        for items in automaton.states
    ]
    return _finalize_table(
        "LR(0)",
        automaton.aug_prods,
        terminals,
        non_terminals,
        len(automaton.states),
        raw_action,
        goto,
        formatted_items,
        automaton.to_dict(),
    )


def build_slr1_table(grammar: Grammar, automaton: LR0Automaton) -> LRParserTable:
    """Build the SLR(1) parsing table (reduces on FOLLOW[LHS])."""
    first = compute_first_sets(grammar)
    follow = compute_follow_sets(grammar, first)
    terminals = list(grammar.terminals) + [EOF]
    non_terminals = list(grammar.non_terminals)
    raw_action: dict[int, dict[str, list[str]]] = {}
    goto: dict[int, dict[str, int]] = {
        sid: {} for sid in range(len(automaton.states))
    }

    for sid, items in enumerate(automaton.states):
        trans = automaton.transitions.get(sid, {})
        for sym, dst in trans.items():
            if sym in grammar.terminal_set:
                _record_action(raw_action, sid, sym, f"s{dst}")
            elif sym in grammar.non_terminal_set:
                goto[sid][sym] = dst

        for pid, dot in items:
            prod = automaton.aug_prods[pid]
            if dot < len(prod.rhs):
                continue
            if pid == 0:
                _record_action(raw_action, sid, EOF, "acc")
            else:
                for term in sorted(follow[prod.lhs]):
                    _record_action(raw_action, sid, term, f"r{pid}")

    formatted_items = [
        [format_lr0_item(automaton.aug_prods[p], d) for p, d in sorted(items)]
        for items in automaton.states
    ]
    return _finalize_table(
        "SLR(1)",
        automaton.aug_prods,
        terminals,
        non_terminals,
        len(automaton.states),
        raw_action,
        goto,
        formatted_items,
        automaton.to_dict(),
    )


def build_lr1_table(grammar: Grammar, automaton: LR1Automaton) -> LRParserTable:
    """Build an LALR(1) or CLR(1) parsing table from its LR(1) item sets."""
    terminals = list(grammar.terminals) + [EOF]
    non_terminals = list(grammar.non_terminals)
    raw_action: dict[int, dict[str, list[str]]] = {}
    goto: dict[int, dict[str, int]] = {
        sid: {} for sid in range(len(automaton.states))
    }

    for sid, items in enumerate(automaton.states):
        trans = automaton.transitions.get(sid, {})
        for sym, dst in trans.items():
            if sym in grammar.terminal_set:
                _record_action(raw_action, sid, sym, f"s{dst}")
            elif sym in grammar.non_terminal_set:
                goto[sid][sym] = dst

        for pid, dot, la in items:
            prod = automaton.aug_prods[pid]
            if dot < len(prod.rhs):
                continue
            if pid == 0 and la == EOF:
                _record_action(raw_action, sid, EOF, "acc")
            elif pid != 0:
                _record_action(raw_action, sid, la, f"r{pid}")

    formatted_items = [
        format_grouped_lr1_items(items, automaton.aug_prods)
        for items in automaton.states
    ]
    return _finalize_table(
        automaton.kind,
        automaton.aug_prods,
        terminals,
        non_terminals,
        len(automaton.states),
        raw_action,
        goto,
        formatted_items,
        automaton.to_dict(),
    )
