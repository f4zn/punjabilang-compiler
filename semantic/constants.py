"""Forward constant propagation on a typed AST with conservative control-flow joins."""

import operator
from math import isfinite

from core.symbol_table import format_value
from semantic.types import is_assignable

UNKNOWN = None
BINARY = {
    "+": operator.add, "-": operator.sub, "*": operator.mul,
    "/": operator.truediv, "%": operator.mod, "==": operator.eq, "!=": operator.ne,
    "<": operator.lt, ">": operator.gt, "<=": operator.le, ">=": operator.ge,
    "&&": operator.and_, "||": operator.or_,
}


def display(value, dtype):
    if dtype in ("error", "Undeclared"):
        return "Unassigned"
    return "Runtime-dependent" if value is UNKNOWN else format_value(value, dtype)


def variable(node):
    return node.get("scope"), node["name"]


def writes(node):
    """Find possible assignments without conflating shadowed variables."""
    if isinstance(node, dict):
        if node.get("kind") == "Assign":
            yield variable(node)
        for child in node.values():
            yield from writes(child)
    elif isinstance(node, list):
        for child in node:
            yield from writes(child)


def propagate(ast, rows):
    values = {}

    def expression(node, env):
        kind = node["kind"]
        dtype = node["data_type"]
        value = UNKNOWN
        if kind == "Literal":
            value = node["value"]
        elif kind == "Identifier":
            value = env.get(variable(node))
        elif kind == "UnaryOp":
            operand = expression(node["operand"], env)
            if operand is not UNKNOWN and dtype != "error":
                value = -operand if node["operator"] == "-" else not operand
        else:
            left = expression(node["left"], env)
            right = expression(node["right"], env)
            op = node["operator"]
            if (op == "&&" and left is False) or (op == "||" and left is True):
                value = left
            elif left is not UNKNOWN and right is not UNKNOWN and dtype != "error":
                try:
                    value = BINARY[op](left, right)
                except ArithmeticError:
                    # A variable divisor of zero is a runtime issue.
                    value = UNKNOWN
        if dtype == "error" or (isinstance(value, float) and not isfinite(value)):
            value = UNKNOWN
        # Bound repeated constant concatenation and squaring.
        if isinstance(value, str) and len(value) > 65536:
            value = UNKNOWN
        if isinstance(value, int) and value.bit_length() > 4096:
            value = UNKNOWN
        values[node["line"], node["column"]] = display(value, dtype)
        return value

    def statement(node, env):
        kind = node["kind"]
        if kind in ("Program", "Block"):
            for child in node["statements"]:
                statement(child, env)
        elif kind in ("Decl", "Assign"):
            rhs = node["initializer"] if kind == "Decl" else node["value"]
            value = expression(rhs, env)
            dtype = node["data_type"]
            if not is_assignable(dtype, rhs["data_type"]):
                value = UNKNOWN
            if dtype == "ashari" and value is not UNKNOWN:
                try:
                    value = float(value)
                except OverflowError:
                    value = UNKNOWN
            env[variable(node)] = value
            values[node["name_line"], node["name_column"]] = display(value, dtype)
        elif kind == "Print":
            expression(node["expression"], env)
        elif kind == "If":
            condition = expression(node["condition"], env)
            yes, no = env.copy(), env.copy()
            statement(node["then_block"], yes)
            if node.get("else_branch"):
                statement(node["else_branch"], no)
            if condition is UNKNOWN:
                for key in yes.keys() | no.keys():
                    env[key] = yes.get(key) if yes.get(key) == no.get(key) else UNKNOWN
            else:
                env.update(yes if condition else no)
        elif kind == "Loop":
            # Do not execute the loop. Its writes may affect every later iteration.
            skip = expression(node["condition"], env) is False
            body = env.copy()
            if not skip:
                for key in writes(node["body"]):
                    body[key] = env[key] = UNKNOWN
                expression(node["condition"], body)
            statement(node["body"], body)

    environment = {}
    statement(ast, environment)
    for row in rows:
        key = row["Scope"], row["Symbol"]
        row["Value"] = display(environment[key], row["Data Type"]) if key in environment else "Unassigned"
    return values
