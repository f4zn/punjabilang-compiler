"""Syntax-directed static semantic analyzer with lexical scope stack.

Algorithm: Tree-walking semantic analysis with nested symbol-table scopes,
error-sentinel type propagation, Levenshtein undeclared-name suggestions,
and grouped rule-category checklists (Aho, Lam, Sethi, Ullman — Dragon Book,
2nd ed., Sections 6.3 & 6.5).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from core.errors import CompilerError, make_diagnostic, suggest_closest_name
from core.symbol_table import (
    PHASE_STATUS_SEMANTIC,
    SymbolTableRow,
    SymbolTableSnapshot,
)
from semantic.types import (
    ASHARI,
    ERROR_TYPE,
    FAISLA,
    GINTI,
    LAFZ,
    binary_result_type,
    is_assignable,
    unary_result_type,
)

CHECK_CATEGORIES: tuple[str, ...] = (
    "Declarations & Scoping",
    "Type Checking",
    "Control Flow",
    "Division / Modulo Safety",
    "Unused Variables",
)


@dataclass
class _SymbolEntry:
    name: str
    scope_name: str
    data_type: str
    line: int
    column: int
    lr_states: list[str]
    is_declared: bool
    used: bool = False


class _Scope:
    def __init__(self, name: str, parent: _Scope | None = None) -> None:
        self.name = name
        self.parent = parent
        self.symbols: dict[str, _SymbolEntry] = {}
        self.child_counts: dict[str, int] = {}

    def next_child_name(self, kind: str) -> str:
        count = self.child_counts.get(kind, 0) + 1
        self.child_counts[kind] = count
        return f"{self.name}/{kind}#{count}"

    def lookup(self, name: str) -> _SymbolEntry | None:
        cur: _Scope | None = self
        while cur is not None:
            if name in cur.symbols:
                return cur.symbols[name]
            cur = cur.parent
        return None

    def visible_declared_names(self) -> set[str]:
        names: set[str] = set()
        cur: _Scope | None = self
        while cur is not None:
            for name, entry in cur.symbols.items():
                if entry.is_declared:
                    names.add(name)
            cur = cur.parent
        return names


@dataclass
class _SemanticState:
    source: str
    lr_states_by_name: dict[str, list[str]]
    errors: list[CompilerError] = field(default_factory=list)
    warnings: list[CompilerError] = field(default_factory=list)
    all_entries: list[_SymbolEntry] = field(default_factory=list)
    undeclared_seen: set[tuple[str, str]] = field(default_factory=set)
    checks_by_category: dict[str, list[dict[str, Any]]] = field(
        default_factory=lambda: {cat: [] for cat in CHECK_CATEGORIES}
    )
    loop_depth: int = 0

    def record_check(
        self,
        category: str,
        line: int,
        column: int,
        rule: str,
        message: str,
        result: str,
    ) -> None:
        self.checks_by_category[category].append(
            {
                "line": line,
                "column": column,
                "rule": rule,
                "message": message,
                "result": result,  # "pass" | "fail" | "warning"
            }
        )

    def add_error(
        self,
        category: str,
        rule: str,
        line: int,
        column: int,
        message: str,
        *,
        suggestion: str | None = None,
    ) -> None:
        self.errors.append(
            make_diagnostic(
                "Semantic",
                line,
                column,
                message,
                self.source,
                suggestion=suggestion,
            )
        )
        self.record_check(category, line, column, rule, message, "fail")

    def add_warning(
        self,
        category: str,
        rule: str,
        line: int,
        column: int,
        message: str,
    ) -> None:
        self.warnings.append(
            make_diagnostic(
                "Semantic",
                line,
                column,
                message,
                self.source,
                severity="warning",
            )
        )
        self.record_check(category, line, column, rule, message, "warning")

    def record_undeclared(self, name: str, scope: _Scope, line: int, col: int) -> None:
        key = (name, scope.name)
        if key not in self.undeclared_seen:
            self.undeclared_seen.add(key)
            self.all_entries.append(
                _SymbolEntry(
                    name=name,
                    scope_name=scope.name,
                    data_type="Undeclared",
                    line=line,
                    column=col,
                    lr_states=list(self.lr_states_by_name.get(name, [])),
                    is_declared=False,
                    used=False,
                )
            )


def _is_literal_zero(expr: dict[str, Any]) -> bool:
    """Detect static literal zero: 0, 0.0, -0, (0) (parens already stripped)."""
    kind = expr["kind"]
    if kind == "UnaryOp" and expr["operator"] == "-":
        return _is_literal_zero(expr["operand"])
    if kind == "Literal":
        val = expr["value"]
        return isinstance(val, (int, float)) and not isinstance(val, bool) and val == 0
    return False


def _extract_lr_states_map(syntax_symbol_table: dict[str, Any] | None) -> dict[str, list[str]]:
    if not syntax_symbol_table:
        return {}
    mapping: dict[str, list[str]] = {}
    for row in syntax_symbol_table.get("rows", []):
        raw = row.get("DFA States", "")
        if isinstance(raw, str) and raw.strip():
            mapping[row["Symbol"]] = [part.strip() for part in raw.split(",") if part.strip()]
        else:
            mapping[row["Symbol"]] = []
    return mapping


def _analyze_expr(
    node: dict[str, Any],
    scope: _Scope,
    st: _SemanticState,
) -> str:
    kind = node["kind"]

    if kind == "Literal":
        val = node["value"]
        if isinstance(val, bool):
            dtype = FAISLA
        elif isinstance(val, int):
            dtype = GINTI
        elif isinstance(val, float):
            dtype = ASHARI
        else:
            dtype = LAFZ
        node["data_type"] = dtype
        return dtype

    if kind == "Identifier":
        name = node["name"]
        entry = scope.lookup(name)
        if entry is None:
            suggestion = suggest_closest_name(
                name,
                scope.visible_declared_names(),
                max_distance=2,
            )
            msg = f"Undeclared variable '{name}'."
            if suggestion:
                msg += f" Did you mean '{suggestion}'?"
            st.add_error(
                "Declarations & Scoping",
                "declared_before_use",
                node["line"],
                node["column"],
                msg,
                suggestion=suggestion,
            )
            st.record_undeclared(name, scope, node["line"], node["column"])
            node["data_type"] = ERROR_TYPE
            return ERROR_TYPE

        entry.used = True
        node["data_type"] = entry.data_type
        node["scope"] = entry.scope_name
        st.record_check(
            "Declarations & Scoping",
            node["line"],
            node["column"],
            "declared_before_use",
            f"'{name}' resolves to scope '{entry.scope_name}' ({entry.data_type}).",
            "pass",
        )
        return entry.data_type

    if kind == "UnaryOp":
        op = node["operator"]
        operand_type = _analyze_expr(node["operand"], scope, st)
        result_type, err = unary_result_type(op, operand_type)
        if err:
            st.add_error(
                "Type Checking",
                "unary_operator",
                node["line"],
                node["column"],
                err,
            )
        elif operand_type != ERROR_TYPE:
            st.record_check(
                "Type Checking",
                node["line"],
                node["column"],
                "unary_operator",
                f"Unary '{op}' on '{operand_type}' yields '{result_type}'.",
                "pass",
            )
        node["data_type"] = result_type
        return result_type

    if kind == "BinaryOp":
        op = node["operator"]
        left_type = _analyze_expr(node["left"], scope, st)
        right_type = _analyze_expr(node["right"], scope, st)

        if op in ("/", "%"):
            if _is_literal_zero(node["right"]):
                op_word = "Division" if op == "/" else "Modulo"
                st.add_error(
                    "Division / Modulo Safety",
                    "no_literal_zero",
                    node["line"],
                    node["column"],
                    f"{op_word} by literal zero.",
                )
            else:
                st.record_check(
                    "Division / Modulo Safety",
                    node["line"],
                    node["column"],
                    "no_literal_zero",
                    f"Operator '{op}' divisor is not a literal zero.",
                    "pass",
                )

        result_type, err = binary_result_type(op, left_type, right_type)
        if err:
            st.add_error(
                "Type Checking",
                "binary_operator",
                node["line"],
                node["column"],
                err,
            )
        elif left_type != ERROR_TYPE and right_type != ERROR_TYPE:
            st.record_check(
                "Type Checking",
                node["line"],
                node["column"],
                "binary_operator",
                f"'{left_type} {op} {right_type}' yields '{result_type}'.",
                "pass",
            )
        node["data_type"] = result_type
        return result_type

    raise ValueError(f"Unsupported expression AST node: {kind}")


def _analyze_block(
    node: dict[str, Any],
    scope: _Scope,
    st: _SemanticState,
) -> None:
    node["scope"] = scope.name
    for stmt in node["statements"]:
        _analyze_stmt(stmt, scope, st)
    node["data_type"] = "void"


def _analyze_if(
    node: dict[str, Any],
    parent_scope: _Scope,
    st: _SemanticState,
) -> None:
    cond_type = _analyze_expr(node["condition"], parent_scope, st)
    if cond_type != ERROR_TYPE and cond_type != FAISLA:
        st.add_error(
            "Type Checking",
            "condition_type",
            node["condition"]["line"],
            node["condition"]["column"],
            f"'vekh' condition must be 'faisla', got '{cond_type}'.",
        )
    elif cond_type == FAISLA:
        st.record_check(
            "Type Checking",
            node["condition"]["line"],
            node["condition"]["column"],
            "condition_type",
            "'vekh' condition has type 'faisla'.",
            "pass",
        )

    then_scope = _Scope(parent_scope.next_child_name("vekh"), parent=parent_scope)
    _analyze_block(node["then_block"], then_scope, st)

    else_branch = node.get("else_branch")
    if else_branch is not None:
        if else_branch["kind"] == "If":
            _analyze_if(else_branch, parent_scope, st)
        else:
            else_scope = _Scope(
                parent_scope.next_child_name("warna"),
                parent=parent_scope,
            )
            _analyze_block(else_branch, else_scope, st)

    node["data_type"] = "void"


def _analyze_stmt(
    node: dict[str, Any],
    scope: _Scope,
    st: _SemanticState,
) -> None:
    kind = node["kind"]

    if kind == "Decl":
        name = node["name"]
        declared_type = node["declared_type"]
        id_line = node.get("name_line", node["line"])
        id_col = node.get("name_column", node["column"])

        # Evaluate initializer BEFORE declaring name so it is not visible in its own RHS.
        init_type = _analyze_expr(node["initializer"], scope, st)

        if name in scope.symbols:
            st.add_error(
                "Declarations & Scoping",
                "no_duplicate_declaration",
                id_line,
                id_col,
                f"Duplicate declaration of '{name}' in scope '{scope.name}'.",
            )
        else:
            entry = _SymbolEntry(
                name=name,
                scope_name=scope.name,
                data_type=declared_type,
                line=id_line,
                column=id_col,
                lr_states=list(st.lr_states_by_name.get(name, [])),
                is_declared=True,
                used=False,
            )
            scope.symbols[name] = entry
            st.all_entries.append(entry)
            st.record_check(
                "Declarations & Scoping",
                id_line,
                id_col,
                "no_duplicate_declaration",
                f"Declared '{name}' ({declared_type}) in scope '{scope.name}'.",
                "pass",
            )

        if not is_assignable(declared_type, init_type):
            st.add_error(
                "Type Checking",
                "declaration_type",
                node["initializer"]["line"],
                node["initializer"]["column"],
                f"Cannot initialize '{declared_type}' variable '{name}' with '{init_type}'.",
            )
        elif init_type != ERROR_TYPE:
            note = (
                f" (widened '{GINTI}' to '{ASHARI}')"
                if declared_type == ASHARI and init_type == GINTI
                else ""
            )
            st.record_check(
                "Type Checking",
                id_line,
                id_col,
                "declaration_type",
                f"Initializer for '{name}' matches '{declared_type}'{note}.",
                "pass",
            )

        node["data_type"] = declared_type
        node["scope"] = scope.name
        return

    if kind == "Assign":
        name = node["name"]
        id_line = node.get("name_line", node["line"])
        id_col = node.get("name_column", node["column"])
        val_type = _analyze_expr(node["value"], scope, st)
        entry = scope.lookup(name)
        if entry is None:
            suggestion = suggest_closest_name(
                name,
                scope.visible_declared_names(),
                max_distance=2,
            )
            msg = f"Cannot assign to undeclared variable '{name}'."
            if suggestion:
                msg += f" Did you mean '{suggestion}'?"
            st.add_error(
                "Declarations & Scoping",
                "declared_before_use",
                id_line,
                id_col,
                msg,
                suggestion=suggestion,
            )
            st.record_undeclared(name, scope, id_line, id_col)
            node["data_type"] = ERROR_TYPE
            return

        st.record_check(
            "Declarations & Scoping",
            id_line,
            id_col,
            "declared_before_use",
            f"Target '{name}' resolves to scope '{entry.scope_name}' ({entry.data_type}).",
            "pass",
        )

        if not is_assignable(entry.data_type, val_type):
            st.add_error(
                "Type Checking",
                "assignment_type",
                node["value"]["line"],
                node["value"]["column"],
                f"Cannot assign '{val_type}' to '{entry.data_type}' variable '{name}'.",
            )
            node["data_type"] = ERROR_TYPE
        else:
            if val_type != ERROR_TYPE:
                st.record_check(
                    "Type Checking",
                    id_line,
                    id_col,
                    "assignment_type",
                    f"Assignment to '{name}' ({entry.data_type}) is type-safe.",
                    "pass",
                )
            node["data_type"] = entry.data_type
        node["scope"] = entry.scope_name
        return

    if kind == "Print":
        expr_type = _analyze_expr(node["expression"], scope, st)
        node["data_type"] = expr_type
        return

    if kind == "If":
        _analyze_if(node, scope, st)
        return

    if kind == "Loop":
        cond_type = _analyze_expr(node["condition"], scope, st)
        if cond_type != ERROR_TYPE and cond_type != FAISLA:
            st.add_error(
                "Type Checking",
                "condition_type",
                node["condition"]["line"],
                node["condition"]["column"],
                f"'dohra' condition must be 'faisla', got '{cond_type}'.",
            )
        elif cond_type == FAISLA:
            st.record_check(
                "Type Checking",
                node["condition"]["line"],
                node["condition"]["column"],
                "condition_type",
                "'dohra' condition has type 'faisla'.",
                "pass",
            )
        loop_scope = _Scope(scope.next_child_name("dohra"), parent=scope)
        st.loop_depth += 1
        _analyze_block(node["body"], loop_scope, st)
        st.loop_depth -= 1
        node["data_type"] = "void"
        return

    if kind == "Break":
        if st.loop_depth <= 0:
            st.add_error(
                "Control Flow",
                "break_inside_loop",
                node["line"],
                node["column"],
                "'ruk;' is only allowed inside a 'dohra' loop.",
            )
        else:
            st.record_check(
                "Control Flow",
                node["line"],
                node["column"],
                "break_inside_loop",
                "'ruk;' is inside a 'dohra' loop.",
                "pass",
            )
        node["data_type"] = "void"
        return

    if kind == "Block":
        blk_scope = _Scope(scope.next_child_name("block"), parent=scope)
        _analyze_block(node, blk_scope, st)
        return

    raise ValueError(f"Unsupported statement AST node: {kind}")


def _build_checklist(st: _SemanticState) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    for cat in CHECK_CATEGORIES:
        checks = st.checks_by_category[cat]
        passed = sum(1 for c in checks if c["result"] == "pass")
        failed = sum(1 for c in checks if c["result"] == "fail")
        warned = sum(1 for c in checks if c["result"] == "warning")
        if len(checks) == 0:
            group_status = "not_needed"
        elif failed > 0:
            group_status = "fail"
        elif warned > 0:
            group_status = "warning"
        else:
            group_status = "pass"
        groups.append(
            {
                "category": cat,
                "status": group_status,
                "passed": passed,
                "failed": failed,
                "warnings": warned,
                "total": len(checks),
                "checks": checks,
            }
        )
    return groups


def _build_semantic_symbol_table(st: _SemanticState) -> SymbolTableSnapshot:
    rows: list[SymbolTableRow] = []
    for entry in st.all_entries:
        rows.append(
            SymbolTableRow(
                symbol=entry.name,
                first_seen=f"Line {entry.line}, Col {entry.column}",
                phase_status=PHASE_STATUS_SEMANTIC,
                dfa_states=list(entry.lr_states),
                scope=entry.scope_name,
                data_type=entry.data_type,
                value="Unassigned",
            )
        )
    return SymbolTableSnapshot(
        phase=5,
        phase_name="Semantic",
        rows=rows,
    )


def analyze_ast(
    ast_dict: dict[str, Any],
    source: str,
    syntax_symbol_table: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run all static semantic checks, reporting all errors and warnings."""
    annotated = copy.deepcopy(ast_dict)
    st = _SemanticState(
        source=source,
        lr_states_by_name=_extract_lr_states_map(syntax_symbol_table),
    )
    global_scope = _Scope("global")
    annotated["scope"] = "global"
    for stmt in annotated["statements"]:
        _analyze_stmt(stmt, global_scope, st)
    annotated["data_type"] = "void"

    # Unused variable warnings (write-only via badal still counts as unused).
    for entry in st.all_entries:
        if not entry.is_declared:
            continue
        if not entry.used:
            st.add_warning(
                "Unused Variables",
                "unused_variable",
                entry.line,
                entry.column,
                f"Variable '{entry.name}' in scope '{entry.scope_name}' is never read.",
            )
        else:
            st.record_check(
                "Unused Variables",
                entry.line,
                entry.column,
                "unused_variable",
                f"Variable '{entry.name}' in scope '{entry.scope_name}' is read.",
                "pass",
            )

    if st.errors:
        status = "failed"
    elif st.warnings:
        status = "passed_with_warnings"
    else:
        status = "passed"

    snapshot = _build_semantic_symbol_table(st)
    return {
        "phase": 5,
        "name": "Semantic",
        "status": status,
        "checklist": _build_checklist(st),
        "annotated_ast": annotated,
        "errors": [err.to_dict() for err in st.errors],
        "warnings": [w.to_dict() for w in st.warnings],
        "symbol_table": snapshot.to_dict(),
    }
