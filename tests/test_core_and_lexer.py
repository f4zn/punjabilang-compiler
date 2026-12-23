"""Unit tests for core/ and lexer/ packages (pytest and unittest compatible).

Covers token/keyword lookup, diagnostics and Levenshtein suggestions, symbol
table formatting and snapshots, direct RE-to-DFA followpos construction, and
maximal-munch scanning including all required lexical error cases.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import unittest

from core.ast_nodes import (
    AssignNode,
    BinaryOpNode,
    BlockNode,
    BreakNode,
    DeclNode,
    IdentifierNode,
    IfNode,
    LiteralNode,
    LoopNode,
    ParseTreeNode,
    PrintNode,
    ProgramNode,
    UnaryOpNode,
)
from core.errors import levenshtein_distance, make_diagnostic, suggest_closest_name
from core.symbol_table import (
    SYMBOL_TABLE_COLUMNS,
    UNCHANGED_GRAMMAR_MESSAGE,
    build_lexical_snapshot,
    format_ashari,
    format_value,
    make_unchanged_snapshot,
)
from core.tokens import KEYWORDS, Token, keyword_lookup
from lexer.followpos_dfa import build_followpos_dfa
from lexer.regex_tree import (
    CHAR_CLASSES,
    build_lexer_regex_tree,
    classify_char,
)
from lexer.scanner import scan


class TestNoForbiddenImports(unittest.TestCase):
    def test_compiler_modules_do_not_import_re_or_parser_libs(self) -> None:
        forbidden = {"re", "regex", "ply", "lark", "antlr4"}
        root = Path(__file__).resolve().parent.parent
        for folder in ("core", "lexer"):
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


class TestCoreModules(unittest.TestCase):
    def test_keywords_and_lookup(self) -> None:
        self.assertEqual(len(KEYWORDS), 15)
        for kw in KEYWORDS:
            self.assertEqual(keyword_lookup(kw), kw)
        self.assertEqual(keyword_lookup("shuru1"), "id")
        self.assertEqual(keyword_lookup("my_var"), "id")

    def test_error_pointer_and_levenshtein(self) -> None:
        src = "shuru\n  rakh ginti x = @;\nmukao"
        err = make_diagnostic("Lexical", 2, 18, "Unexpected character '@'.", src)
        self.assertEqual(err.source_line, "  rakh ginti x = @;")
        self.assertEqual(err.pointer, " " * 17 + "^")
        self.assertEqual(levenshtein_distance("ginti", "gint"), 1)
        self.assertEqual(levenshtein_distance("chai", "chay"), 1)
        self.assertEqual(suggest_closest_name("hisa", ["chai", "naan", "hissa"]), "hissa")
        self.assertIsNone(suggest_closest_name("xyzabc", ["chai", "naan"]))
        json.dumps(err.to_dict())

    def test_symbol_table_formatting_and_snapshots(self) -> None:
        self.assertEqual(
            SYMBOL_TABLE_COLUMNS,
            (
                "Symbol",
                "Category",
                "Terminal",
                "Scope",
                "First Seen",
                "Phase Status",
                "DFA States",
                "Data Type",
                "Value",
            ),
        )
        self.assertEqual(format_ashari(77.0), "77.0")
        self.assertEqual(format_ashari(57.5), "57.5")
        self.assertEqual(format_ashari(84.6666667), "84.6667")
        self.assertEqual(format_ashari(3.1000), "3.1")
        self.assertEqual(format_ashari(-0.0), "0.0")
        self.assertEqual(format_value(True, "faisla"), "sach")
        self.assertEqual(format_value(False, "faisla"), "jhoot")
        self.assertEqual(format_value("hello", "lafz"), "hello")
        self.assertEqual(format_value(None, "ginti"), "Unassigned")

        unchanged = make_unchanged_snapshot(2, "Grammar").to_dict()
        self.assertEqual(unchanged["message"], UNCHANGED_GRAMMAR_MESSAGE)
        self.assertEqual(unchanged["rows"], [])

        tokens = [
            Token("shuru", "shuru", None, 1, 1, 5),
            Token("id", "x", "x", 2, 12, 5),
            Token("id", "x", "x", 3, 7, 5),
            Token("int", "5", 5, 2, 16, 4),
        ]
        snap = build_lexical_snapshot(tokens).to_dict()
        self.assertEqual(len(snap["rows"]), 1)
        row = snap["rows"][0]
        self.assertEqual(row["Symbol"], "x")
        self.assertEqual(row["Category"], "Identifier")
        self.assertEqual(row["Terminal"], "id")
        self.assertEqual(row["Scope"], "Pending")
        self.assertEqual(row["First Seen"], "Line 2, Col 12")
        self.assertEqual(row["Phase Status"], "Registered in Lexical Phase")
        self.assertEqual(row["DFA States"], "S5")
        self.assertEqual(row["Data Type"], "Pending")
        self.assertEqual(row["Value"], "Unassigned")
        json.dumps(snap)

    def test_ast_and_parse_tree_serialisation(self) -> None:
        pt = ParseTreeNode("Program", [ParseTreeNode("shuru", lexeme="shuru", line=1, column=1, is_terminal=True)])
        ast_root = ProgramNode(
            line=1,
            column=1,
            statements=[
                DeclNode(line=2, column=1, declared_type="ginti", name="x", initializer=LiteralNode(line=2, column=15, value=1, raw_lexeme="1", data_type="ginti")),
                AssignNode(line=3, column=1, name="x", value=BinaryOpNode(line=3, column=10, operator="+", left=IdentifierNode(line=3, column=10, name="x"), right=UnaryOpNode(line=3, column=14, operator="-", operand=LiteralNode(line=3, column=15, value=2, raw_lexeme="2")))),
                IfNode(line=4, column=1, condition=LiteralNode(line=4, column=7, value=True, raw_lexeme="sach"), then_block=BlockNode(line=4, column=13, statements=[PrintNode(line=4, column=15, expression=IdentifierNode(line=4, column=20, name="x"))])),
                LoopNode(line=5, column=1, condition=LiteralNode(line=5, column=8, value=False, raw_lexeme="jhoot"), body=BlockNode(line=5, column=15, statements=[BreakNode(line=5, column=17)])),
            ],
        )
        json.dumps(pt.to_dict())
        json.dumps(ast_root.to_dict())


class TestLexerRegexTreeAndDFA(unittest.TestCase):
    def test_disjoint_char_classes(self) -> None:
        samples = [
            ("A", "LETTER"),
            ("z", "LETTER"),
            ("_", "LETTER"),
            ("0", "DIGIT"),
            ("9", "DIGIT"),
            (".", "DOT"),
            ('"', "QUOTE"),
            ("/", "SLASH"),
            ("\n", "NEWLINE"),
            (" ", "WS"),
            ("\t", "WS"),
            ("\r", "WS"),
            ("=", "EQ"),
            ("!", "BANG"),
            ("<", "LT"),
            (">", "GT"),
            ("&", "AMP"),
            ("|", "PIPE"),
            ("+", "PLUS"),
            ("-", "MINUS"),
            ("*", "STAR"),
            ("%", "PERCENT"),
            ("(", "LPAREN"),
            (")", "RPAREN"),
            ("{", "LBRACE"),
            ("}", "RBRACE"),
            (";", "SEMI"),
            ("@", "OTHER"),
            ("ਪ", "OTHER"),
        ]
        for ch, expected in samples:
            self.assertEqual(classify_char(ch), expected)
            self.assertIn(expected, CHAR_CLASSES)

    def test_regex_tree_and_followpos(self) -> None:
        tree = build_lexer_regex_tree()
        data = tree.to_dict()
        rule_kinds = {r["token_kind"] for r in data["token_res"]}
        self.assertIn("id", rule_kinds)
        self.assertIn("badnum", rule_kinds)
        self.assertIn("ws", rule_kinds)
        self.assertIn("comment", rule_kinds)
        # Keywords must NOT have separate RE branches.
        for kw in KEYWORDS:
            self.assertNotIn(kw, rule_kinds)
        self.assertGreater(len(data["followpos_table"]), 0)
        json.dumps(data)

    def test_dfa_accepts_badnum_via_longest_match(self) -> None:
        dfa = build_followpos_dfa()
        data = dfa.to_dict()
        self.assertEqual(data["start_state"], 0)
        json.dumps(data)

        def run_dfa(text: str) -> str | None:
            s = dfa.start_state
            for ch in text:
                nxt = dfa.transitions[s].get(classify_char(ch))
                if nxt is None:
                    return None
                s = nxt
            return dfa.accepting.get(s)

        self.assertEqual(run_dfa("9abc"), "badnum")
        self.assertEqual(run_dfa("12.34xyz9"), "badnum")
        self.assertEqual(run_dfa("42"), "int")
        self.assertEqual(run_dfa("25.0"), "float")
        self.assertEqual(run_dfa("shuru"), "id")
        self.assertEqual(run_dfa("=="), "==")
        self.assertEqual(run_dfa("&&"), "&&")
        self.assertEqual(run_dfa("||"), "||")
        self.assertEqual(run_dfa("// hello ਪੰਜਾਬੀ"), "comment")
        self.assertIsNone(run_dfa("9."))
        self.assertIsNone(run_dfa("&"))
        self.assertIsNone(run_dfa("|"))


class TestScanner(unittest.TestCase):
    def setUp(self) -> None:
        self.dfa = build_followpos_dfa()

    def test_valid_multiline_program(self) -> None:
        src = (
            "shuru\r\n"
            "  // Unicode comment: ਪੰਜਾਬੀ سلام\r\n"
            "  rakh ashari c = 25.0;\r\n"
            "  rakh ashari f = c * 1.8 + 32;\r\n"
            '  rakh lafz msg = "Sat Sri Akal ਪੰਜਾਬੀ";\r\n'
            "  rakh faisla ok = sach && !jhoot || (1 <= 2) && (3 != 4);\r\n"
            "  dass f;\r\n"
            "mukao // EOF comment without newline"
        )
        res = scan(src, self.dfa)
        self.assertEqual(res["status"], "passed")
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["ignored"]["comment"], 2)
        json.dumps(res)

        types = [t["token_type"] for t in res["tokens"]]
        self.assertEqual(types[0], "shuru")
        self.assertEqual(types[-1], "mukao")
        self.assertIn("<=", types)
        self.assertIn("!=", types)
        self.assertIn("&&", types)
        self.assertIn("||", types)
        self.assertIn("!", types)

        # String stores raw lexeme and unquoted Unicode value.
        str_tok = next(t for t in res["tokens"] if t["token_type"] == "string")
        self.assertEqual(str_tok["lexeme"], '"Sat Sri Akal ਪੰਜਾਬੀ"')
        self.assertEqual(str_tok["value"], "Sat Sri Akal ਪੰਜਾਬੀ")
        self.assertEqual(str_tok["line"], 5)

        # Exact line/col check on `c` in line 3: `  rakh ashari c = 25.0;`
        c_tok = next(t for t in res["tokens"] if t["lexeme"] == "c")
        self.assertEqual((c_tok["line"], c_tok["column"]), (3, 15))

        # Symbol table contains only `id`s (c, f, msg, ok).
        sym_names = [r["Symbol"] for r in res["symbol_table"]["rows"]]
        self.assertEqual(sym_names, ["c", "f", "msg", "ok"])

    def test_string_has_no_escape_sequences(self) -> None:
        res = scan(r'rakh lafz s = "a\nb";', self.dfa)
        self.assertEqual(res["status"], "passed")
        str_tok = next(t for t in res["tokens"] if t["token_type"] == "string")
        self.assertEqual(str_tok["lexeme"], r'"a\nb"')
        self.assertEqual(str_tok["value"], r"a\nb")

    def test_required_lexical_errors_all_reported(self) -> None:
        src = (
            "shuru\n"
            "  rakh ginti a = 9abc;\n"
            "  rakh ginti b = 9.5xy;\n"
            "  rakh ginti c = @;\n"
            "  rakh faisla d = sach & jhoot | sach;\n"
            '  rakh lafz s = "unclosed\n'
            "  rakh ginti e = 9.;\n"
            "  rakh ashari f = 1.2.3;\n"
            "mukao"
        )
        res = scan(src, self.dfa)
        self.assertEqual(res["status"], "failed")
        messages = [e["message"] for e in res["errors"]]
        self.assertEqual(len(messages), 8)
        self.assertIn("9abc", messages[0])
        self.assertIn("9.5xy", messages[1])
        self.assertIn("@", messages[2])
        self.assertIn("&", messages[3])
        self.assertIn("|", messages[4])
        self.assertIn("Unclosed string", messages[5])
        self.assertIn("'.'", messages[6])
        self.assertIn("'.'", messages[7])
        # Verify exact lines
        lines = [e["line"] for e in res["errors"]]
        self.assertEqual(lines, [2, 3, 4, 5, 5, 6, 7, 8])

    def test_keyword_prefix_scanned_as_identifier(self) -> None:
        res = scan("shuru1 mukao_2 dass3", self.dfa)
        self.assertEqual(res["status"], "passed")
        self.assertEqual([t["token_type"] for t in res["tokens"]], ["id", "id", "id"])

    def test_operator_without_spaces(self) -> None:
        res = scan("x>=3", self.dfa)
        self.assertEqual(res["status"], "passed")
        self.assertEqual(
            [t["token_type"] for t in res["tokens"]],
            ["id", ">=", "int"],
        )
        self.assertEqual(
            [t["lexeme"] for t in res["tokens"]],
            ["x", ">=", "3"],
        )


if __name__ == "__main__":
    unittest.main()
