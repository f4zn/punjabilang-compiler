"""Generate all intermediate forms and choose the one that fits the program.

Rule: jumps need TAC; repeated calculations suit a DAG; otherwise postfix is
the shortest because it needs no temporaries.
"""

from __future__ import annotations

from typing import Any

from icg.dag import build_dags
from icg.postfix import generate_postfix
from icg.tac import JUMPS, Instruction, generate_tac, run_tac


def _instruction_count(code: list[Instruction]) -> int:
    return sum(1 for ins in code if ins.op != "label")


def _temp_count(code: list[Instruction]) -> int:
    return len({i.result.text for i in code if i.result and i.result.kind == "temp"})


def generate_intermediate(
    ast: dict[str, Any],
    expected_output: list[str] | None = None,
) -> dict[str, Any]:
    """Return TAC, DAG and postfix, the chosen form and a correctness check."""
    tac = generate_tac(ast)
    dag = build_dags(tac)
    reduced = dag["reduced"]
    postfix = generate_postfix(ast)

    has_jumps = any(ins.op in JUMPS for ins in tac)
    before, after = dag["calculations_before"], dag["calculations_after"]

    if has_jumps:
        chosen = "TAC"
        reason = "The program has jumps, so it needs labels and goto."
    elif after < before:
        chosen = "DAG"
        reason = (
            f"There are no jumps, and repeated work is removed: "
            f"{before} calculations become {after}."
        )
    else:
        chosen = "Postfix"
        reason = (
            "There are no jumps and no repeated calculations, so the form "
            "without temporaries is enough."
        )

    tac_run, reduced_run = run_tac(tac), run_tac(reduced)
    return {
        "chosen": chosen,
        "reason": reason,
        "tac": [ins.text() for ins in tac],
        "dag": {
            "blocks": dag["blocks"],
            "calculations_before": before,
            "calculations_after": after,
            "reduced_tac": [ins.text() for ins in reduced],
        },
        "postfix": postfix,
        "comparison": [
            {
                "form": "TAC",
                "size": f"{_instruction_count(tac)} instructions",
                "temporaries": _temp_count(tac),
                "calculations": before,
            },
            {
                "form": "DAG",
                "size": f"{sum(len(b['nodes']) for b in dag['blocks'])} nodes",
                "temporaries": _temp_count(reduced),
                "calculations": after,
            },
            {
                "form": "Postfix",
                "size": f"{len(postfix)} lines",
                "temporaries": 0,
                "calculations": before,
            },
        ],
        "output": tac_run["output"],
        "error": tac_run["error"],
        "verified": (
            None
            if expected_output is None
            else tac_run["output"] == expected_output
            and reduced_run["output"] == expected_output
        ),
    }