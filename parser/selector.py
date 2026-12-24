"""Multi-parser benchmark, selection, and grammar-hash table caching.

Algorithm: Automatic parser selection across LL(1), LR(0), SLR(1), LALR(1),
and CLR(1) ranked by conflict freedom, state count, and lookahead simplicity
(Aho, Lam, Sethi, Ullman — Dragon Book, 2nd ed., Section 4.7).
"""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any

from grammar.first_follow import compute_first_follow
from grammar.grammar import Grammar, build_punjabilang_grammar
from grammar.ll1_transform import build_ll1_display_steps
from parser.ll1 import build_ll1_table
from parser.lr_automaton import (
    build_clr1_automaton,
    build_lr0_automaton,
    merge_clr1_to_lalr1,
)
from parser.lr_tables import (
    LRParserTable,
    build_lr0_table,
    build_lr1_table,
    build_slr1_table,
)

# Lower number = simpler lookahead method.
LOOKAHEAD_SIMPLICITY: dict[str, int] = {
    "LL(1)": 0,
    "LR(0)": 1,
    "SLR(1)": 2,
    "LALR(1)": 3,
    "CLR(1)": 4,
}


@dataclass
class CachedParserBundle:
    """Built parser artefacts cached under the SHA-256 hash of the grammar."""

    grammar_hash: str
    grammar: Grammar
    first_follow: dict[str, Any]
    ll1_display: dict[str, Any]
    ll1_original: dict[str, Any]
    lr_tables: dict[str, LRParserTable]
    winner_name: str
    selection_reason: str
    comparison: list[dict[str, Any]]

    @property
    def winner_table(self) -> LRParserTable:
        return self.lr_tables[self.winner_name]

    def to_dict(self) -> dict[str, Any]:
        return {
            "grammar_hash": self.grammar_hash,
            "grammar": self.grammar.to_dict(),
            "first_follow": self.first_follow,
            "ll1_display": self.ll1_display,
            "comparison": self.comparison,
            "winner": self.winner_name,
            "selection_reason": self.selection_reason,
            "parsers": {
                "LL(1)": self.ll1_original,
                **{name: tbl.to_dict() for name, tbl in self.lr_tables.items()},
            },
        }


_PARSER_CACHE: dict[str, CachedParserBundle] = {}


def clear_parser_cache() -> None:
    """Clear the in-memory parser cache (useful for testing)."""
    _PARSER_CACHE.clear()


def get_cache_keys() -> list[str]:
    """Return grammar hashes currently stored in the cache."""
    return list(_PARSER_CACHE.keys())


def _lr_table_size(table: LRParserTable) -> int:
    """Count non-empty ACTION + GOTO entries for an LR parser table."""
    action_entries = sum(len(row) for row in table.action.values())
    goto_entries = sum(len(row) for row in table.goto.values())
    return action_entries + goto_entries


