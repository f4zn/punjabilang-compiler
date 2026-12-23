"""Syntax-Directed Definition (SDD) and annotated parse tree.

Algorithm: L-attributed SDD evaluated in one depth-first, left-to-right walk.
Inherited attributes are passed down before a child is visited; synthesized
attributes are computed after all children (Aho, Lam, Sethi, Ullman — Dragon
Book, 2nd ed., Sections 5.1 & 5.2).
"""

from __future__ import annotations

from typing import Any

from grammar.grammar import EPSILON, Production, build_punjabilang_grammar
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

BINARY_LEVELS: frozenset[str] = frozenset({"Expr", "And", "Eq", "Rel", "Add", "Term"})
EXPR_SYMBOLS: frozenset[str] = BINARY_LEVELS | {"Unary", "Primary"}
INHERITS_IN_LOOP: frozenset[str] = frozenset(
    {"StmtList", "Stmt", "If", "Else", "Break", "Block"}
)
LITERAL_TYPES: dict[str, str] = {
    "int": GINTI,
    "float": ASHARI,
    "string": LAFZ,
    "sach": FAISLA,
    "jhoot": FAISLA,
}

ATTRIBUTES: list[dict[str, str]] = [
    {"name": "type", "kind": "Synthesized", "meaning": "Data type of an expression"},
    {"name": "node", "kind": "Synthesized", "meaning": "AST node built for this part"},
    {"name": "list", "kind": "Synthesized", "meaning": "AST nodes of a statement list"},
    {"name": "inLoop", "kind": "Inherited", "meaning": "True inside a dohra body"},
]


def _format_rule(prod: Production) -> str:
    """Format a production, marking a repeated left-hand symbol with a subscript."""
    if not prod.rhs:
        return f"{prod.lhs} -> {EPSILON}"
    rhs = [f"{sym}₁" if sym == prod.lhs else sym for sym in prod.rhs]
    return f"{prod.lhs} -> {' '.join(rhs)}"


def _semantic_rules(lhs: str, rhs: tuple[str, ...]) -> list[str]:
    """Return the semantic rules attached to one production."""
    if lhs == "Program":
        return [
            "StmtList.inLoop = false",
            "Program.node = new Program(StmtList.list)",
        ]
    if lhs == "StmtList":
        if not rhs:
            return ["StmtList.list = [ ]"]
        return [
            "StmtList₁.inLoop = StmtList.inLoop",
            "Stmt.inLoop = StmtList.inLoop",
            "StmtList.list = StmtList₁.list + [Stmt.node]",
        ]
    if lhs == "Stmt":
        child = rhs[0]
        rules = [f"{child}.inLoop = Stmt.inLoop"] if child in INHERITS_IN_LOOP else []
        return rules + [f"Stmt.node = {child}.node"]
    if lhs == "Decl":
        return [
            "check fits(Expr.type, Type.type)",
            "declare(id.name, Type.type)",
            "Decl.node = new Decl(Type.type, id.name, Expr.node)",
        ]
    if lhs == "Type":
        return [f"Type.type = {rhs[0]}"]
    if lhs == "Assign":
        return [
            "check fits(Expr.type, lookup(id.name))",
            "Assign.node = new Assign(id.name, Expr.node)",
        ]
    if lhs == "Print":
        return ["Print.node = new Print(Expr.node)"]
    if lhs == "If":
        return [
            "Block.inLoop = If.inLoop",
            "Else.inLoop = If.inLoop",
            "check Expr.type == faisla",
            "If.node = new If(Expr.node, Block.node, Else.node)",
        ]
    if lhs == "Else":
        if not rhs:
            return ["Else.node = null"]
        child = rhs[1]
        return [f"{child}.inLoop = Else.inLoop", f"Else.node = {child}.node"]
    if lhs == "Loop":
        return [
            "Block.inLoop = true",
            "check Expr.type == faisla",
            "Loop.node = new Loop(Expr.node, Block.node)",
        ]
    if lhs == "Break":
        return ["check Break.inLoop == true", "Break.node = new Break()"]
    if lhs == "Block":
        return [
            "StmtList.inLoop = Block.inLoop",
            "openScope() before StmtList, closeScope() after it",
            "Block.node = new Block(StmtList.list)",
        ]
    if lhs in BINARY_LEVELS and len(rhs) == 3:
        op, right = rhs[1], rhs[2]
        return [
            f"{lhs}.type = result('{op}', {lhs}₁.type, {right}.type)",
            f"{lhs}.node = new BinaryOp('{op}', {lhs}₁.node, {right}.node)",
        ]
    if lhs == "Unary" and len(rhs) == 2:
        return [
            f"Unary.type = result('{rhs[0]}', Unary₁.type)",
            f"Unary.node = new UnaryOp('{rhs[0]}', Unary₁.node)",
        ]
    if lhs == "Primary" and rhs[0] == "(":
        return ["Primary.type = Expr.type", "Primary.node = Expr.node"]
    if lhs == "Primary" and rhs[0] == "id":
        return [
            "Primary.type = lookup(id.name)",
            "Primary.node = new Identifier(id.name)",
        ]
    if lhs == "Primary" and rhs[0] in LITERAL_TYPES:
        return [
            f"Primary.type = {LITERAL_TYPES[rhs[0]]}",
            f"Primary.node = new Literal({rhs[0]})",
        ]
    if lhs in EXPR_SYMBOLS and len(rhs) == 1:
        return [f"{lhs}.type = {rhs[0]}.type", f"{lhs}.node = {rhs[0]}.node"]
    raise KeyError(f"No semantic rule for {lhs} -> {' '.join(rhs)}")


