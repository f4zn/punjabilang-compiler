"""DAG construction for basic blocks and removal of repeated calculations.

Algorithm: Basic-block partitioning by leaders (Algorithm 8.5) and DAG
construction by value numbering (Aho, Lam, Sethi, Ullman — Dragon Book,
2nd ed., Sections 6.1.2, 8.4.1 & 8.5).
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from icg.tac import JUMPS, UNARY_TEXT, Instruction, Operand
from semantic.types import LAFZ

NOT_CALCULATIONS: frozenset[str] = JUMPS | {"label", "copy", "print"}


def split_blocks(code: list[Instruction]) -> list[list[Instruction]]:
    """Split TAC into basic blocks: start at labels, end after jumps."""
    blocks: list[list[Instruction]] = []
    current: list[Instruction] = []
    for ins in code:
        if ins.op == "label" and current:
            blocks.append(current)
            current = []
        current.append(ins)
        if ins.op in JUMPS:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)
    return blocks


class _BlockDAG:
    """Builds the DAG of one basic block."""

    def __init__(self) -> None:
        self.nodes: list[dict[str, Any]] = []
        self.known: dict[tuple[Any, ...], int] = {}
        self.current: dict[str, int] = {}
        self.holders: dict[int, Operand] = {}

    def new_node(self, key: tuple[Any, ...], label: str, children: list[int]) -> int:
        node_id = len(self.nodes)
        self.nodes.append(
            {"id": node_id, "label": label, "children": children, "names": []}
        )
        self.known[key] = node_id
        return node_id

    def node_of(self, operand: Operand) -> int:
        if operand.kind != "const" and operand.text in self.current:
            return self.current[operand.text]
        key = (operand.kind, operand.data_type, operand.text)
        if key in self.known:
            return self.known[key]
        node_id = self.new_node(key, operand.text, [])
        if operand.kind != "const":
            self.current[operand.text] = node_id
        return node_id

    def name_node(self, variable: Operand, node_id: int) -> None:
        """Move a variable's label to the node that now holds its value."""
        for node in self.nodes:
            if variable.text in node["names"]:
                node["names"].remove(variable.text)
        self.current[variable.text] = node_id
        if variable.kind == "name":
            self.nodes[node_id]["names"].append(variable.text)

    def calculation(self, ins: Instruction) -> tuple[int, bool]:
        """Return the node for a calculation, and whether it already existed."""
        children = [self.node_of(ins.arg1)]
        if ins.arg2 is not None:
            children.append(self.node_of(ins.arg2))
        swappable = ins.op in ("*", "==", "!=") or (
            ins.op == "+" and ins.result.data_type != LAFZ
        )
        key_children = sorted(children) if swappable else children
        key = ("op", ins.op, ins.result.data_type, *key_children)
        if key in self.known:
            return self.known[key], True
        label = UNARY_TEXT.get(ins.op, ins.op)
        return self.new_node(key, label, children), False


def build_dags(code: list[Instruction]) -> dict[str, Any]:
    """Build one DAG per basic block and the TAC without repeated work."""
    blocks: list[dict[str, Any]] = []
    reduced: list[Instruction] = []
    replacements: dict[str, Operand] = {}
    before = after = 0

    def updated(operand: Operand | None) -> Operand | None:
        if operand is not None and operand.kind == "temp":
            return replacements.get(operand.text, operand)
        return operand

    for number, block in enumerate(split_blocks(code), start=1):
        dag = _BlockDAG()
        for original in block:
            ins = replace(
                original, arg1=updated(original.arg1), arg2=updated(original.arg2)
            )
            if ins.op in NOT_CALCULATIONS:
                if ins.op == "copy":
                    dag.name_node(ins.result, dag.node_of(ins.arg1))
                elif ins.arg1 is not None:
                    dag.node_of(ins.arg1)
                reduced.append(ins)
                continue

            node_id, repeated = dag.calculation(ins)
            counted = ins.op != "inttofloat"
            before += counted
            if repeated:
                replacements[ins.result.text] = dag.holders[node_id]
                continue
            after += counted
            dag.current[ins.result.text] = node_id
            dag.holders[node_id] = ins.result
            reduced.append(ins)
        if dag.nodes:
            blocks.append({"block": number, "nodes": dag.nodes})

    return {
        "blocks": blocks,
        "calculations_before": before,
        "calculations_after": after,
        "reduced": reduced,
    }