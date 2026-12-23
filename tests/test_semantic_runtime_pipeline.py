"""End-to-end and unit tests for semantic/, runtime/, and pipeline.py.

Covers every required test in AGENTS.md plus runtime zero-division, global
10,000-iteration loop limit, parser comparison metadata, missing-semicolon
hint, shadowing/self-initializer rules, warnings not halting execution, and
forbidden-import checks.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import unittest

from pipeline import get_static_artifacts, run_program


class TestNoForbiddenImportsFull(unittest.TestCase):
    def test_semantic_runtime_pipeline_no_re_or_parser_libs(self) -> None:
        forbidden = {"re", "regex", "ply", "lark", "antlr4"}
        root = Path(__file__).resolve().parent.parent
        targets = list((root / "semantic").glob("*.py"))
        targets += list((root / "runtime").glob("*.py"))
        targets.append(root / "pipeline.py")
        for py_file in targets:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], forbidden)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], forbidden)


class TestRequiredPrograms(unittest.TestCase):
    def test_first_seen_is_identifier_position_in_all_snapshots(self) -> None:
        src = "shuru\n  rakh ginti kul = 10;\n  dass kul;\nmukao"
        res = run_program(src)
        for phase_index in (0, 3, 4, 5):
            row = next(
                r
                for r in res["phases"][phase_index]["symbol_table"]["rows"]
                if r["Symbol"] == "kul"
            )
            self.assertEqual(row["First Seen"], "Line 2, Col 14")

    def test_empty_checklist_category_is_not_needed(self) -> None:
        src = "shuru dass 1; mukao"
        res = run_program(src)
        control_flow = next(
            group
            for group in res["phases"][4]["checklist"]
            if group["category"] == "Control Flow"
        )
        self.assertEqual(control_flow["status"], "not_needed")
        self.assertEqual(control_flow["total"], 0)

    def test_badal_targets_are_counted_as_scoping_checks(self) -> None:
        src = (
            "shuru\n"
            "  rakh ginti kul = 0;\n"
            "  rakh ginti wari = 1;\n"
            "  badal kul = kul + wari;\n"
            "  badal wari = wari + 1;\n"
            "mukao"
        )
        res = run_program(src)
        decl = next(
            group
            for group in res["phases"][4]["checklist"]
            if group["category"] == "Declarations & Scoping"
        )
        badal_checks = [
            check
            for check in decl["checks"]
            if check["message"].startswith("Target '")
        ]
        self.assertEqual(len(badal_checks), 2)

    def test_scope_example_prints_shadowed_then_outer_value(self) -> None:
        scope_path = Path(__file__).resolve().parent.parent / "examples" / "scope.punj"
        res = run_program(scope_path.read_text(encoding="utf-8"))
        self.assertEqual(res["overall_status"], "passed")
        self.assertEqual(res["output"], ["20", "10"])

    def test_celsius_to_fahrenheit_prints_77_0(self) -> None:
        src = "shuru dass 25.0 * 1.8 + 32; mukao"
        res = run_program(src)
        self.assertEqual(res["overall_status"], "passed")
        self.assertEqual(res["output"], ["77.0"])
        json.dumps(res)

    def test_bill_split_prints_57_5(self) -> None:
        src = "shuru dass (150.0 + 80.0) / 4; mukao"
        res = run_program(src)
        self.assertEqual(res["overall_status"], "passed")
        self.assertEqual(res["output"], ["57.5"])

    def test_dohra_loop_adding_1_to_5_prints_15(self) -> None:
        src = (
            "shuru\n"
            "  rakh ginti kul = 0;\n"
            "  rakh ginti wari = 1;\n"
            "  dohra (wari <= 5) {\n"
            "    badal kul = kul + wari;\n"
            "    badal wari = wari + 1;\n"
            "  }\n"
            "  dass kul;\n"
            "mukao"
        )
        res = run_program(src)
        self.assertEqual(res["overall_status"], "passed")
        self.assertEqual(res["output"], ["15"])

    def test_vekh_warna_vekh_warna_all_branches(self) -> None:
        def run_with(n: int) -> list[str]:
            src = (
                f"shuru\n"
                f"  rakh ginti n = {n};\n"
                f"  vekh (n > 10) {{ dass \"high\"; }}\n"
                f"  warna vekh (n == 10) {{ dass \"mid\"; }}\n"
                f"  warna {{ dass \"low\"; }}\n"
                f"mukao"
            )
            res = run_program(src)
            self.assertEqual(res["overall_status"], "passed")
            return res["output"]

        self.assertEqual(run_with(15), ["high"])
        self.assertEqual(run_with(10), ["mid"])
        self.assertEqual(run_with(3), ["low"])

    def test_ashari_formatting_max_4_decimals(self) -> None:
        src = "shuru dass (85.5 + 90.0 + 78.5) / 3; mukao"
        res = run_program(src)
        self.assertEqual(res["output"], ["84.6667"])


class TestRequiredErrorsAndEdgeCases(unittest.TestCase):
    def test_duplicate_declaration_error_points_at_identifier(self) -> None:
        src = (
            "shuru\n"
            "  rakh ginti x = 5;\n"
            "  rakh ginti x = 6;\n"
            "mukao"
        )
        res = run_program(src)
        dup = next(error for error in res["errors"] if "Duplicate" in error["message"])
        self.assertEqual((dup["line"], dup["column"]), (3, 14))

    def test_lexical_error_9abc_stops_at_phase_1(self) -> None:
        res = run_program("shuru rakh ginti x = 9abc; mukao")
        self.assertEqual(res["failed_phase"], 1)
        self.assertEqual(res["phases"][3]["status"], "not_reached")
        self.assertEqual(res["phases"][4]["status"], "not_reached")
        self.assertEqual(res["phases"][5]["status"], "not_reached")
        self.assertIn("9abc", res["errors"][0]["message"])
        # Phases 2 and 3 still show unchanged symbol-table message.
        self.assertEqual(
            res["phases"][1]["symbol_table"]["message"],
            "Symbol table unchanged: this phase works on the grammar, not on your program.",
        )
        self.assertEqual(
            res["phases"][2]["symbol_table"]["message"],
            "Symbol table unchanged: this phase works on the grammar, not on your program.",
        )

    def test_missing_semicolon_hint_points_after_prev_token(self) -> None:
        src = "shuru\n  rakh ginti x = 5\n  dass x;\nmukao"
        res = run_program(src)
        self.assertEqual(res["failed_phase"], 4)
        err = res["errors"][0]
        self.assertIsNotNone(err["hint"])
        self.assertEqual(err["hint"]["message"], "Missing ; after '5' on line 2")
        self.assertEqual(err["hint"]["line"], 2)
        self.assertEqual(err["hint"]["column"], 19)
        self.assertEqual(err["hint"]["pointer"], " " * 18 + "^")

    def test_missing_mukao(self) -> None:
        res = run_program("shuru\n  rakh ginti x = 5;")
        self.assertEqual(res["failed_phase"], 4)
        self.assertIn("mukao", res["errors"][0]["expected"])

    def test_ginti_given_lafz(self) -> None:
        res = run_program('shuru rakh ginti x = "hello"; dass x; mukao')
        self.assertEqual(res["failed_phase"], 5)
        self.assertTrue(any("lafz" in e["message"] for e in res["errors"]))

    def test_undeclared_name_with_suggestion_and_symbol_row(self) -> None:
        src = 'shuru rakh lafz naam = "Ali"; dass nam; mukao'
        res = run_program(src)
        self.assertEqual(res["failed_phase"], 5)
        self.assertEqual(res["errors"][0]["suggestion"], "naam")
        sem_rows = res["phases"][4]["symbol_table"]["rows"]
        nam_row = next(r for r in sem_rows if r["Symbol"] == "nam")
        self.assertEqual(nam_row["Data Type"], "Undeclared")
        self.assertEqual(nam_row["Category"], "Identifier")

    def test_duplicate_name_same_scope(self) -> None:
        res = run_program("shuru rakh ginti x = 1; rakh ginti x = 2; dass x; mukao")
        self.assertEqual(res["failed_phase"], 5)
        self.assertTrue(any("Duplicate" in e["message"] for e in res["errors"]))

    def test_ruk_outside_loop(self) -> None:
        res = run_program("shuru vekh (sach) { ruk; } mukao")
        self.assertEqual(res["failed_phase"], 5)
        self.assertTrue(any("ruk" in e["message"] for e in res["errors"]))

    def test_division_by_variable_holding_zero_is_execution_error(self) -> None:
        src = (
            "shuru\n"
            "  rakh ginti d = 0;\n"
            "  dass 10 / d;\n"
            "mukao"
        )
        res = run_program(src)
        self.assertEqual(res["failed_phase"], 6)
        self.assertIn("zero", res["errors"][0]["message"].lower())

    def test_infinite_dohra_loop_stops_at_limit(self) -> None:
        src = "shuru dohra (sach) { } mukao"
        res = run_program(src)
        self.assertEqual(res["failed_phase"], 6)
        self.assertIn("10,000", res["errors"][0]["message"])

    def test_static_literal_zero_div_and_mod(self) -> None:
        src = (
            "shuru\n"
            "  dass 10 / 0;\n"
            "  dass 10 / 0.0;\n"
            "  dass 10 / -0;\n"
            "  dass 10 / (0);\n"
            "  dass 10 % 0;\n"
            "mukao"
        )
        res = run_program(src)
        self.assertEqual(res["failed_phase"], 5)
        self.assertEqual(len(res["errors"]), 5)

    def test_shadowing_and_self_initializer_uses_outer(self) -> None:
        src = (
            "shuru\n"
            "  rakh ginti x = 10;\n"
            "  {\n"
            "    rakh ginti x = x + 5;\n"
            "    dass x;\n"
            "  }\n"
            "  dass x;\n"
            "mukao"
        )
        res = run_program(src)
        self.assertEqual(res["overall_status"], "passed")
        self.assertEqual(res["output"], ["15", "10"])

    def test_unused_warning_does_not_stop_execution(self) -> None:
        src = (
            "shuru\n"
            "  rakh ginti unused = 1;\n"
            "  badal unused = 2;\n"
            "  dass 42;\n"
            "mukao"
        )
        res = run_program(src)
        self.assertEqual(res["overall_status"], "passed_with_warnings")
        self.assertEqual(res["phases"][4]["status"], "passed_with_warnings")
        self.assertEqual(res["phases"][5]["status"], "passed")
        self.assertEqual(res["output"], ["42"])
        self.assertEqual(len(res["warnings"]), 1)

    def test_comparison_columns_and_parse_steps(self) -> None:
        static = get_static_artifacts()
        ll1_static = next(r for r in static["comparison"] if r["parser"] == "LL(1)")
        self.assertEqual(ll1_static["states"], "-")
        self.assertEqual(ll1_static["table_size"], "20 rows")

        res = run_program("shuru rakh ginti x = 2 + 3 * 4; mukao")
        comp = {r["parser"]: r for r in res["phases"][2]["comparison"]}
        self.assertEqual(comp["LL(1)"]["states"], "-")
        self.assertEqual(comp["LL(1)"]["table_size"], "20 rows")
        self.assertEqual(comp["LL(1)"]["parse_steps"], "-")
        self.assertEqual(comp["LR(0)"]["parse_steps"], "-")
        self.assertIsInstance(comp["SLR(1)"]["parse_steps"], int)
        self.assertIsInstance(comp["LALR(1)"]["parse_steps"], int)
        self.assertIsInstance(comp["CLR(1)"]["parse_steps"], int)
        self.assertIsInstance(comp["SLR(1)"]["build_time_ms"], float)
        self.assertIsInstance(comp["SLR(1)"]["table_size"], int)

    def test_lafz_plus_number_and_ashari_to_ginti_rejected(self) -> None:
        src = (
            "shuru\n"
            '  rakh lafz s = "a" + 1;\n'
            "  rakh ashari a = 2.5;\n"
            "  rakh ginti g = a;\n"
            "  dass s;\n"
            "  dass g;\n"
            "mukao"
        )
        res = run_program(src)
        self.assertEqual(res["failed_phase"], 5)
        self.assertEqual(len(res["errors"]), 2)

    def test_program_a_and_program_b(self) -> None:
        prog_a = (
            "shuru\n"
            "  rakh ginti kul = 0;\n"
            "  rakh ginti wari = 1;\n"
            "  dohra (wari <= 5) {\n"
            "    rakh ginti dugna = wari * 2;\n"
            "    badal kul = kul + dugna;\n"
            "    badal wari = wari + 1;\n"
            "  }\n"
            '  vekh (kul > 20) { dass "wadda"; }\n'
            '  warna vekh (kul == 20) { dass "barabar"; }\n'
            '  warna { dass "chota"; }\n'
            "  dass kul / 4;\n"
            "mukao"
        )
        res_a = run_program(prog_a)
        self.assertEqual(res_a["overall_status"], "passed")
        self.assertEqual(res_a["output"], ["wadda", "7.5"])

        # Verify First Seen uses the identifier's own position in every phase.
        p1_kul = next(r for r in res_a["phases"][0]["symbol_table"]["rows"] if r["Symbol"] == "kul")
        p4_kul = next(r for r in res_a["phases"][3]["symbol_table"]["rows"] if r["Symbol"] == "kul")
        p5_kul = next(r for r in res_a["phases"][4]["symbol_table"]["rows"] if r["Symbol"] == "kul")
        p6_kul = next(r for r in res_a["phases"][5]["symbol_table"]["rows"] if r["Symbol"] == "kul")
        self.assertEqual(p1_kul["First Seen"], "Line 2, Col 14")
        self.assertEqual(p4_kul["First Seen"], "Line 2, Col 14")
        self.assertEqual(p5_kul["First Seen"], "Line 2, Col 14")
        self.assertEqual(p6_kul["First Seen"], "Line 2, Col 14")

        # Control Flow has 0 checks -> "not_needed", not "pass".
        cf_group = next(g for g in res_a["phases"][4]["checklist"] if g["category"] == "Control Flow")
        self.assertEqual(cf_group["status"], "not_needed")
        self.assertEqual(cf_group["total"], 0)

        # badal targets are counted in Declarations & Scoping (2 badal targets).
        decl_group = next(g for g in res_a["phases"][4]["checklist"] if g["category"] == "Declarations & Scoping")
        badal_checks = [c for c in decl_group["checks"] if c["message"].startswith("Target '")]
        self.assertEqual(len(badal_checks), 2)

        prog_b = (
            "shuru\n"
            "  rakh ginti x = 5;\n"
            "  rakh ginti x = 6;\n"
            "  rakh ginti y = 2.5;\n"
            '  rakh lafz naam = "Ali";\n'
            "  dass nam;\n"
            "  vekh (x) { ruk; }\n"
            "  dass x / 0;\n"
            "mukao"
        )
        res_b = run_program(prog_b)
        self.assertEqual(res_b["overall_status"], "failed")
        self.assertEqual(res_b["failed_phase"], 5)
        self.assertEqual(len(res_b["errors"]), 6)
        self.assertEqual(len(res_b["warnings"]), 2)
        self.assertEqual(res_b["phases"][5]["status"], "not_reached")
        # Duplicate declaration points at identifier 'x' (Col 14), not 'rakh' (Col 3).
        dup_err = next(e for e in res_b["errors"] if "Duplicate" in e["message"])
        self.assertEqual((dup_err["line"], dup_err["column"]), (3, 14))
        # Error sentinel type displays as "error", never "<error>".
        nam_print = res_b["phases"][4]["annotated_ast"]["statements"][4]
        self.assertEqual(nam_print["data_type"], "error")
        self.assertEqual(nam_print["expression"]["data_type"], "error")


if __name__ == "__main__":
    unittest.main()
