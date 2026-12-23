"""Developer inspection helper for PunjabiLang grammar and multi-parser build.

Usage: python tools/inspect_parser.py
"""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lexer.followpos_dfa import build_followpos_dfa
from lexer.scanner import scan
from parser.engine import parse_tokens
from parser.selector import build_and_select_parsers


def print_ast(node: dict, indent: int = 0) -> None:
    pad = "  " * indent
    kind = node["kind"]
    if kind == "Program":
        print(f"{pad}Program")
        for s in node["statements"]:
            print_ast(s, indent + 1)
    elif kind == "Decl":
        print(f"{pad}Decl({node['declared_type']} {node['name']})")
        print_ast(node["initializer"], indent + 1)
    elif kind == "BinaryOp":
        print(f"{pad}BinaryOp({node['operator']})")
        print_ast(node["left"], indent + 1)
        print_ast(node["right"], indent + 1)
    elif kind == "Literal":
        print(f"{pad}Literal({node['value']!r})")
    else:
        print(f"{pad}{kind}")


def print_parse_tree(node: dict, indent: int = 0) -> None:
    pad = "  " * indent
    if node["is_terminal"]:
        print(f"{pad}{node['symbol']} ({node['lexeme']!r})")
    else:
        print(f"{pad}{node['symbol']}")
        for ch in node["children"]:
            print_parse_tree(ch, indent + 1)


def main() -> None:
    bundle = build_and_select_parsers()
    gd = bundle.grammar.to_dict()
    print("=== COUNTS ===")
    print(
        f"productions={gd['production_count']}, "
        f"terminals={gd['terminal_count']}, "
        f"non_terminals={gd['non_terminal_count']}, "
        f"grammar_hash={gd['grammar_hash'][:16]}..."
    )

    print("\n=== FIRST AND FOLLOW ===")
    for row in bundle.first_follow["table"]:
        print(
            f"{row['non_terminal']:<10} | FIRST = {{{', '.join(row['first'])}}} "
            f"| FOLLOW = {{{', '.join(row['follow'])}}}"
        )

    print("\n=== LL(1) DISPLAY-ONLY TRANSFORM ===")
    s2 = bundle.ll1_display["step_2_left_recursion_removed"]
    s3 = bundle.ll1_display["step_3_left_factored"]
    ft = bundle.ll1_display["final_ll1_table"]
    print(
        f"Step 2 (LR removed): {s2['production_count']} prods, "
        f"{s2['non_terminal_count']} NTs, "
        f"transformed={bundle.ll1_display['left_recursion_eliminated_for']}"
    )
    print(
        f"Step 3 (Left factored): {s3['production_count']} prods, "
        f"{s3['non_terminal_count']} NTs, "
        f"factored={bundle.ll1_display['left_factored_for']}"
    )
    print(
        f"Step 3 LL(1) table conflict-free: {ft['is_conflict_free']} "
        f"(conflicts={ft['conflict_count']})"
    )

    print("\n=== FIVE-PARSER COMPARISON ===")
    for row in bundle.comparison:
        print(
            f"{row['parser']:<8} | states={row['states']:<4} | "
            f"conflicts={row['conflicts']:<3} | free={row['conflict_free']} | "
            f"{row['reason']}"
        )

    for lr_name in ("SLR(1)", "LALR(1)"):
        tbl = bundle.lr_tables[lr_name]
        if tbl.conflicts:
            print(f"\n!!! STOP: {lr_name} HAS CONFLICTS !!!")
            for c in tbl.conflicts:
                print(f"State: {c['state']}, Terminal: {c['terminal']}, Type: {c['conflict_type']}")
                print(f"  {c['reason']}")
                print("  Items:")
                for item in c["items"]:
                    print(f"    {item}")

    print("\n=== WINNER ===")
    print(f"Winner: {bundle.winner_name}")
    print(f"Reason: {bundle.selection_reason}")

    dfa = build_followpos_dfa()
    src = "shuru rakh ginti x = 2 + 3 * 4; mukao"
    lex = scan(src, dfa)
    parsed = parse_tokens(lex["tokens"], src, bundle)

    print(f"\n=== STACK / INPUT / ACTION ({src}) ===")
    for st in parsed["steps"]:
        print(
            f"{st['step']:>2} | {st['stack']} | {st['input']} | {st['action']}"
        )

    print("\n=== PARSE TREE ===")
    print_parse_tree(parsed["parse_tree"])

    print("\n=== AST ===")
    print_ast(parsed["ast"])

    print("\n=== PHASE 4 SYMBOL TABLE ===")
    cols = parsed["symbol_table"]["columns"]
    print(" | ".join(cols))
    for r in parsed["symbol_table"]["rows"]:
        print(" | ".join(str(r[c]) for c in cols))

    print("\n=== SYNTAX ERROR: MISSING ; ===")
    s_err1 = "shuru\n  rakh ginti x = 5\n  dass x;\nmukao"
    r1 = parse_tokens(scan(s_err1, dfa)["tokens"], s_err1, bundle)
    for e in r1["errors"]:
        print(f"[Syntax Error] Line {e['line']}, Col {e['column']}: {e['message']}")
        print(f"  {e['source_line']}")
        print(f"  {e['pointer']}")

    print("\n=== SYNTAX ERROR: MISSING mukao ===")
    s_err2 = "shuru\n  rakh ginti x = 5;"
    r2 = parse_tokens(scan(s_err2, dfa)["tokens"], s_err2, bundle)
    for e in r2["errors"]:
        print(f"[Syntax Error] Line {e['line']}, Col {e['column']}: {e['message']}")
        print(f"  {e['source_line']}")
        print(f"  {e['pointer']}")


if __name__ == "__main__":
    main()
