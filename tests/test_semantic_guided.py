"""Check syntax-directed translation against each selected concrete tree."""

from pathlib import Path
import pytest
from fastapi import HTTPException
from ui.server import semantic, SemanticRequest, program_parsers


def walk(node):
    yield node
    for child in node["children"]:
        yield from walk(child)


@pytest.mark.parametrize("source", [
    Path("examples/chai_naan.punj").read_text(encoding="utf8"),
    "shuru rakh ginti hissa = 12 - 3 - 2; dass hissa; mukao",
    "shuru rakh ginti hissa = 1; dohra (hissa < 7) { badal hissa = hissa + 1; } mukao",
    "shuru rakh ginti hissa = 7; vekh (jhoot) { } warna vekh (sach) { rakh ginti hissa = 2; } warna { } mukao",
])
def test_selected_tree(source):
    expected = "57.5" if "chai" in source else "7"
    parsers = program_parsers(source)["parsers"]
    assert parsers["LL(1)"]["run"]["status"] == "passed"
    for name, parser in parsers.items():
        req = SemanticRequest(code=source, parser=name)
        if parser.get("conflicts"):
            with pytest.raises(HTTPException):
                semantic(req)
            continue
        result = semantic(req)
        original = list(walk(parser["run"]["parse_tree"]))
        annotated = list(walk(result["tree"]))
        assert all("attributes" not in n for n in original)
        assert [n["symbol"] for n in annotated] == [n["symbol"] for n in original]
        rows = result["symbol_table"]["rows"]
        assert next(r for r in rows if r["Symbol"] == "hissa" and r["Scope"] == "global")["Value"] == expected
        assert any(n["attributes"].get("value") == expected for n in annotated if n["symbol"] == "E")


def test_semantic_errors():
    result = semantic(SemanticRequest(code='shuru rakh ginti x = "a"; ruk; dass y; mukao', parser="LL(1)"))
    assert len(result["errors"]) == 3
