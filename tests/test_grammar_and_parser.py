"""Unit tests for grammar/ and parser/ packages (pytest compatible).

Covers exact grammar counts, FIRST/FOLLOW, 3-step display LL(1) transform,
five-parser build/comparison/caching, table-driven shift-reduce parsing,
expected-token simulation on syntax errors, AST lowering, and phase 4 symbol
table formatting.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import unittest

from grammar.first_follow import compute_first_follow
from grammar.grammar import build_punjabilang_grammar
from grammar.ll1_transform import build_ll1_display_steps
from lexer.followpos_dfa import build_followpos_dfa
from lexer.scanner import scan
from parser.engine import parse_tokens
from parser.ll1 import build_ll1_table
from parser.selector import (
    build_and_select_parsers,
    clear_parser_cache,
    get_cache_keys,
)


class TestNoForbiddenImportsGrammarParser(unittest.TestCase):
    def test_grammar_and_parser_do_not_import_re_or_parser_libs(self) -> None:
        forbidden = {"re", "regex", "ply", "lark", "antlr4"}
        root = Path(__file__).resolve().parent.parent
        for folder in ("grammar", "parser"):
            for py_file in (root / folder).glob("*.py"):
                tree = ast.parse(py_file.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            top = alias.name.split(".")[0]
                            self.assertNotIn(top, forbidden, f"{py_file} imports {top}")
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        top = node.module.split(".")[0]
                        self.assertNotIn(top, forbidden, f"{py_file} imports {top}")


class TestGrammarAndTransforms(unittest.TestCase):
    def test_grammar_counts_and_hash(self) -> None:
        g = build_punjabilang_grammar()
        d = g.to_dict()
        self.assertEqual(d["production_count"], 53)
        self.assertEqual(d["non_terminal_count"], 20)
        self.assertEqual(d["terminal_count"], 39)
        self.assertEqual(g.grammar_hash(), build_punjabilang_grammar().grammar_hash())
        json.dumps(d)

    def test_first_follow_and_ll1_display_steps(self) -> None:
        g = build_punjabilang_grammar()
        ff = compute_first_follow(g)
        self.assertEqual(ff["first"]["Program"], ["shuru"])
        self.assertEqual(ff["follow"]["Program"], ["$"])
        self.assertIn("ε", ff["first"]["StmtList"])
        self.assertIn("ε", ff["first"]["Else"])
        self.assertNotIn("warna", ff["follow"]["Else"])
        json.dumps(ff)

        steps = build_ll1_display_steps(g)
        self.assertIn("Else", steps["left_factored_for"])
        factored_group = {
            row["lhs"]: row["alternatives"]
            for row in steps["left_factored"].grouped_display()
        }
        self.assertEqual(factored_group["Else"], ["warna ElseTail", "ε"])
        self.assertEqual(factored_group["ElseTail"], ["Block", "If"])
        final_table = build_ll1_table(steps["left_factored"])
        self.assertTrue(final_table["is_conflict_free"])
        json.dumps(final_table)


class TestParsersAndEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dfa = build_followpos_dfa()
        clear_parser_cache()
        cls.bundle = build_and_select_parsers()

    def test_cache_keyed_by_grammar_hash(self) -> None:
        ghash = self.bundle.grammar.grammar_hash()
        self.assertEqual(get_cache_keys(), [ghash])
        second = build_and_select_parsers()
        self.assertIs(second, self.bundle)

    def test_five_parser_comparison_and_winner(self) -> None:
        d = self.bundle.to_dict()
        names = [r["parser"] for r in d["comparison"]]
        self.assertEqual(names, ["LL(1)", "LR(0)", "SLR(1)", "LALR(1)", "CLR(1)"])
        self.assertFalse(self.bundle.ll1_original["is_conflict_free"])
        self.assertFalse(self.bundle.lr_tables["LR(0)"].is_conflict_free)
        self.assertTrue(self.bundle.lr_tables["SLR(1)"].is_conflict_free)
        self.assertTrue(self.bundle.lr_tables["LALR(1)"].is_conflict_free)
        self.assertTrue(self.bundle.lr_tables["CLR(1)"].is_conflict_free)
        self.assertEqual(self.bundle.winner_name, "SLR(1)")
        json.dumps(d["comparison"])

    def test_parse_valid_precedence_program(self) -> None:
        src = "shuru rakh ginti x = 2 + 3 * 4; mukao"
        lex = scan(src, self.dfa)
        self.assertEqual(lex["status"], "passed")
        res = parse_tokens(lex["tokens"], src, self.bundle)
        self.assertEqual(res["status"], "passed")
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["steps"][-1]["action"], "accept")
        self.assertTrue(all(s.startswith("I") for s in res["visited_states"]))

        # AST must respect precedence: 2 + (3 * 4)
        decl = res["ast"]["statements"][0]
        self.assertEqual(decl["kind"], "Decl")
        self.assertEqual(decl["declared_type"], "ginti")
        self.assertEqual(decl["name"], "x")
        init = decl["initializer"]
        self.assertEqual(init["operator"], "+")
        self.assertEqual(init["left"]["value"], 2)
        self.assertEqual(init["right"]["operator"], "*")
        self.assertEqual(init["right"]["left"]["value"], 3)
        self.assertEqual(init["right"]["right"]["value"], 4)

        # Phase 4 symbol table checks
        rows = res["symbol_table"]["rows"]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["Symbol"], "x")
        self.assertEqual(row["Category"], "Identifier")
        self.assertEqual(row["Terminal"], "id")
        self.assertEqual(row["Phase Status"], "Parsed in Syntax Phase")
        self.assertTrue(row["DFA States"].startswith("I"))
        json.dumps(res)

    def test_parse_if_else_if_else_and_loop(self) -> None:
        src = (
            "shuru\n"
            "  rakh ginti kul = 0;\n"
            "  rakh ginti wari = 1;\n"
            "  dohra (wari <= 5) { badal kul = kul + wari; badal wari = wari + 1; }\n"
            "  vekh (kul == 15) { dass kul; } warna vekh (kul > 10) { dass 1; } warna { dass 0; }\n"
            "mukao"
        )
        lex = scan(src, self.dfa)
        res = parse_tokens(lex["tokens"], src, self.bundle)
        self.assertEqual(res["status"], "passed")
        self.assertEqual(res["ast"]["statements"][3]["kind"], "If")
        self.assertEqual(res["ast"]["statements"][3]["else_branch"]["kind"], "If")
        self.assertEqual(
            res["ast"]["statements"][3]["else_branch"]["else_branch"]["kind"],
            "Block",
        )

    def test_missing_semicolon_syntax_error(self) -> None:
        src = "shuru\n  rakh ginti x = 5\n  dass x;\nmukao"
        lex = scan(src, self.dfa)
        res = parse_tokens(lex["tokens"], src, self.bundle)
        self.assertEqual(res["status"], "failed")
        self.assertEqual(len(res["errors"]), 1)
        err = res["errors"][0]
        self.assertEqual(err["phase"], "Syntax")
        self.assertEqual(err["line"], 3)
        self.assertIn(";", err["expected"])
        self.assertNotIn("mukao", err["expected"])

    def test_missing_mukao_syntax_error(self) -> None:
        src = "shuru\n  rakh ginti x = 5;\n"
        lex = scan(src, self.dfa)
        res = parse_tokens(lex["tokens"], src, self.bundle)
        self.assertEqual(res["status"], "failed")
        self.assertEqual(len(res["errors"]), 1)
        err = res["errors"][0]
        self.assertEqual(err["phase"], "Syntax")
        self.assertIn("mukao", err["expected"])
        self.assertNotIn("$", err["expected"])
        self.assertIn("end of input", err["message"])


if __name__ == "__main__":
    unittest.main()
