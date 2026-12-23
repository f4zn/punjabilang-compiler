"""Static type system, widening rules, and operator result typing.

Algorithm: Type lattice and coercion/widening rules (Aho, Lam, Sethi, Ullman —
Dragon Book, 2nd ed., Section 6.5).
"""

from __future__ import annotations

GINTI: str = "ginti"
ASHARI: str = "ashari"
LAFZ: str = "lafz"
FAISLA: str = "faisla"
ERROR_TYPE: str = "error"

VALID_TYPES: frozenset[str] = frozenset({GINTI, ASHARI, LAFZ, FAISLA})
NUMERIC_TYPES: frozenset[str] = frozenset({GINTI, ASHARI})


def is_numeric(dtype: str) -> bool:
    """Return True if dtype is ginti or ashari."""
    return dtype in NUMERIC_TYPES


def is_assignable(target: str, source: str) -> bool:
    """Check whether source may be assigned to target (ginti widens to ashari)."""
    if ERROR_TYPE in (target, source):
        return True
    if target == source:
        return True
    if target == ASHARI and source == GINTI:
        return True
    return False


def binary_result_type(op: str, left: str, right: str) -> tuple[str, str | None]:
    """Return (result_type, error_message) for a binary operator."""
    if ERROR_TYPE in (left, right):
        return ERROR_TYPE, None

    if op == "+":
        if left == LAFZ and right == LAFZ:
            return LAFZ, None
        if is_numeric(left) and is_numeric(right):
            return (ASHARI if ASHARI in (left, right) else GINTI), None
        return (
            ERROR_TYPE,
            f"Operator '+' requires two numbers or two 'lafz' strings, got '{left}' and '{right}'.",
        )

    if op in ("-", "*"):
        if is_numeric(left) and is_numeric(right):
            return (ASHARI if ASHARI in (left, right) else GINTI), None
        return (
            ERROR_TYPE,
            f"Operator '{op}' requires numeric operands, got '{left}' and '{right}'.",
        )

    if op == "/":
        if is_numeric(left) and is_numeric(right):
            return ASHARI, None
        return (
            ERROR_TYPE,
            f"Operator '/' requires numeric operands, got '{left}' and '{right}'.",
        )

    if op == "%":
        if left == GINTI and right == GINTI:
            return GINTI, None
        return (
            ERROR_TYPE,
            f"Operator '%' requires two 'ginti' operands, got '{left}' and '{right}'.",
        )

    if op in ("<", ">", "<=", ">="):
        if is_numeric(left) and is_numeric(right):
            return FAISLA, None
        return (
            ERROR_TYPE,
            f"Operator '{op}' requires numeric operands, got '{left}' and '{right}'.",
        )

    if op in ("==", "!="):
        if left == right or (is_numeric(left) and is_numeric(right)):
            return FAISLA, None
        return (
            ERROR_TYPE,
            f"Operator '{op}' requires equal or numeric types, got '{left}' and '{right}'.",
        )

    if op in ("&&", "||"):
        if left == FAISLA and right == FAISLA:
            return FAISLA, None
        return (
            ERROR_TYPE,
            f"Operator '{op}' requires two 'faisla' operands, got '{left}' and '{right}'.",
        )

    return ERROR_TYPE, f"Unknown binary operator '{op}'."


def unary_result_type(op: str, operand: str) -> tuple[str, str | None]:
    """Return (result_type, error_message) for a unary operator."""
    if operand == ERROR_TYPE:
        return ERROR_TYPE, None

    if op == "-":
        if is_numeric(operand):
            return operand, None
        return (
            ERROR_TYPE,
            f"Unary '-' requires 'ginti' or 'ashari', got '{operand}'.",
        )

    if op == "!":
        if operand == FAISLA:
            return FAISLA, None
        return (
            ERROR_TYPE,
            f"Unary '!' requires 'faisla', got '{operand}'.",
        )

    return ERROR_TYPE, f"Unknown unary operator '{op}'."