def sdd_table() -> list[dict[str, Any]]:
    """Return every grammar production with its semantic rules."""
    return [
        {
            "number": prod.index + 1,
            "rule": _format_rule(prod),
            "semantic_rules": _semantic_rules(prod.lhs, prod.rhs),
        }
        for prod in build_punjabilang_grammar().productions
    ]


class _Evaluator:
    """Evaluates the SDD attributes on a parse tree."""

    def __init__(self) -> None:
        self.scopes: list[dict[str, str]] = [{}]

    def lookup(self, name: str) -> str:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return ERROR_TYPE

    def visit(self, node: dict[str, Any], in_loop: bool) -> dict[str, Any]:
        symbol = node["symbol"]
        attrs: dict[str, Any] = {}
        out: dict[str, Any] = {
            "symbol": symbol,
            "is_terminal": node["is_terminal"],
            "lexeme": node["lexeme"],
            "line": node["line"],
            "column": node["column"],
            "attributes": attrs,
            "children": [],
        }

        if node["is_terminal"]:
            if symbol == "id":
                attrs["name"] = node["lexeme"]
            elif symbol in ("int", "float", "string"):
                attrs["lexval"] = node["lexeme"]
            return out

        # Inherited attribute: known before the children are visited.
        if symbol in INHERITS_IN_LOOP:
            attrs["inLoop"] = in_loop
        if symbol == "Program":
            child_in_loop = False
        elif symbol == "Loop":
            child_in_loop = True
        else:
            child_in_loop = in_loop

        if symbol == "Block":
            self.scopes.append({})
        for child in node["children"]:
            out["children"].append(self.visit(child, child_in_loop))
        if symbol == "Block":
            self.scopes.pop()

        # Synthesized attributes: computed after the children.
        self._synthesize(symbol, out["children"], attrs)
        return out

    def _synthesize(
        self,
        symbol: str,
        kids: list[dict[str, Any]],
        attrs: dict[str, Any],
    ) -> None:
        def type_of(i: int) -> str:
            return kids[i]["attributes"].get("type", ERROR_TYPE)

        def node_of(i: int) -> Any:
            return kids[i]["attributes"].get("node")

        def set_check(passed: bool, detail: str) -> None:
            attrs["check"] = "ok" if passed else "failed"
            attrs["check_detail"] = detail

        def check_fits(source: str, target: str) -> None:
            passed = ERROR_TYPE not in (source, target) and is_assignable(target, source)
            verb = "fits" if passed else "does not fit"
            set_check(passed, f"{source} {verb} {target}")

        def check_condition(dtype: str) -> None:
            passed = dtype == FAISLA
            set_check(
                passed,
                "condition is faisla" if passed else f"condition is {dtype}, not faisla",
            )

        if symbol == "Program":
            attrs["node"] = "Program"
        elif symbol == "StmtList":
            before = kids[0]["attributes"]["list"] if kids else []
            attrs["list"] = before + [node_of(1)] if kids else []
        elif symbol == "Stmt":
            attrs["node"] = node_of(0)
        elif symbol == "Type":
            attrs["type"] = kids[0]["symbol"]
        elif symbol == "Decl":
            name, declared = kids[2]["lexeme"], type_of(1)
            check_fits(type_of(4), declared)
            self.scopes[-1].setdefault(name, declared)
            attrs["node"] = f"Decl {declared} {name}"
        elif symbol == "Assign":
            name = kids[1]["lexeme"]
            check_fits(type_of(3), self.lookup(name))
            attrs["node"] = f"Assign {name}"
        elif symbol == "Print":
            attrs["node"] = "Print"
        elif symbol in ("If", "Loop"):
            check_condition(type_of(2))
            attrs["node"] = symbol
        elif symbol == "Else":
            attrs["node"] = node_of(1) if kids else None
        elif symbol == "Break":
            passed = attrs["inLoop"]
            set_check(passed, "inside dohra" if passed else "not inside dohra")
            attrs["node"] = "Break"
        elif symbol == "Block":
            attrs["node"] = "Block"
        elif symbol in BINARY_LEVELS and len(kids) == 3:
            op = kids[1]["symbol"]
            attrs["type"] = binary_result_type(op, type_of(0), type_of(2))[0]
            attrs["node"] = op
        elif symbol == "Unary" and len(kids) == 2:
            op = kids[0]["symbol"]
            attrs["type"] = unary_result_type(op, type_of(1))[0]
            attrs["node"] = f"unary {op}"
        elif symbol == "Primary" and len(kids) == 3:
            attrs["type"], attrs["node"] = type_of(1), node_of(1)
        elif symbol == "Primary":
            leaf = kids[0]
            attrs["type"] = (
                self.lookup(leaf["lexeme"])
                if leaf["symbol"] == "id"
                else LITERAL_TYPES[leaf["symbol"]]
            )
            attrs["node"] = leaf["lexeme"]
        elif symbol in EXPR_SYMBOLS:
            attrs["type"], attrs["node"] = type_of(0), node_of(0)
        else:
            raise ValueError(f"Unexpected parse-tree symbol: {symbol}")


def annotate_parse_tree(parse_tree: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of the parse tree with SDD attributes on every node."""
    return _Evaluator().visit(parse_tree, in_loop=False)


def build_sdd(parse_tree: dict[str, Any] | None) -> dict[str, Any]:
    """Return the SDD table and, for a parsed program, its annotated parse tree."""
    return {
        "kind": "L-attributed",
        "attributes": ATTRIBUTES,
        "rules": sdd_table(),
        "annotated_parse_tree": annotate_parse_tree(parse_tree) if parse_tree else None,
    }