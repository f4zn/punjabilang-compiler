"""Maximal-munch DFA path checks for the guided lexical screen."""

from ui.server import RunRequest, tokenize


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
