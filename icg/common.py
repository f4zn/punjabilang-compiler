"""Shared helpers: unique variable names and int-to-float widening.

Algorithm: Scope-resolved renaming and type conversion during translation
(Aho, Lam, Sethi, Ullman — Dragon Book, 2nd ed., Sections 6.4 & 6.5.2).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from semantic.types import ASHARI, GINTI


def walk(value: Any) -> Iterator[dict[str, Any]]:
    """Yield every AST node in source order."""
    if isinstance(value, dict):
        if "kind" in value:
            yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for item in value:
            yield from walk(item)


def build_names(ast: dict[str, Any]) -> dict[tuple[str, str], str]:
    """Give each variable a unique name; a shadowing 'kul' becomes 'kul@2'."""
    names: dict[tuple[str, str], str] = {}
    counts: dict[str, int] = {}
    for node in walk(ast):
        if node["kind"] != "Decl":
            continue
        key = (node["scope"], node["name"])
        if key in names:
            continue
        counts[node["name"]] = counts.get(node["name"], 0) + 1
        number = counts[node["name"]]
        names[key] = node["name"] if number == 1 else f"{node['name']}@{number}"
    return names


def temp_prefix(names: dict[tuple[str, str], str]) -> str:
    """Return 't', or a longer prefix if the user already has names like 't1'."""
    prefix = "t"
    while any(
        name.startswith(prefix) and name[len(prefix):].isdigit()
        for name in names.values()
    ):
        prefix += "t"
    return prefix


def operand_target(node: dict[str, Any]) -> str | None:
    """Return the type both operands must be widened to, or None."""
    op = node["operator"]
    if op == "/":
        return ASHARI
    if op in ("&&", "||", "%"):
        return None
    types = (node["left"]["data_type"], node["right"]["data_type"])
    return ASHARI if ASHARI in types else None


def needs_widening(source: str, target: str | None) -> bool:
    """Return True when a ginti value must become an ashari."""
    return source == GINTI and target == ASHARI