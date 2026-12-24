"""Two-stage PunjabiLang compiler pipeline with cached static front-end.

Algorithm: Classic multi-phase compiler pipeline separating grammar/automaton
construction (built once and cached) from per-program compilation and
execution (Aho, Lam, Sethi, Ullman — Dragon Book, 2nd ed., Section 1.2).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.symbol_table import make_unchanged_snapshot
from core.tokens import KEYWORDS
from functools import cache

from icg.selector import generate_intermediate
from lexer.followpos_dfa import LexerDFA, build_followpos_dfa
from lexer.regex_tree import classify_char
from lexer.scanner import scan
from parser.engine import count_parse_steps, parse_tokens
from parser.selector import CachedParserBundle, build_and_select_parsers
from runtime.interpreter import interpret_ast
from semantic.analyzer import analyze_ast
from semantic.sdd import build_sdd


@dataclass
class _StaticPipelineCache:
    lexer_dfa: LexerDFA
    parser_bundle: CachedParserBundle
    lexer_dfa_dict: dict[str, Any]
    regex_tree_dict: dict[str, Any]
    parser_bundle_dict: dict[str, Any]


_CACHE: _StaticPipelineCache | None = None


@cache
def _lexer() -> LexerDFA:
    return build_followpos_dfa()


def tokenize_program(source: str) -> dict[str, Any]:
    """Scan by maximal munch independently of parser construction."""
    dfa = _lexer()
    result = scan(source, dfa)
    graph = dfa.to_dict()
    diagrams = {}
    for token in result["tokens"]:
        target = token["accepting_state"]
        if str(target) not in diagrams:
            diagrams[str(target)] = _token_graph(graph, target)
        state = dfa.start_state
        path = [state]
        for character in token["lexeme"]:
            state = dfa.transitions[state][classify_char(character)]
            path.append(state)
        token["path"] = path
    result["diagrams"] = diagrams
    return result


def _token_graph(graph: dict[str, Any], target: int) -> dict[str, Any]:
    """Reverse reachability keeps only paths to this accepting state."""
    reachable = {target}
    pending = [target]
    while pending:
        current = pending.pop()
        for edge in graph["edges"]:
            if edge["to"] == current and edge["from"] not in reachable:
                reachable.add(edge["from"])
                pending.append(edge["from"])
    states = []
    for row in graph["states"]:
        if row["state"] in reachable:
            states.append({"state": row["state"], "is_accepting": row["state"] == target,
                           "accepts": row["accepts"]})
    return {
        "start_state": graph["start_state"],
        "states": states,
        "edges": [edge for edge in graph["edges"] if edge["to"] in reachable],
    }


def _get_cache() -> _StaticPipelineCache:
    """Build and cache token DFA, grammar sets, LR automata, and selected parser."""
    global _CACHE
    if _CACHE is None:
        dfa = _lexer()
        bundle = build_and_select_parsers()
        _CACHE = _StaticPipelineCache(
            lexer_dfa=dfa,
            parser_bundle=bundle,
            lexer_dfa_dict=dfa.to_dict(),
            regex_tree_dict=dfa.regex_tree.to_dict(),
            parser_bundle_dict=bundle.to_dict(),
        )
    return _CACHE


def get_static_artifacts() -> dict[str, Any]:
    """Return cached static build artefacts for Phases 1, 2, and 3."""
    cache = _get_cache()
    return {
        "keywords": list(KEYWORDS),
        "regex_tree": cache.regex_tree_dict,
        "lexer_dfa": cache.lexer_dfa_dict,
        "grammar": cache.parser_bundle_dict["grammar"],
        "first_follow": cache.parser_bundle_dict["first_follow"],
        "ll1_display": cache.parser_bundle_dict["ll1_display"],
        "comparison": cache.parser_bundle_dict["comparison"],
        "winner": cache.parser_bundle_dict["winner"],
        "selection_reason": cache.parser_bundle_dict["selection_reason"],
        "grammar_hash": cache.parser_bundle_dict["grammar_hash"],
        "parsers": cache.parser_bundle_dict["parsers"],
    }


def _not_reached_phase(phase: int, name: str) -> dict[str, Any]:
    return {
        "phase": phase,
        "name": name,
        "status": "not_reached",
        "errors": [],
        "warnings": [],
        "symbol_table": None,
    }


def _build_comparison_with_steps(
    cache: _StaticPipelineCache,
    tokens: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Copy comparison rows and fill parse_steps for conflict-free LR parsers."""
    rows: list[dict[str, Any]] = []
    for base in cache.parser_bundle.comparison:
        row = dict(base)
        name = row["parser"]
        if (
            tokens is not None
            and row["conflict_free"]
            and name in cache.parser_bundle.lr_tables
        ):
            row["parse_steps"] = count_parse_steps(
                tokens,
                cache.parser_bundle.lr_tables[name],
            )
        else:
            row["parse_steps"] = "-"
        rows.append(row)
    return rows


