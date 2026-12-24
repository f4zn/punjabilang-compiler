"""Maximal-munch DFA path checks for the guided lexical screen."""

from lexer.scanner import scan
from parser.engine import parse_tokens
from parser.guided import analyze_syntax
from ui.server import RunRequest, syntax, tokenize


def test_token_diagrams_after_lexical_errors():
    result = tokenize(RunRequest(code='shuru 9abc @ x = 12.5; dass "ਚਾਹ"; mukao'))
    assert len(result["errors"]) == 2
    keyword, identifier = result["tokens"][:2]
    assert keyword["accepting_state"] == identifier["accepting_state"]
    for token in result["tokens"]:
        target = token["accepting_state"]
        graph = result["diagrams"][str(target)]
        path = token["path"]
        assert path[0] == graph["start_state"]
        assert path[-1] == target
        assert len(path) == len(token["lexeme"]) + 1
        edges = {(edge["from"], edge["to"]) for edge in graph["edges"]}
        assert set(zip(path, path[1:])) <= edges


def test_program_grammar_and_independent_tables():
    result = syntax(RunRequest(code="shuru rakh ginti x = 2 + 3; mukao"))
    grammar = result["grammar"]
    assert "Loop" not in grammar["non_terminals"]
    assert "+" in grammar["terminals"] and "*" not in grammar["terminals"]
    assert len(result["parsers"]) == 5
    assert result["parsers"][result["winner"]]["run"]["status"] == "passed"
    for parser in result["parsers"].values():
        if parser["conflicts"]:
            assert "run" not in parser
        else:
            assert parser["run"]["parse_tree"]["symbol"] == grammar["start_symbol"] == "P"
            assert parser["run"]["steps"][-1]["action"] == "accept"


def test_conflict_paths_follow_real_dfa_edges_without_running_parser():
    parser = analyze_syntax("shuru dass 2 + 3 / 4; mukao")["parsers"]["LR(0)"]
    assert parser["conflicts"] and "run" not in parser
    for conflict in parser["conflicts"]:
        cell = parser["action"][conflict["state"]][conflict["terminal"]]
        assert cell.split(" / ") == conflict["entries"]
        current = "I0"
        for edge in parser["conflict_paths"][conflict["state"]]:
            assert edge in parser["automaton"]["edges"]
            assert edge["from"] == current
            current = edge["to"]
        assert current == conflict["state"]


def test_syntax_errors_prevent_tree_selection():
    for code, expected in [("", "shuru"), ("shuru dass 1 mukao", ";"), ("shuru", "mukao")]:
        result = syntax(RunRequest(code=code))
        assert result["winner"] is None
        assert len(result["errors"]) == 1
        assert expected in result["errors"][0]["message"]


def test_derivations_and_ll_transformations():
    code = "shuru vekh (sach) {} warna vekh (jhoot) {} warna { dass 2 + 3; } mukao"
    result = syntax(RunRequest(code=code))
    proof = result["ambiguity"]
    assert proof["conflicts"] == 0
    tokens = tokenize(RunRequest(code=code))["tokens"]
    expected = " ".join(token["token_type"] for token in tokens)
    assert proof["left"][-1]["Result"] == proof["right"][-1]["Result"] == expected
    assert proof["left"] != proof["right"]
    assert any("+ " in change["why"] for change in result["recursion"])
    assert "warna" in result["factoring"][0]["why"]
    assert result["recommendation"]["name"] == result["winner"]


def test_compact_expression_levels_preserve_the_original_ast():
    for expression in ("2 + 3 * 4", "(2 + 3) * 4", "9 - 3 - 1", "-2 * -3",
                       "!(1 < 2) || 4 % 2 == 0 && sach", "8 / 4 / 2", "5"):
        code = f"shuru dass {expression}; mukao"
        original = parse_tokens(scan(code)["tokens"], code)
        guided = analyze_syntax(code)
        assert not guided["errors"]
        assert guided["parsers"]["LL(1)"]["run"]["status"] == "passed"
        for parser in guided["parsers"].values():
            if parser.get("automaton") and parser["is_conflict_free"]:
                assert parser["run"]["ast"] == original["ast"]

    arithmetic = analyze_syntax("shuru dass 2 + 3 * 4; mukao")
    assert {"E", "T", "F"} <= arithmetic["symbols"].keys()
    assert "Expr" not in arithmetic["grammar"]["non_terminals"]
