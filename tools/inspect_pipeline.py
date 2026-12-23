"""Developer inspection helper running Programs A and B through pipeline.py.

Usage: python tools/inspect_pipeline.py
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline import run_program


def dump_symbol_table(phase_obj: dict) -> None:
    st = phase_obj["symbol_table"]
    if st is None:
        print("  (not reached)")
        return
    if st["message"]:
        print(f"  {st['message']}")
        return
    cols = st["columns"]
    print("  " + " | ".join(cols))
    for r in st["rows"]:
        print("  " + " | ".join(str(r[c]) for c in cols))


def dump_program(label: str, source: str) -> None:
    print("=" * 72)
    print(label)
    print("=" * 72)
    res = run_program(source)
    print(f"Overall: {res['overall_status']} (failed_phase={res['failed_phase']})")
    print("\nPhase statuses:")
    for p in res["progress"]:
        print(f"  Phase {p['phase']} ({p['name']}): {p['status']}")

    print("\nParser comparison (Phase 3):")
    for row in res["phases"][2]["comparison"]:
        print(
            f"  {row['parser']:<7} | states={str(row['states']):<4} | "
            f"size={str(row['table_size']):<8} | build={row['build_time_ms']:>6} ms | "
            f"steps={str(row['parse_steps']):<4} | conflicts={row['conflicts']}"
        )

    print("\nSymbol table snapshots:")
    for p in res["phases"]:
        print(f"\n[Phase {p['phase']} — {p['name']}]")
        dump_symbol_table(p)

    p5 = res["phases"][4]
    if p5["status"] != "not_reached":
        print("\nSemantic checklist:")
        for grp in p5["checklist"]:
            print(
                f"  [{grp['status'].upper()}] {grp['category']} "
                f"(pass={grp['passed']}, fail={grp['failed']}, warn={grp['warnings']}, total={grp['total']})"
            )
            for chk in grp["checks"]:
                print(
                    f"    - L{chk['line']}: [{chk['result']}] {chk['message']}"
                )

        print("\nAnnotated AST (JSON):")
        print(json.dumps(p5["annotated_ast"], indent=2))

    if res["errors"]:
        print("\nErrors:")
        for e in res["errors"]:
            print(f"  [{e['phase']} Error] L{e['line']}:C{e['column']}: {e['message']}")
            print(f"    {e['source_line']}")
            print(f"    {e['pointer']}")
            if e.get("hint"):
                print(f"    Hint: {e['hint']['message']}")

    if res["warnings"]:
        print("\nWarnings:")
        for w in res["warnings"]:
            print(f"  [{w['phase']} Warning] L{w['line']}:C{w['column']}: {w['message']}")

    print("\nProgram output:")
    if res["output"]:
        for line in res["output"]:
            print(f"  {line}")
    else:
        print("  (none)")


def main() -> None:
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
    dump_program("PROGRAM A", prog_a)
    print()
    dump_program("PROGRAM B", prog_b)


if __name__ == "__main__":
    main()
