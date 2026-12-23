"""Postfix (reverse Polish) code generation.

Algorithm: Postorder AST traversal — operands first, then the operator
(Aho, Lam, Sethi, Ullman — Dragon Book, 2nd ed., Section 2.3.1).
"""

from __future__ import annotations

from typing import Any

from icg.common import build_names, needs_widening, operand_target


class _Postfix:
    def __init__(self, ast: dict[str, Any]) -> None:
        self.names = build_names(ast)
        self.lines: list[str] = []
        self.label_count = 0
        self.loop_ends: list[str] = []

    def new_label(self) -> str:
        self.label_count += 1
        return f"L{self.label_count}"

    def widened(self, node: dict[str, Any], target: str | None) -> list[str]:
        if not needs_widening(node["data_type"], target):
            return self.expr(node)
        if node["kind"] == "Literal":
            return [f"{node['raw_lexeme']}.0"]
        return self.expr(node) + ["inttofloat"]

    def expr(self, node: dict[str, Any]) -> list[str]:
        kind = node["kind"]
        if kind == "Literal":
            return [node["raw_lexeme"]]
        if kind == "Identifier":
            return [self.names[(node["scope"], node["name"])]]
        if kind == "UnaryOp":
            op = "uminus" if node["operator"] == "-" else "!"
            return self.expr(node["operand"]) + [op]
        target = operand_target(node)
        return (
            self.widened(node["left"], target)
            + self.widened(node["right"], target)
            + [node["operator"]]
        )

    def add(self, *parts: str) -> None:
        self.lines.append(" ".join(parts))

    def block(self, node: dict[str, Any]) -> None:
        for stmt in node["statements"]:
            self.stmt(stmt)

    def stmt(self, node: dict[str, Any]) -> None:
        kind = node["kind"]
        if kind in ("Decl", "Assign"):
            source = node["initializer"] if kind == "Decl" else node["value"]
            name = self.names[(node["scope"], node["name"])]
            self.add(name, *self.widened(source, node["data_type"]), "=")
        elif kind == "Print":
            self.add(*self.expr(node["expression"]), "print")
        elif kind == "Block":
            self.block(node)
        elif kind == "Break":
            self.add(self.loop_ends[-1], "jump")
        elif kind == "If":
            after_then = self.new_label()
            self.add(*self.expr(node["condition"]), after_then, "jumpFalse")
            self.block(node["then_block"])
            if node["else_branch"] is None:
                self.add(f"{after_then}:")
            else:
                end = self.new_label()
                self.add(end, "jump")
                self.add(f"{after_then}:")
                self.stmt(node["else_branch"])
                self.add(f"{end}:")
        elif kind == "Loop":
            start, end = self.new_label(), self.new_label()
            self.add(f"{start}:")
            self.add(*self.expr(node["condition"]), end, "jumpFalse")
            self.loop_ends.append(end)
            self.block(node["body"])
            self.loop_ends.pop()
            self.add(start, "jump")
            self.add(f"{end}:")
        else:
            raise ValueError(f"Unsupported statement: {kind}")


def generate_postfix(ast: dict[str, Any]) -> list[str]:
    """Translate a checked, annotated AST into postfix lines."""
    generator = _Postfix(ast)
    generator.block(ast)
    return generator.lines
