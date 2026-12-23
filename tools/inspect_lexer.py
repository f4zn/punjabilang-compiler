"""Developer inspection helper for the PunjabiLang direct-DFA lexer.

Usage: python tools/inspect_lexer.py
"""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lexer.followpos_dfa import build_followpos_dfa
from lexer.scanner import scan


def main() -> None:
    dfa = build_followpos_dfa()
    rt = dfa.regex_tree.to_dict()
    dfa_dict = dfa.to_dict()

    print("=== 2A. TOKEN REs ===")
    for r in rt["token_res"]:
        print(
            f"p={r['priority']:>2} | {r['token_kind']:<8} | "
            f"{r['category']:<7} | {r['display_regex']}"
        )

    print(
        f"\n=== 2B. FOLLOWPOS TABLE "
        f"(root_firstpos={len(rt['root_firstpos'])} items, "
        f"total positions={len(rt['followpos_table'])}) ==="
    )
    print(f"root_firstpos = {rt['root_firstpos']}")
    for row in rt["followpos_table"]:
        fp = row["followpos"]
        fp_str = (
            str(fp)
            if len(fp) <= 12
            else f"[{', '.join(map(str, fp[:6]))}, ..., {', '.join(map(str, fp[-3:]))}] ({len(fp)} items)"
        )
        print(f"{row['position']:>3} | {row['symbol']:<10} | {row['rule']:<8} | {fp_str}")

    print(
        f"\n=== 3. DFA TRANSITION TABLE "
        f"({dfa_dict['state_count']} states, start=S{dfa_dict['start_state']}) ==="
    )
    for st in dfa_dict["states"]:
        acc = (
            f"ACCEPT:{st['accepts']}({st['category']})"
            if st["is_accepting"]
            else "-"
        )
        trans = st["transitions"]
        if len(trans) > 8:
            by_dst: dict[int, list[str]] = {}
            for cls, dst in trans.items():
                by_dst.setdefault(dst, []).append(cls)
            parts = []
            for dst, classes in sorted(by_dst.items()):
                if len(classes) > 5:
                    parts.append(f"[{len(classes)} classes] -> S{dst}")
                else:
                    parts.append(f"{'/'.join(classes)} -> S{dst}")
            t_str = "; ".join(parts)
        else:
            t_str = "; ".join(f"{k} -> S{v}" for k, v in trans.items())
        print(f"S{st['state']:<2} | {acc:<26} | {t_str}")

    valid_src = (
        "shuru\n"
        "  // Celsius to Fahrenheit\n"
        "  rakh ashari c = 25.0;\n"
        "  rakh ashari f = c * 1.8 + 32;\n"
        '  rakh lafz label = "Taapmaan ਪੰਜਾਬੀ";\n'
        "  dass f;\n"
        "mukao"
    )
    print("\n=== 4A. TOKENS (VALID MULTI-LINE PROGRAM) ===")
    v_res = scan(valid_src, dfa)
    print(
        f"status={v_res['status']}, errors={len(v_res['errors'])}, "
        f"ignored={v_res['ignored']}"
    )
    for t in v_res["tokens"]:
        print(
            f"L{t['line']}:C{t['column']:<2} | {t['token_type']:<7} | "
            f"{t['lexeme']!r:<22} | val={t['value']!r:<20} | S{t['accepting_state']}"
        )

    print("\n=== 4B. PHASE 1 SYMBOL TABLE ===")
    cols = v_res["symbol_table"]["columns"]
    print(" | ".join(cols))
    for r in v_res["symbol_table"]["rows"]:
        print(" | ".join(str(r[col]) for col in cols))

    err_src = (
        "shuru\n"
        "  rakh ginti x = 9abc;\n"
        "  rakh ginti y = @;\n"
        '  rakh lafz s = "hello world\n'
        "mukao"
    )
    print("\n=== 5. ERROR PROGRAM OUTPUT (9abc, @, unclosed string) ===")
    e_res = scan(err_src, dfa)
    print(
        f"status={e_res['status']}, tokens={len(e_res['tokens'])}, "
        f"errors={len(e_res['errors'])}"
    )
    for e in e_res["errors"]:
        print(f"[Lexical Error] Line {e['line']}, Col {e['column']}: {e['message']}")
        print(f"  {e['source_line']}")
        print(f"  {e['pointer']}")


if __name__ == "__main__":
    main()
