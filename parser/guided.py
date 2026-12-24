"""Terminal filtering, reachable productions and table-driven LL and LR parsing."""

from dataclasses import replace

from grammar.first_follow import compute_first_follow
from grammar.grammar import Grammar, build_punjabilang_grammar
from grammar.ll1_transform import build_ll1_display_steps
from parser.engine import parse_tokens
from parser.selector import LOOKAHEAD_SIMPLICITY, build_and_select_parsers
from pipeline import tokenize_program


def compact_grammar(rules):
    """Bypass expression levels whose only remaining rule delegates to the next."""
    levels = {
        "Expr": ("O", "Logical OR"), "And": ("A", "Logical AND"),
        "Eq": ("Q", "Equality"), "Rel": ("R", "Comparison"),
        "Add": ("S", "Sum or difference"), "Term": ("T", "Term · product, division or remainder"),
        "Unary": ("U", "Unary expression"), "Primary": ("F", "Factor"),
    }
    aliases = {"Program": "P"}
    key = {"P": "Program", "P'": "Augmented start"}
    for name, description in (("StmtList", "Statement list"), ("Stmt", "Statement"),
                              ("Decl", "Declaration"), ("Assign", "Assignment")):
        if any(rule.lhs == name for rule in rules):
            key[name] = description
    active = []
    for level in levels:
        alternatives = [rule.rhs for rule in rules if rule.lhs == level]
        if alternatives and (level == "Primary" or len(alternatives) > 1):
            active.append(level)
    for index, level in enumerate(active):
        symbol, meaning = levels[level]
        if index == 0:
            symbol = "E"
            meaning = "Expression · " + meaning
        elif level == "Primary" and active == ["Add", "Primary"]:
            symbol, meaning = "T", "Term · single factor"
        aliases[level] = symbol
        key[symbol] = meaning

    # Work upwards so every skipped level already has a resolved target.
    for level in reversed(levels):
        if level not in active:
            unit = next((p for p in rules if p.lhs == level), None)
            if unit:
                aliases[level] = aliases[unit.rhs[0]]
    compact = []
    for rule in rules:
        if rule.lhs in levels and rule.lhs not in active:
            continue
        lhs = aliases.get(rule.lhs, rule.lhs)
        rhs = tuple(aliases.get(s, s) for s in rule.rhs)
        compact.append((lhs, rhs))
    return Grammar("P", compact), key


def program_grammar(tokens):
    """Keep relevant alternatives and required syntax, even when punctuation is missing."""
    grammar = build_punjabilang_grammar()
    stream = [token["token_type"] for token in tokens]
    seen = set(stream)
    starts = {"Decl": "rakh", "Assign": "badal", "If": "vekh",
              "Loop": "dohra", "Print": "dass", "Break": "ruk"}
    types = {p.rhs[0] for p in grammar.productions_for("Type")}
    literals = {"id", "int", "float", "string", "sach", "jhoot"}
    pairs = list(zip(stream, stream[1:]))
    operands = {b for a, b in pairs if b in literals and a not in types | {"badal"}}
    endings = literals | {")"}
    binary_minus = any(a in endings and b == "-" for a, b in pairs)
    unary_minus = any(a not in endings and b == "-" for a, b in pairs)
    groups = any(b == "(" and a not in {"vekh", "dohra"} for a, b in pairs)
    blocks = any(b == "{" and a not in {")", "warna"} for a, b in pairs)

    def relevant(rule):
        lhs, rhs = rule.lhs, rule.rhs
        if lhs == "StmtList" and rhs:
            return blocks or bool(seen.intersection(starts.values()))
        if lhs == "Stmt":
            return blocks if rhs[0] == "Block" else starts[rhs[0]] in seen
        if lhs == "Type":
            return rhs[0] in seen or not seen.intersection(types)
        if lhs == "Else" and rhs:
            return ("warna", "vekh" if rhs[1] == "If" else "{") in pairs
        if lhs == "Primary":
            if rhs[0] == "(":
                return groups
            return rhs[0] in operands or not operands
        if lhs == "Unary" and len(rhs) == 2:
            if rhs[0] == "-":
                return unary_minus
            return rhs[0] in seen
        if rhs and lhs == rhs[0]:
            if rhs[1] == "-":
                return binary_minus
            return rhs[1] in seen
        return True

    rules = [p for p in grammar.productions if relevant(p)]
    reachable = {grammar.start_symbol}
    pending = [grammar.start_symbol]
    while pending:
        name = pending.pop()
        for rule in rules:
            if rule.lhs == name:
                for symbol in rule.rhs:
                    if symbol in grammar.non_terminal_set and symbol not in reachable:
                        reachable.add(symbol)
                        pending.append(symbol)
    return compact_grammar([p for p in rules if p.lhs in reachable])


def predictive_parse(grammar, table, tokens):
    """Expand the stack top from M[nonterminal, lookahead] and retain its children."""
    productions = {p.format_rule(): p for p in grammar.productions}
    root = {"symbol": grammar.start_symbol}
    stack = [{"symbol": "$"}, root]
    stream = tokens + [{"token_type": "$", "lexeme": "$"}]
    steps = []
    pos = 0
    while stack:
        token = stream[pos]
        lookahead = token["token_type"]
        step = {"stack": " ".join(node["symbol"] for node in stack),
                "input": " ".join(t["lexeme"] for t in stream[pos:])}
        steps.append(step)
        node = stack.pop()
        symbol = node["symbol"]
        if symbol == lookahead:
            if symbol == "$":
                step["action"] = "accept"
                return {"steps": steps, "parse_tree": root, "status": "passed"}
            node.update(token, is_terminal=True, children=[])
            step["action"] = f"match {symbol}"
            pos += 1
            continue
        entries = table.get(symbol, {}).get(lookahead)
        if not entries:
            step["action"] = f"error at {lookahead}"
            return {"steps": steps, "status": "failed"}
        rule = productions[entries[0]]
        step["action"] = rule.format_rule()
        children = [{"symbol": s} for s in rule.rhs]
        node.update(children=children, is_terminal=False, lexeme=None,
                    line=token.get("line"), column=token.get("column"))
        stack.extend(reversed(children))


