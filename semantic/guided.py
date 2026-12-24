"""Syntax-directed translation with inherited loop context and synthesized types and values."""

from copy import deepcopy

from core.ast_nodes import ParseTreeNode
from parser.engine import build_ast_from_parse_tree
from runtime.interpreter import interpret_ast
from semantic.analyzer import analyze_ast
from semantic.sdd import _semantic_rules

EXPRESSIONS = set("EOAQRSTUF")


def _lower_copy(node):
    """Undo LL factoring and fold repetition tails left for the common AST builder."""
    symbol = node["symbol"]
    children = node["children"]
    if symbol == "Else" and children and children[-1]["symbol"] == "ElseTail":
        children = children[:1] + children[-1]["children"]
    tail = None
    if children and children[-1]["symbol"] == symbol + "'":
        tail = children[-1]
        children = children[:-1]
    root = ParseTreeNode(symbol, [_lower_copy(c) for c in children], node["lexeme"],
                         node["line"], node["column"], node["is_terminal"])
    while tail and tail["children"]:
        *suffix, tail = tail["children"]
        root = ParseTreeNode(symbol, [root] + [_lower_copy(c) for c in suffix])
    return root


def _rules(lhs, rhs):
    if lhs == "P":
        return "StmtList.inLoop = false · P.node = Program(StmtList.list)"
    if lhs == "StmtList" and rhs == ("StmtList'",):
        return "StmtList'.inLoop = StmtList.inLoop · StmtList.list = StmtList'.list"
    if lhs == "StmtList'":
        return ("Stmt.inLoop = next.inLoop = inLoop · list = [Stmt.node] + next.list"
                if rhs else "list = []")
    if lhs == "ElseTail":
        return f"{rhs[0]}.inLoop = inLoop · node = {rhs[0]}.node"
    if lhs.rstrip("'") in EXPRESSIONS:
        if lhs.endswith("'"):
            return (f"next.in = apply({rhs[0]}, in, {rhs[1]}) · result = next.result"
                    if rhs else "result = in")
        if rhs[-1] == lhs + "'":
            return f"{lhs}'.in = {rhs[0]} · {lhs}.result = {lhs}'.result"
        if len(rhs) == 3 and rhs[0] != "(":
            return f"{lhs}.result = apply({rhs[1]}, left, right)"
        if len(rhs) == 2:
            return f"{lhs}.result = apply({rhs[0]}, {rhs[1]})"
        source = rhs[1] if len(rhs) == 3 else rhs[0]
        if source == "id":
            source = "lookup(id.name)"
        return f"{lhs}.result = {source}"
    rules = " · ".join(_semantic_rules(lhs, rhs)).replace("Expr.", "E.")
    if lhs in ("Decl", "Assign"):
        rules += " · id.value = convert(E.value, id.type)"
    return rules


def _index_types(node, types):
    if isinstance(node, list):
        for child in node:
            _index_types(child, types)
    elif isinstance(node, dict):
        if "data_type" in node and "line" in node:
            key = node.get("name_line", node["line"]), node.get("name_column", node["column"])
            types[key] = node["data_type"]
        for child in node.values():
            _index_types(child, types)


def _annotate(node, types, values, rules, in_loop=False, inherited=None):
    symbol = node["symbol"]
    kids = node["children"]
    attrs = node["attributes"] = {}
    if node["is_terminal"]:
        pos = node["line"], node["column"]
        if pos in types and types[pos] != "void":
            attrs["type"] = types[pos]
        if pos in values:
            attrs["value"] = values[pos]
        return attrs

    rhs = tuple(c["symbol"] for c in kids)
    production = symbol + " → " + (" ".join(rhs) or "ε")
    if production not in rules:
        rules[production] = _rules(symbol, rhs)
    if symbol.rstrip("'") not in EXPRESSIONS:
        if symbol != "Type":
            attrs["inLoop"] = in_loop
        for c in kids:
            _annotate(c, types, values, rules, in_loop or symbol == "Loop")
        if symbol == "Type":
            attrs["type"] = rhs[0]
        elif symbol in ("Decl", "Assign", "Print"):
            attrs.update(kids[2 if symbol == "Decl" else 1]["attributes"])
        return attrs

    # A predictive tail inherits the accumulated left operand and synthesizes
    # the result of the remaining operators. Keep the original tree intact.
    if not kids:
        attrs.update(inherited or {})
        return attrs
    if inherited is not None:
        if "value" in inherited:
            attrs["inValue"] = inherited["value"]
        if "type" in inherited:
            attrs["inType"] = inherited["type"]
    tail = rhs[-1].endswith("'")
    operands = kids[:-1] if tail else kids
    parts = [_annotate(c, types, values, rules, in_loop) for c in operands]
    result = parts[1] if len(parts) == 3 else parts[0]
    if tail:
        result = _annotate(kids[-1], types, values, rules, in_loop, result)
    attrs.update({k: result[k] for k in ("type", "value") if k in result})
    return attrs


def analyze_selected(source, name, run):
    tree = deepcopy(run["parse_tree"])
    ast = build_ast_from_parse_tree(_lower_copy(tree)).to_dict()
    result = analyze_ast(ast, source, run.get("symbol_table"))
    types, values, rules = {}, {}, {}
    _index_types(result["annotated_ast"], types)
    note = "Values show the last evaluation of each expression. Unreached statements have no value."
    if result["errors"]:
        note = "Fix the semantic errors to calculate values."
    else:
        try:
            preview = interpret_ast(result["annotated_ast"], source, result["symbol_table"], trace=values)
            if preview["errors"]:
                note = "Partial values. " + preview["errors"][0]["message"]
            final = {(r["Scope"], r["Symbol"]): r["Value"] for r in preview["symbol_table"]["rows"]}
            for row in result["symbol_table"]["rows"]:
                row["Value"] = final[row["Scope"], row["Symbol"]]
        except OverflowError:
            values.clear()
            note = "A value exceeded the preview limit."
    _annotate(tree, types, values, rules)
    return {"parser": name, "rules": rules, "tree": tree, "note": note,
            **{key: result[key] for key in ("checklist", "errors", "warnings", "symbol_table", "status")}}
