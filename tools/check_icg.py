"""Check the chosen form and output of every example that passes Phase 5."""

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from icg.selector import generate_intermediate
from pipeline import run_program

REPEATED = """shuru
  rakh ginti a = 2;
  rakh ginti b = 3;
  rakh ginti x = (a + b) * (a + b);
  dass x;
mukao"""

CHANGED = """shuru
  rakh ginti a = 2;
  rakh ginti b = 3;
  dass a + b;
  badal a = 5;
  dass a + b;
mukao"""

programs = {p.stem: p.read_text(encoding="utf-8") for p in sorted((ROOT / "examples").glob("*.punj"))}
programs["REPEATED"] = REPEATED
programs["CHANGED"] = CHANGED

for name, code in programs.items():
    run = run_program(code)
    semantic = run["phases"][4]
    if semantic["status"] not in ("passed", "passed_with_warnings"):
        continue
    result = generate_intermediate(semantic["annotated_ast"], run["output"])
    print(f"{name:<16} {result['chosen']:<8} verified={result['verified']}")
    if name == "chai_naan":
        print("\n   TAC\n     " + "\n     ".join(result["tac"]))
        print("\n   Postfix\n     " + "\n     ".join(result["postfix"]) + "\n")
    if name == "REPEATED":
        print("\n   Without repeated work\n     " + "\n     ".join(result["dag"]["reduced_tac"]) + "\n")