def derivation(tree, rightmost=False):
    """Expand one extreme nonterminal at a time, retaining the terminal yield."""
    frontier = [tree]
    rows = []
    while True:
        indices = range(len(frontier))
        order = reversed(indices) if rightmost else indices
        index = next((i for i in order if not frontier[i]["is_terminal"]), None)
        if index is None:
            return rows
        node = frontier[index]
        children = node["children"]
        rhs = " ".join(child["symbol"] for child in children) or "ε"
        frontier[index:index + 1] = children
        rows.append({"Production": f"{node['symbol']} → {rhs}",
                     "Result": " ".join(item["symbol"] for item in frontier) or "ε"})


def recommendation(ranking):
    if not ranking:
        return None
    steps, entries, _, name = min(ranking)
    tied = [r for r in ranking if r[0] == steps]
    if len(ranking) == 1:
        reason = "Only this conflict-free parser accepted the input."
    elif len(tied) == 1:
        reason = "It accepted the input in the fewest steps."
    elif sum(r[1] == entries for r in tied) == 1:
        reason = "It uses the fewest table entries among parsers tied on steps."
    else:
        reason = "It wins the tie on steps and table size with simpler lookahead."
    return {"name": name, "reason": reason, "steps": steps, "entries": entries}


def _conflict_paths(auto, conflicts):
    """Breadth-first search finds a shortest DFA path to each conflict."""
    from collections import deque

    outgoing = {}
    for edge in auto["edges"]:
        outgoing.setdefault(edge["from"], []).append(edge)
    incoming = {"I0": None}
    queue = deque(["I0"])
    while queue:
        for edge in outgoing.get(queue.popleft(), []):
            if edge["to"] not in incoming:
                incoming[edge["to"]] = edge
                queue.append(edge["to"])

    paths = {}
    for conflict in conflicts:
        target = conflict["state"]
        if target in paths:
            continue
        state = target
        edges = []
        while state != "I0":
            edge = incoming[state]
            edges.append(edge)
            state = edge["from"]
        paths[target] = edges[::-1]
    return paths


def analyze_syntax(source):
    lexical = tokenize_program(source)
    if lexical["errors"]:
        return {"errors": lexical["errors"]}
    tokens = lexical["tokens"]
    grammar, symbols = program_grammar(tokens)
    bundle = build_and_select_parsers(grammar, cache_result=False)
    transforms = build_ll1_display_steps(grammar)
    transformed = transforms["left_factored"]
    for symbol in transformed.non_terminals:
        if symbol not in grammar.non_terminal_set:
            if symbol.endswith("'"):
                symbols[symbol] = f"LL(1) · repetitions after {symbol[:-1]}"
            else:
                symbols[symbol] = "LL(1) · alternatives after a shared prefix"
    ll = bundle.ll1_display["final_ll1_table"]
    parsers = {"LL(1)": dict(ll, sets=compute_first_follow(transformed))}
    if ll["is_conflict_free"]:
        parsers["LL(1)"]["run"] = predictive_parse(transformed, ll["table"], tokens)
    errors = []
    for name in ("LR(0)", "SLR(1)", "CLR(1)", "LALR(1)"):
        table = bundle.lr_tables[name]
        parsers[name] = table.to_dict()
        auto = parsers[name]["automaton"]
        parsers[name]["completed"] = [
            {"State": state["label"], "Item": item}
            for state in auto["states"] for item in state["items"]
            if item.split(",")[0].endswith("•")
        ]
        if name == "LALR(1)":
            groups = {}
            for old, new in auto["merged_from"].items():
                groups.setdefault(new, []).append(f"I{old}")
            parsers[name]["merges"] = [
                {"CLR": ", ".join(states), "LALR": f"I{new}",
                 "Items": " | ".join(auto["states"][new]["items"])}
                for new, states in groups.items()
            ]
        if table.is_conflict_free:
            run = parse_tokens(tokens, source, replace(bundle, winner_name=name))
            parsers[name]["run"] = run
            if name == "CLR(1)":
                errors = run["errors"]
        else:
            parsers[name]["conflict_paths"] = _conflict_paths(auto, parsers[name]["conflicts"])

    ranking = []
    for name, parser in parsers.items():
        run = parser.get("run", {})
        keys = ("table",) if name == "LL(1)" else ("action", "goto")
        size = sum(len(row) for key in keys for row in parser[key].values())
        parser["entries"] = size
        if run.get("status") == "passed":
            ranking.append((len(run["steps"]), size, LOOKAHEAD_SIMPLICITY[name], name))
    winner = min(ranking)[-1] if ranking else None
    proof = parsers["CLR(1)"]
    evidence = {"conflicts": proof["conflict_count"], "states": proof["states"]}
    tree = proof.get("run", {}).get("parse_tree")
    if tree:
        evidence.update(left=derivation(tree), right=derivation(tree, rightmost=True))
    return {"grammar": grammar.to_dict(), "symbols": symbols,
            "sets": bundle.first_follow, "ambiguity": evidence,
            "recommendation": recommendation(ranking),
            "recursion": transforms["recursion"], "factoring": transforms["factoring"],
            "augmented": [p.format_rule() for p in grammar.augmented_productions()],
            "ll": bundle.ll1_display, "parsers": parsers, "winner": winner, "errors": errors}
