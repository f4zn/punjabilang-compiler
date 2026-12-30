"""Check AST-directed three-address translation and its memory layouts."""

import json

import pytest
from fastapi import HTTPException

from icg.guided import memory_tables
from icg.tac import Instruction
from ui.server import SemanticRequest, icg, icg_ast, icg_dag


@pytest.mark.parametrize("parser", ["LL(1)", "SLR(1)", "CLR(1)", "LALR(1)"])
def test_dag_sharing_does_not_change_ast_tac(parser):
    code = "shuru rakh ginti b = 2; rakh ginti c = 3; dass b * c + b * c; mukao"
    req = SemanticRequest(code=code, parser=parser)
    data = icg(req)
    json.dumps(data)
    assert "ast" not in data and "dag" not in data
    assert icg_ast(req)["kind"] == "Program"
    assert sum(n["label"] == "*" for n in icg_dag(req)[0]["nodes"]) == 1
    assert data["tac"][2:5] == ["t1 = b * c", "t2 = b * c", "t3 = t1 + t2"]
    assert data["quadruples"][4] == dict(index=4, operator="+", op1="t1", op2="t2", result="t3")
    assert data["triples"][4] == dict(index=4, operator="+", op1="(2)", op2="(3)")
    assert data["pointers"] == [dict(pointer=100+i, triple=f"({i})") for i in range(6)]


def test_long_program_has_disjoint_addresses():
    quads, triples, indirect = memory_tables([Instruction("label", target=f"L{i}") for i in range(115)])
    assert quads[0]["index"] == triples[0]["index"] == 0
    assert {t["index"] for t in triples}.isdisjoint(p["pointer"] for p in indirect)
    assert indirect[-1]["triple"] == "(114)"


def test_icg_rejects_semantic_errors_but_accepts_warnings():
    with pytest.raises(HTTPException) as error:
        icg(SemanticRequest(code="shuru ruk; mukao", parser="LL(1)"))
    assert error.value.status_code == 422
    data = icg(SemanticRequest(code="shuru rakh ginti a = 2; mukao", parser="LR(0)"))
    assert data["triples"][0] == dict(index=0, operator="=", op1="2", op2="a")


def test_short_circuit_preserves_both_paths():
    code = "shuru rakh faisla x = sach && jhoot; dass x; mukao"
    rows = icg(SemanticRequest(code=code, parser="LL(1)"))["triples"]
    assert rows[1]["operator"] == "ifFalse"
    assert rows[1]["op2"] == rows[3]["op1"]
    assert rows[0]["op2"] == rows[2]["op2"] == rows[4]["op1"]
