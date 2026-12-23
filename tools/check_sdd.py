"""Print the SDD results for one valid and one invalid program."""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")

from pipeline import run_program
from semantic.sdd import build_sdd

GOOD = """shuru
  rakh ginti x = 2;
  rakh ashari y = x / 2 + 1.5;
  dohra (x > 3) { ruk; }
  dass y;
mukao"""

BAD = """shuru
  rakh ginti y = 2.5;
  ruk;
  dass y;
mukao"""


def show_checks(node):
    attrs = node["attributes"]
    if "check" in attrs:
        print(f"  {node['symbol']:<6} {attrs['check']:<7} {attrs['check_detail']}")
    for child in node["children"]:
        show_checks(child)


for title, code in (("GOOD", GOOD), ("BAD", BAD)):
    sdd = build_sdd(run_program(code)["phases"][3]["parse_tree"])
    if title == "GOOD":
        print("Rules:", len(sdd["rules"]))
        for number in (11, 23, 37):
            row = sdd["rules"][number - 1]
            print(f"\n{row['number']}. {row['rule']}")
            for rule in row["semantic_rules"]:
                print("     ", rule)
    print(f"\n{title}")
    show_checks(sdd["annotated_parse_tree"])