"""Syntax-directed AST translation and textbook TAC storage representations."""

from icg.postfix import generate_postfix
from icg.tac import generate_tac


def memory_tables(code):
    """Use instruction positions for triples and a separate execution order for pointers."""
    quadruples, triples, pointers = [], [], []
    producers = {}
    # Quadruples occupy separate storage. Pointers share memory with triples.
    pointer_base = max(100, len(code))

    def reference(operand):
        if operand is None:
            return "—"
        return producers.get(operand.text, operand.text) if operand.kind == "temp" else operand.text

    for index, ins in enumerate(code):
        op = "=" if ins.op == "copy" else ins.op
        op1 = ins.arg1.text if ins.arg1 else "—"
        op2 = ins.arg2.text if ins.arg2 else "—"
        result = ins.result.text if ins.result else ins.target or "—"
        quadruples.append({"index": index, "operator": op, "op1": op1, "op2": op2, "result": result})

        first, second = reference(ins.arg1), reference(ins.arg2)
        if ins.op == "copy":
            # Short-circuit code can write the same temporary on two paths.
            # Keep that explicit destination instead of referencing a skipped row.
            second = result
        elif ins.target:
            if ins.arg1:
                second = ins.target
            else:
                first = ins.target
        elif ins.result and ins.result.kind == "temp":
            producers[result] = f"({index})"
        triples.append({"index": index, "operator": op, "op1": first, "op2": second})
        pointers.append({"pointer": pointer_base + index, "triple": f"({index})"})
    return quadruples, triples, pointers


def generate_guided_icg(ast):
    """Keep all AST operations in the TAC. The DAG is a separate visualization."""
    code = generate_tac(ast)
    quadruples, triples, pointers = memory_tables(code)
    return {
        "postfix": generate_postfix(ast),
        "tac": [ins.text() for ins in code],
        "quadruples": quadruples,
        "triples": triples,
        "pointers": pointers,
    }
