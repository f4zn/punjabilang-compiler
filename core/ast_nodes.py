"""Parse-tree and typed Abstract Syntax Tree (AST) node definitions.

Algorithm: Concrete syntax tree vs. abstract syntax tree representation
(Aho, Lam, Sethi, Ullman — Dragon Book, 2nd ed., Section 2.5 & Section 5.3).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ParseTreeNode:
    """A node in the full concrete parse tree emitted by the LR parser."""

    symbol: str
    children: list[ParseTreeNode] = field(default_factory=list)
    lexeme: str | None = None
    line: int | None = None
    column: int | None = None
    is_terminal: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dictionary representation."""
        return {
            "symbol": self.symbol,
            "is_terminal": self.is_terminal,
            "lexeme": self.lexeme,
            "line": self.line,
            "column": self.column,
            "children": [child.to_dict() for child in self.children],
        }


@dataclass
class ASTNode:
    """Base class for compact AST nodes annotated with static data_type."""

    line: int
    column: int
    data_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dictionary representation."""
        raise NotImplementedError


@dataclass
class ExprNode(ASTNode):
    """Base class for expression AST nodes."""


@dataclass
class StmtNode(ASTNode):
    """Base class for statement AST nodes."""


@dataclass
class BlockNode(StmtNode):
    """Block statement: { StmtList }."""

    statements: list[StmtNode] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "Block",
            "line": self.line,
            "column": self.column,
            "data_type": self.data_type,
            "statements": [stmt.to_dict() for stmt in self.statements],
        }


@dataclass
class ProgramNode(ASTNode):
    """Root node: shuru StmtList mukao."""

    statements: list[StmtNode] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "Program",
            "line": self.line,
            "column": self.column,
            "data_type": self.data_type,
            "statements": [stmt.to_dict() for stmt in self.statements],
        }


@dataclass
class DeclNode(StmtNode):
    """Variable declaration: rakh Type id = Expr ;."""

    declared_type: str = ""
    name: str = ""
    initializer: ExprNode | None = None
    name_line: int = 0
    name_column: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "Decl",
            "declared_type": self.declared_type,
            "name": self.name,
            "line": self.line,
            "column": self.column,
            "name_line": self.name_line or self.line,
            "name_column": self.name_column or self.column,
            "data_type": self.data_type,
            "initializer": self.initializer.to_dict() if self.initializer else None,
        }


@dataclass
class AssignNode(StmtNode):
    """Variable reassignment: badal id = Expr ;."""

    name: str = ""
    value: ExprNode | None = None
    name_line: int = 0
    name_column: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "Assign",
            "name": self.name,
            "line": self.line,
            "column": self.column,
            "name_line": self.name_line or self.line,
            "name_column": self.name_column or self.column,
            "data_type": self.data_type,
            "value": self.value.to_dict() if self.value else None,
        }


@dataclass
class PrintNode(StmtNode):
    """Print statement: dass Expr ;."""

    expression: ExprNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "Print",
            "line": self.line,
            "column": self.column,
            "data_type": self.data_type,
            "expression": self.expression.to_dict() if self.expression else None,
        }


@dataclass
class IfNode(StmtNode):
    """Conditional statement: vekh ( Expr ) Block Else."""

    condition: ExprNode | None = None
    then_block: BlockNode | None = None
    else_branch: BlockNode | IfNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "If",
            "line": self.line,
            "column": self.column,
            "data_type": self.data_type,
            "condition": self.condition.to_dict() if self.condition else None,
            "then_block": self.then_block.to_dict() if self.then_block else None,
            "else_branch": self.else_branch.to_dict() if self.else_branch else None,
        }


@dataclass
class LoopNode(StmtNode):
    """While-style loop statement: dohra ( Expr ) Block."""

    condition: ExprNode | None = None
    body: BlockNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "Loop",
            "line": self.line,
            "column": self.column,
            "data_type": self.data_type,
            "condition": self.condition.to_dict() if self.condition else None,
            "body": self.body.to_dict() if self.body else None,
        }


@dataclass
class BreakNode(StmtNode):
    """Loop break statement: ruk ;."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "Break",
            "line": self.line,
            "column": self.column,
            "data_type": self.data_type,
        }


@dataclass
class BinaryOpNode(ExprNode):
    """Binary operator expression."""

    operator: str = ""
    left: ExprNode | None = None
    right: ExprNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "BinaryOp",
            "operator": self.operator,
            "line": self.line,
            "column": self.column,
            "data_type": self.data_type,
            "left": self.left.to_dict() if self.left else None,
            "right": self.right.to_dict() if self.right else None,
        }


@dataclass
class UnaryOpNode(ExprNode):
    """Unary operator expression (- or !)."""

    operator: str = ""
    operand: ExprNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "UnaryOp",
            "operator": self.operator,
            "line": self.line,
            "column": self.column,
            "data_type": self.data_type,
            "operand": self.operand.to_dict() if self.operand else None,
        }


@dataclass
class IdentifierNode(ExprNode):
    """Identifier reference expression."""

    name: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "Identifier",
            "name": self.name,
            "line": self.line,
            "column": self.column,
            "data_type": self.data_type,
        }


@dataclass
class LiteralNode(ExprNode):
    """Literal expression (int, float, string, sach, jhoot)."""

    value: str | int | float | bool = 0
    raw_lexeme: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "Literal",
            "value": self.value,
            "raw_lexeme": self.raw_lexeme,
            "line": self.line,
            "column": self.column,
            "data_type": self.data_type,
        }
