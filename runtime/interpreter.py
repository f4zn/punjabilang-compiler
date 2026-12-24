"""Tree-walking AST interpreter with loop-iteration guard and scoped snapshots.

Algorithm: Recursive AST evaluation with lexically scoped environments,
short-circuit boolean evaluation, break-signal unwinding, and a global
10,000-iteration loop guard (Aho, Lam, Sethi, Ullman — Dragon Book, 2nd ed.,
Section 2.5 & Chapter 7).

Scope names are read from the annotated AST, so they always match the names
given by the semantic analyzer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.errors import CompilerError, make_diagnostic
from core.symbol_table import (
    PHASE_STATUS_EXECUTION,
    SymbolTableRow,
    SymbolTableSnapshot,
    format_value,
)

MAX_LOOP_ITERATIONS: int = 10_000


class _BreakSignal(Exception):
    """Internal control-flow signal raised by 'ruk;' inside a 'dohra' loop."""


class _RuntimeTrap(Exception):
    """Internal exception carrying a formatted Execution-phase CompilerError."""

    def __init__(self, error: CompilerError) -> None:
        super().__init__(error.message)
        self.error = error


@dataclass
class _RuntimeSlot:
    name: str
    scope_name: str
    data_type: str
    value: Any = None


class _Env:
    def __init__(self, name: str, parent: _Env | None = None) -> None:
        self.name = name
        self.parent = parent
        self.slots: dict[str, _RuntimeSlot] = {}

    def lookup(self, name: str) -> _RuntimeSlot:
        cur: _Env | None = self
        while cur is not None:
            if name in cur.slots:
                return cur.slots[name]
            cur = cur.parent
        raise KeyError(f"Runtime lookup failed for '{name}' in scope '{self.name}'.")


class _Interpreter:
    def __init__(
        self,
        source: str,
        semantic_symbol_table: dict[str, Any] | None,
    ) -> None:
        self.source = source
        self.output: list[str] = []
        self.loop_iterations: int = 0
        self.rows_order: list[dict[str, Any]] = []
        self.row_by_key: dict[tuple[str, str], dict[str, Any]] = {}
        self.last_values: dict[tuple[str, str], tuple[Any, str]] = {}
        self.trace = None

        if semantic_symbol_table:
            for row in semantic_symbol_table.get("rows", []):
                copied = dict(row)
                copied["Phase Status"] = PHASE_STATUS_EXECUTION
                copied["Value"] = "Unassigned"
                key = (row["Scope"], row["Symbol"])
                self.rows_order.append(copied)
                self.row_by_key[key] = copied

    def _record_value(self, scope_name: str, name: str, dtype: str, val: Any) -> None:
        key = (scope_name, name)
        self.last_values[key] = (val, dtype)
        if key in self.row_by_key:
            self.row_by_key[key]["Value"] = format_value(val, dtype)

    def _eval_expr(self, node: dict[str, Any], env: _Env) -> Any:
        value = self._evaluate(node, env)
        if self.trace is not None:
            if isinstance(value, str) and len(value) > 16384 or isinstance(value, int) and value.bit_length() > 4096:
                raise OverflowError("Value too large for preview")
            self.trace[node["line"], node["column"]] = format_value(value, node["data_type"])
        return value

    def _evaluate(self, node: dict[str, Any], env: _Env) -> Any:
        kind = node["kind"]

        if kind == "Literal":
            return node["value"]

        if kind == "Identifier":
            slot = env.lookup(node["name"])
            return slot.value

        if kind == "UnaryOp":
            op = node["operator"]
            val = self._eval_expr(node["operand"], env)
            if op == "-":
                return -val
            if op == "!":
                return not bool(val)
            raise ValueError(f"Unsupported unary operator: {op}")

        if kind == "BinaryOp":
            op = node["operator"]

            # Short-circuit logical operators.
            if op == "&&":
                left = self._eval_expr(node["left"], env)
                if not left:
                    return False
                return bool(self._eval_expr(node["right"], env))
            if op == "||":
                left = self._eval_expr(node["left"], env)
                if left:
                    return True
                return bool(self._eval_expr(node["right"], env))

            left = self._eval_expr(node["left"], env)
            right = self._eval_expr(node["right"], env)

            if op == "+":
                return left + right
            if op == "-":
                return left - right
            if op == "*":
                return left * right
            if op == "/":
                if right == 0:
                    raise _RuntimeTrap(
                        make_diagnostic(
                            "Execution",
                            node["line"],
                            node["column"],
                            "Division by zero at runtime.",
                            self.source,
                        )
                    )
                return float(left) / float(right)
            if op == "%":
                if right == 0:
                    raise _RuntimeTrap(
                        make_diagnostic(
                            "Execution",
                            node["line"],
                            node["column"],
                            "Modulo by zero at runtime.",
                            self.source,
                        )
                    )
                return int(left) % int(right)
            if op == "<":
                return left < right
            if op == ">":
                return left > right
            if op == "<=":
                return left <= right
            if op == ">=":
                return left >= right
            if op == "==":
                return left == right
            if op == "!=":
                return left != right
            raise ValueError(f"Unsupported binary operator: {op}")

        raise ValueError(f"Unsupported expression AST node: {kind}")

    def _coerce(self, target_type: str, val: Any) -> Any:
        if target_type == "ashari" and isinstance(val, int) and not isinstance(val, bool):
            return float(val)
        return val

    def _exec_block(self, node: dict[str, Any], env: _Env) -> None:
        for stmt in node["statements"]:
            self._exec_stmt(stmt, env)

    def _exec_if(self, node: dict[str, Any], parent_env: _Env) -> None:
        if self._eval_expr(node["condition"], parent_env):
            then_block = node["then_block"]
            then_env = _Env(then_block["scope"], parent=parent_env)
            self._exec_block(then_block, then_env)
            return

        else_branch = node.get("else_branch")
        if else_branch is not None:
            if else_branch["kind"] == "If":
                self._exec_if(else_branch, parent_env)
            else:
                else_env = _Env(else_branch["scope"], parent=parent_env)
                self._exec_block(else_branch, else_env)

    def _exec_stmt(self, node: dict[str, Any], env: _Env) -> None:
        kind = node["kind"]

        if kind == "Decl":
            # Evaluate initializer BEFORE installing new variable (shadowing safe).
            val = self._coerce(
                node["declared_type"],
                self._eval_expr(node["initializer"], env),
            )
            slot = _RuntimeSlot(
                name=node["name"],
                scope_name=env.name,
                data_type=node["declared_type"],
                value=val,
            )
            env.slots[node["name"]] = slot
            self._record_value(env.name, slot.name, slot.data_type, val)
            if self.trace is not None:
                self.trace[node["name_line"], node["name_column"]] = format_value(val, slot.data_type)
            return

        if kind == "Assign":
            slot = env.lookup(node["name"])
            val = self._coerce(
                slot.data_type,
                self._eval_expr(node["value"], env),
            )
            slot.value = val
            self._record_value(slot.scope_name, slot.name, slot.data_type, val)
            if self.trace is not None:
                self.trace[node["name_line"], node["name_column"]] = format_value(val, slot.data_type)
            return

        if kind == "Print":
            expr = node["expression"]
            val = self._eval_expr(expr, env)
            self.output.append(format_value(val, expr.get("data_type")))
            return

        if kind == "If":
            self._exec_if(node, env)
            return

        if kind == "Loop":
            body = node["body"]
            while self._eval_expr(node["condition"], env):
                self.loop_iterations += 1
                if self.loop_iterations > MAX_LOOP_ITERATIONS:
                    raise _RuntimeTrap(
                        make_diagnostic(
                            "Execution",
                            node["line"],
                            node["column"],
                            (
                                f"Loop iteration limit exceeded "
                                f"(maximum {MAX_LOOP_ITERATIONS:,} total iterations)."
                            ),
                            self.source,
                        )
                    )
                body_env = _Env(body["scope"], parent=env)
                try:
                    self._exec_block(body, body_env)
                except _BreakSignal:
                    break
            return

        if kind == "Break":
            raise _BreakSignal()

        if kind == "Block":
            blk_env = _Env(node["scope"], parent=env)
            self._exec_block(node, blk_env)
            return

        raise ValueError(f"Unsupported statement AST node: {kind}")

    def snapshot(self) -> SymbolTableSnapshot:
        rows: list[SymbolTableRow] = []
        for raw in self.rows_order:
            dfa_raw = raw.get("DFA States", "")
            dfa_list = (
                [s.strip() for s in dfa_raw.split(",") if s.strip()]
                if isinstance(dfa_raw, str)
                else list(dfa_raw)
            )
            rows.append(
                SymbolTableRow(
                    symbol=raw["Symbol"],
                    first_seen=raw["First Seen"],
                    phase_status=PHASE_STATUS_EXECUTION,
                    dfa_states=dfa_list,
                    scope=raw["Scope"],
                    data_type=raw["Data Type"],
                    value=raw["Value"],
                )
            )
        return SymbolTableSnapshot(
            phase=6,
            phase_name="Execution",
            rows=rows,
        )


def interpret_ast(
    annotated_ast: dict[str, Any],
    source: str,
    semantic_symbol_table: dict[str, Any] | None = None,
    *, trace=None,
) -> dict[str, Any]:
    """Execute an annotated PunjabiLang AST and return JSON-serialisable output."""
    interp = _Interpreter(source, semantic_symbol_table)
    interp.trace = trace
    errors: list[CompilerError] = []

    global_env = _Env("global")
    try:
        for stmt in annotated_ast["statements"]:
            interp._exec_stmt(stmt, global_env)
    except _RuntimeTrap as trap:
        errors.append(trap.error)

    return {
        "phase": 6,
        "name": "Execution",
        "status": "failed" if errors else "passed",
        "output": interp.output,
        "loop_iterations": interp.loop_iterations,
        "errors": [err.to_dict() for err in errors],
        "warnings": [],
        "symbol_table": interp.snapshot().to_dict(),
    }
