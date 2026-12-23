"""Three-address code generation and a small TAC machine.

Algorithm: Syntax-directed translation to three-address code with labels,
jumps and short-circuit evaluation (Aho, Lam, Sethi, Ullman — Dragon Book,
2nd ed., Sections 6.2, 6.4 & 6.6).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.symbol_table import format_value
from icg.common import build_names, needs_widening, operand_target, temp_prefix
from semantic.types import ASHARI, FAISLA

MAX_LOOP_ITERATIONS: int = 10_000
JUMPS: frozenset[str] = frozenset({"goto", "ifFalse", "ifTrue"})
UNARY_TEXT: dict[str, str] = {"uminus": "-", "not": "!", "inttofloat": "inttofloat"}


@dataclass(frozen=True)
class Operand:
    """A constant, a variable or a temporary."""

    kind: str  # "const" | "name" | "temp"
    text: str
    data_type: str
    value: Any = None


@dataclass(frozen=True)
class Instruction:
    """One three-address instruction."""

    op: str
    result: Operand | None = None
    arg1: Operand | None = None
    arg2: Operand | None = None
    target: str | None = None
    line: int = 0
    column: int = 0
    loop_test: bool = False

    def text(self) -> str:
        if self.op == "label":
            return f"{self.target}:"
        if self.op == "goto":
            return f"goto {self.target}"
        if self.op == "ifFalse":
            return f"ifFalse {self.arg1.text} goto {self.target}"
        if self.op == "ifTrue":
            return f"if {self.arg1.text} goto {self.target}"
        if self.op == "print":
            return f"print {self.arg1.text}"
        if self.op == "copy":
            return f"{self.result.text} = {self.arg1.text}"
        if self.op in UNARY_TEXT:
            return f"{self.result.text} = {UNARY_TEXT[self.op]} {self.arg1.text}"
        return f"{self.result.text} = {self.arg1.text} {self.op} {self.arg2.text}"


class _Generator:
    def __init__(self, ast: dict[str, Any]) -> None:
        self.names = build_names(ast)
        self.prefix = temp_prefix(self.names)
        self.code: list[Instruction] = []
        self.temp_count = 0
        self.label_count = 0
        self.loop_ends: list[str] = []

    def new_temp(self, data_type: str) -> Operand:
        self.temp_count += 1
        return Operand("temp", f"{self.prefix}{self.temp_count}", data_type)

    def new_label(self) -> str:
        self.label_count += 1
        return f"L{self.label_count}"

    def emit(self, op: str, **fields: Any) -> None:
        self.code.append(Instruction(op, **fields))

    def variable(self, scope: str, name: str, data_type: str) -> Operand:
        return Operand("name", self.names[(scope, name)], data_type)

    def widen(self, operand: Operand, target: str | None) -> Operand:
        if not needs_widening(operand.data_type, target):
            return operand
        if operand.kind == "const":
            return Operand("const", f"{operand.text}.0", ASHARI, float(operand.value))
        temp = self.new_temp(ASHARI)
        self.emit("inttofloat", result=temp, arg1=operand)
        return temp

    def expr(self, node: dict[str, Any]) -> Operand:
        kind = node["kind"]
        if kind == "Literal":
            return Operand("const", node["raw_lexeme"], node["data_type"], node["value"])
        if kind == "Identifier":
            return self.variable(node["scope"], node["name"], node["data_type"])
        if kind == "UnaryOp":
            operand = self.expr(node["operand"])
            temp = self.new_temp(node["data_type"])
            op = "uminus" if node["operator"] == "-" else "not"
            self.emit(op, result=temp, arg1=operand)
            return temp

        op = node["operator"]
        if op in ("&&", "||"):
            left = self.expr(node["left"])
            temp, end = self.new_temp(FAISLA), self.new_label()
            self.emit("copy", result=temp, arg1=left)
            self.emit("ifFalse" if op == "&&" else "ifTrue", arg1=temp, target=end)
            self.emit("copy", result=temp, arg1=self.expr(node["right"]))
            self.emit("label", target=end)
            return temp

        target = operand_target(node)
        left = self.expr(node["left"])
        right = self.expr(node["right"])
        left, right = self.widen(left, target), self.widen(right, target)
        temp = self.new_temp(node["data_type"])
        self.emit(
            op,
            result=temp,
            arg1=left,
            arg2=right,
            line=node["line"],
            column=node["column"],
        )
        return temp

    def block(self, node: dict[str, Any]) -> None:
        for stmt in node["statements"]:
            self.stmt(stmt)

    def stmt(self, node: dict[str, Any]) -> None:
        kind = node["kind"]
        if kind in ("Decl", "Assign"):
            source = node["initializer"] if kind == "Decl" else node["value"]
            value = self.widen(self.expr(source), node["data_type"])
            target = self.variable(node["scope"], node["name"], node["data_type"])
            self.emit("copy", result=target, arg1=value)
        elif kind == "Print":
            self.emit("print", arg1=self.expr(node["expression"]))
        elif kind == "Block":
            self.block(node)
        elif kind == "Break":
            self.emit("goto", target=self.loop_ends[-1])
        elif kind == "If":
            condition = self.expr(node["condition"])
            after_then = self.new_label()
            self.emit("ifFalse", arg1=condition, target=after_then)
            self.block(node["then_block"])
            if node["else_branch"] is None:
                self.emit("label", target=after_then)
            else:
                end = self.new_label()
                self.emit("goto", target=end)
                self.emit("label", target=after_then)
                self.stmt(node["else_branch"])
                self.emit("label", target=end)
        elif kind == "Loop":
            start, end = self.new_label(), self.new_label()
            self.emit("label", target=start)
            condition = self.expr(node["condition"])
            self.emit(
                "ifFalse",
                arg1=condition,
                target=end,
                loop_test=True,
                line=node["line"],
                column=node["column"],
            )
            self.loop_ends.append(end)
            self.block(node["body"])
            self.loop_ends.pop()
            self.emit("goto", target=start)
            self.emit("label", target=end)
        else:
            raise ValueError(f"Unsupported statement: {kind}")


def generate_tac(ast: dict[str, Any]) -> list[Instruction]:
    """Translate a checked, annotated AST into three-address code."""
    generator = _Generator(ast)
    generator.block(ast)
    return generator.code


def _calculate(op: str, a: Any, b: Any) -> Any:
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op == "/":
        return a / b
    if op == "%":
        return a % b
    if op == "<":
        return a < b
    if op == ">":
        return a > b
    if op == "<=":
        return a <= b
    if op == ">=":
        return a >= b
    if op == "==":
        return a == b
    if op == "!=":
        return a != b
    raise ValueError(f"Unsupported TAC operator: {op}")


def run_tac(code: list[Instruction]) -> dict[str, Any]:
    """Execute three-address code; used to prove the translation is correct."""
    labels = {ins.target: i for i, ins in enumerate(code) if ins.op == "label"}
    memory: dict[str, Any] = {}
    output: list[str] = []
    iterations = 0
    position = 0

    def value(operand: Operand) -> Any:
        return operand.value if operand.kind == "const" else memory[operand.text]

    def failure(message: str, ins: Instruction) -> dict[str, Any]:
        error = {"message": message, "line": ins.line, "column": ins.column}
        return {"output": output, "error": error}

    while position < len(code):
        ins = code[position]
        position += 1
        if ins.op == "label":
            continue
        if ins.op == "goto":
            position = labels[ins.target]
        elif ins.op in ("ifFalse", "ifTrue"):
            condition = bool(value(ins.arg1))
            if condition == (ins.op == "ifTrue"):
                position = labels[ins.target]
            elif ins.loop_test:
                iterations += 1
                if iterations > MAX_LOOP_ITERATIONS:
                    return failure("Loop iteration limit exceeded.", ins)
        elif ins.op == "print":
            output.append(format_value(value(ins.arg1), ins.arg1.data_type))
        elif ins.op == "copy":
            memory[ins.result.text] = value(ins.arg1)
        elif ins.op == "inttofloat":
            memory[ins.result.text] = float(value(ins.arg1))
        elif ins.op == "uminus":
            memory[ins.result.text] = -value(ins.arg1)
        elif ins.op == "not":
            memory[ins.result.text] = not value(ins.arg1)
        else:
            left, right = value(ins.arg1), value(ins.arg2)
            if ins.op in ("/", "%") and right == 0:
                word = "Division" if ins.op == "/" else "Modulo"
                return failure(f"{word} by zero at runtime.", ins)
            memory[ins.result.text] = _calculate(ins.op, left, right)

    return {"output": output, "error": None}