def run_program(source: str) -> dict[str, Any]:
    """Run the per-program pipeline, stopping at the first phase with errors."""
    cache = _get_cache()

    # Phase 1: Lexical (always runs; reports all lexical errors).
    lex_result = scan(source, cache.lexer_dfa)
    lex_payload = {
        **lex_result,
        "regex_tree": cache.regex_tree_dict,
        "lexer_dfa": cache.lexer_dfa_dict,
    }

    # Phases 2 and 3: Static grammar & parser build (cached; unchanged symbol table).
    phase2 = {
        "phase": 2,
        "name": "Grammar",
        "status": "passed",
        "grammar": cache.parser_bundle_dict["grammar"],
        "ll1_display": cache.parser_bundle_dict["ll1_display"],
        "first_follow": cache.parser_bundle_dict["first_follow"],
        "errors": [],
        "warnings": [],
        "symbol_table": make_unchanged_snapshot(2, "Grammar").to_dict(),
    }

    comparison_rows = _build_comparison_with_steps(
        cache,
        lex_result["tokens"] if lex_result["status"] == "passed" else None,
    )
    phase3 = {
        "phase": 3,
        "name": "Parser",
        "status": "passed",
        "grammar_hash": cache.parser_bundle_dict["grammar_hash"],
        "comparison": comparison_rows,
        "winner": cache.parser_bundle_dict["winner"],
        "selection_reason": cache.parser_bundle_dict["selection_reason"],
        "parsers": cache.parser_bundle_dict["parsers"],
        "errors": [],
        "warnings": [],
        "symbol_table": make_unchanged_snapshot(3, "Parser").to_dict(),
    }

    # Default remaining phases to not_reached; advance only when no errors.
    phase4 = _not_reached_phase(4, "Syntax")
    phase5 = _not_reached_phase(5, "Semantic")
    phase6 = _not_reached_phase(6, "Execution")
    intermediate: dict[str, Any] = {"name": "Intermediate", "status": "not_reached"}

    failed_phase: int | None = None
    active_errors: list[dict[str, Any]] = []
    all_warnings: list[dict[str, Any]] = []
    output: list[str] = []

    if lex_result["status"] == "failed":
        failed_phase = 1
        active_errors = lex_result["errors"]
    else:
        # Phase 4: Syntax (stops at first syntax error).
        phase4 = parse_tokens(lex_result["tokens"], source, cache.parser_bundle)
        if phase4["status"] == "failed":
            failed_phase = 4
            active_errors = phase4["errors"]
        else:
            # Phase 5: Semantic (reports all errors; warnings do not stop execution).
            phase5 = analyze_ast(
                phase4["ast"],
                source,
                phase4["symbol_table"],
            )
            phase5["sdd"] = build_sdd(phase4["parse_tree"])
            all_warnings = phase5["warnings"]
            if phase5["status"] == "failed":
                failed_phase = 5
                active_errors = phase5["errors"]
            else:
                # Phase 6: Execution (runs even when semantic phase has warnings).
                phase6 = interpret_ast(
                    phase5["annotated_ast"],
                    source,
                    phase5["symbol_table"],
                )
                output = phase6["output"]
                if phase6["status"] == "failed":
                    failed_phase = 6
                    active_errors = phase6["errors"]

                # Intermediate code: TAC, DAG and postfix from the checked AST.
                # The interpreter's output is used to verify the translation.
                intermediate = {
                    "name": "Intermediate",
                    "status": "passed",
                    **generate_intermediate(phase5["annotated_ast"], output),
                }

    phases = [lex_payload, phase2, phase3, phase4, phase5, phase6]
    progress = [
        {"phase": p["phase"], "name": p["name"], "status": p["status"]}
        for p in phases
    ]

    if failed_phase is not None:
        overall_status = "failed"
    elif all_warnings:
        overall_status = "passed_with_warnings"
    else:
        overall_status = "passed"

    return {
        "overall_status": overall_status,
        "failed_phase": failed_phase,
        "progress": progress,
        "output": output,
        "errors": active_errors,
        "warnings": all_warnings,
        "phases": phases,
        "intermediate": intermediate,
    }