def build_and_select_parsers(grammar: Grammar | None = None, *, cache_result: bool = True) -> CachedParserBundle:
    """Build all five parsers from the original grammar and cache by grammar hash."""
    if grammar is None:
        grammar = build_punjabilang_grammar()

    ghash = grammar.grammar_hash()
    if cache_result and ghash in _PARSER_CACHE:
        return _PARSER_CACHE[ghash]

    first_follow = compute_first_follow(grammar)

    # Display-only 3-step LL(1) transformation + table on final left-factored version.
    steps = build_ll1_display_steps(grammar)
    ll1_final_table = build_ll1_table(steps["left_factored"])
    ll1_display = {
        "step_1_original": steps["original"].to_dict(),
        "step_2_left_recursion_removed": steps["left_recursion_removed"].to_dict(),
        "left_recursion_eliminated_for": steps["left_recursion_eliminated_for"],
        "step_3_left_factored": steps["left_factored"].to_dict(),
        "left_factored_for": steps["left_factored_for"],
        "final_ll1_table": ll1_final_table,
        "display_only_note": (
            "Display only: parser selection tests LL(1) on the original grammar."
        ),
    }

    # Build all five parsers from the ORIGINAL grammar, timing each build.
    t0 = time.perf_counter()
    ll1_orig = build_ll1_table(grammar)
    ll1_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    t0 = time.perf_counter()
    lr0_auto = build_lr0_automaton(grammar)
    lr0_auto_ms = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    lr0_table = build_lr0_table(grammar, lr0_auto)
    lr0_ms = round(lr0_auto_ms + (time.perf_counter() - t0) * 1000.0, 2)

    t0 = time.perf_counter()
    slr1_table = build_slr1_table(grammar, lr0_auto)
    slr1_ms = round(lr0_auto_ms + (time.perf_counter() - t0) * 1000.0, 2)

    t0 = time.perf_counter()
    clr1_auto = build_clr1_automaton(grammar)
    clr1_auto_ms = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    clr1_table = build_lr1_table(grammar, clr1_auto)
    clr1_ms = round(clr1_auto_ms + (time.perf_counter() - t0) * 1000.0, 2)

    t0 = time.perf_counter()
    lalr1_auto = merge_clr1_to_lalr1(clr1_auto)
    lalr1_table = build_lr1_table(grammar, lalr1_auto)
    lalr1_ms = round(clr1_auto_ms + (time.perf_counter() - t0) * 1000.0, 2)

    lr_tables: dict[str, LRParserTable] = {
        "LR(0)": lr0_table,
        "SLR(1)": slr1_table,
        "LALR(1)": lalr1_table,
        "CLR(1)": clr1_table,
    }
    build_times_ms: dict[str, float] = {
        "LR(0)": lr0_ms,
        "SLR(1)": slr1_ms,
        "LALR(1)": lalr1_ms,
        "CLR(1)": clr1_ms,
    }

    comparison: list[dict[str, Any]] = [
        {
            "parser": "LL(1)",
            "states": "-",
            "table_size": f"{len(ll1_orig['non_terminals'])} rows",
            "build_time_ms": ll1_ms,
            "parse_steps": "-",
            "conflicts": ll1_orig["conflict_count"],
            "conflict_free": ll1_orig["is_conflict_free"],
            "reason": (
                "Conflict-free on the original grammar."
                if ll1_orig["is_conflict_free"]
                else " ".join(ll1_orig["reasons"])
            ),
        }
    ]
    for name in ("LR(0)", "SLR(1)", "LALR(1)", "CLR(1)"):
        tbl = lr_tables[name]
        if tbl.is_conflict_free:
            reason = "Conflict-free."
        else:
            sample = tbl.conflicts[0]["reason"]
            reason = (
                f"{len(tbl.conflicts)} conflict(s); first: {sample}"
            )
        comparison.append(
            {
                "parser": name,
                "states": tbl.state_count,
                "table_size": _lr_table_size(tbl),
                "build_time_ms": build_times_ms[name],
                "parse_steps": "-",
                "conflicts": len(tbl.conflicts),
                "conflict_free": tbl.is_conflict_free,
                "reason": reason,
            }
        )

    candidates = [row for row in comparison if row["conflict_free"]]
    if not candidates:
        raise RuntimeError(
            "No conflict-free parser exists for the current grammar."
        )

    candidates.sort(
        key=lambda row: (
            0 if row["states"] == "-" else int(row["states"]),
            LOOKAHEAD_SIMPLICITY[row["parser"]],
        )
    )
    winner = candidates[0]
    winner_name = winner["parser"]

    eliminated = [row for row in comparison if not row["conflict_free"]]
    elim_names = ", ".join(row["parser"] for row in eliminated) or "none"
    other_valid = [
        f"{row['parser']} ({row['states']} states)"
        for row in candidates[1:]
    ]
    tie_note = (
        f"Compared against {', '.join(other_valid)}."
        if other_valid
        else "It is the only conflict-free parser."
    )
    selection_reason = (
        f"{winner_name} was selected: zero conflicts, {winner['states']} states "
        f"(fewest states, then simplest lookahead method: LR(0) before SLR(1) "
        f"before LALR(1) before CLR(1)). {tie_note} "
        f"Rejected due to conflicts: {elim_names}."
    )

    bundle = CachedParserBundle(
        grammar_hash=ghash,
        grammar=grammar,
        first_follow=first_follow,
        ll1_display=ll1_display,
        ll1_original=ll1_orig,
        lr_tables=lr_tables,
        winner_name=winner_name,
        selection_reason=selection_reason,
        comparison=comparison,
    )
    if cache_result:
        _PARSER_CACHE[ghash] = bundle
    return bundle
