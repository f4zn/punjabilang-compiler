"""Table-driven LR shift-reduce parser, expected-token simulator, and AST builder.

Algorithm: LR shift-reduce parsing algorithm (Algorithm 4.44) with viable-prefix
terminal simulation for exact syntax-error expected-token reporting and concrete
parse-tree-to-AST lowering (Aho, Lam, Sethi, Ullman — Dragon Book, 2nd ed.,
Sections 4.5.3 & 5.3).
"""

from __future__ import annotations

from typing import Any

from core.ast_nodes import (
    AssignNode,
    BinaryOpNode,
    BlockNode,
    BreakNode,
    DeclNode,
    ExprNode,
    IdentifierNode,
    IfNode,
    LiteralNode,
    LoopNode,
    ParseTreeNode,
    PrintNode,
    ProgramNode,
    StmtNode,
    UnaryOpNode,
)
from core.errors import get_source_line, make_diagnostic
from core.symbol_table import (
    PHASE_STATUS_SYNTAX,
    SymbolTableRow,
    SymbolTableSnapshot,
    format_lr_state,
)
from grammar.grammar import EOF, Production
from parser.lr_tables import LRParserTable
from parser.selector import CachedParserBundle, build_and_select_parsers


def _simulate_expected_tokens(
    state_stack: list[int],
    table: LRParserTable,
) -> list[str]:
    """Simulate every terminal on a copy of the stack; keep those really shiftable."""
    expected: list[str] = []
    max_steps = len(state_stack) * 16 + 200

    for term in table.terminals:
        sim = list(state_stack)
        accepted = False
        for _ in range(max_steps):
            act = table.action.get(sim[-1], {}).get(term)
            if act is None:
                break
            if act.startswith("s"):
                accepted = True
                break
            if act == "acc":
                accepted = term == EOF
                break
            if act.startswith("r"):
                prod = table.aug_prods[int(act[1:])]
                pop_count = len(prod.rhs)
                if pop_count > len(sim) - 1:
                    break
                for _ in range(pop_count):
                    sim.pop()
                goto_state = table.goto.get(sim[-1], {}).get(prod.lhs)
                if goto_state is None:
                    break
                sim.append(goto_state)
            else:
                break
        if accepted:
            expected.append(term)

    return expected


def _format_stack(state_stack: list[int], sym_stack: list[str]) -> str:
    parts = [format_lr_state(state_stack[0])]
    for sym, st in zip(sym_stack, state_stack[1:]):
        parts.append(sym)
        parts.append(format_lr_state(st))
    return " ".join(parts)


def _format_input(stream: list[dict[str, Any]], pos: int) -> str:
    return " ".join(tok["token_type"] for tok in stream[pos:])


def _build_syntax_symbol_table(
    tokens: list[dict[str, Any]],
    id_shift_states: dict[str, set[int]],
) -> SymbolTableSnapshot:
    grouped: dict[str, SymbolTableRow] = {}
    for tok in tokens:
        if tok["token_type"] != "id":
            continue
        name = tok["lexeme"]
        if name in grouped:
            continue
        states = sorted(id_shift_states.get(name, set()))
        grouped[name] = SymbolTableRow(
            symbol=name,
            first_seen=f"Line {tok['line']}, Col {tok['column']}",
            phase_status=PHASE_STATUS_SYNTAX,
            dfa_states=[format_lr_state(s) for s in states],
            scope="Pending",
            data_type="Pending",
            value="Unassigned",
        )
    return SymbolTableSnapshot(
        phase=4,
        phase_name="Syntax",
        rows=list(grouped.values()),
    )


def _lower_stmt_list(node: ParseTreeNode) -> list[StmtNode]:
    """Flatten left-recursive StmtList -> StmtList Stmt | ε into a list."""
    if not node.children:
        return []
    return _lower_stmt_list(node.children[0]) + [_lower_stmt(node.children[1])]


def _lower_block(node: ParseTreeNode) -> BlockNode:
    """Lower Block -> { StmtList }."""
    lbrace = node.children[0]
    stmts = _lower_stmt_list(node.children[1])
    return BlockNode(
        line=lbrace.line or 1,
        column=lbrace.column or 1,
        statements=stmts,
    )


def _lower_else(node: ParseTreeNode) -> BlockNode | IfNode | None:
    """Lower Else -> warna Block | warna If | ε."""
    if not node.children:
        return None
    target = node.children[1]
    if target.symbol == "Block":
        return _lower_block(target)
    return _lower_if(target)


def _lower_if(node: ParseTreeNode) -> IfNode:
    """Lower If -> vekh ( Expr ) Block Else."""
    kw = node.children[0]
    cond = _lower_expr(node.children[2])
    then_blk = _lower_block(node.children[4])
    else_br = _lower_else(node.children[5])
    return IfNode(
        line=kw.line or 1,
        column=kw.column or 1,
        condition=cond,
        then_block=then_blk,
        else_branch=else_br,
    )


def _lower_stmt(node: ParseTreeNode) -> StmtNode:
    """Unwrap Stmt -> Decl | Assign | Print | If | Loop | Break | Block."""
    child = node.children[0]
    sym = child.symbol
    if sym == "Decl":
        kw = child.children[0]
        type_node = child.children[1].children[0]
        id_tok = child.children[2]
        expr = _lower_expr(child.children[4])
        return DeclNode(
            line=kw.line or 1,
            column=kw.column or 1,
            declared_type=type_node.symbol,
            name=id_tok.lexeme or "",
            initializer=expr,
            name_line=id_tok.line or kw.line or 1,
            name_column=id_tok.column or kw.column or 1,
        )
    if sym == "Assign":
        kw = child.children[0]
        id_tok = child.children[1]
        expr = _lower_expr(child.children[3])
        return AssignNode(
            line=kw.line or 1,
            column=kw.column or 1,
            name=id_tok.lexeme or "",
            value=expr,
            name_line=id_tok.line or kw.line or 1,
            name_column=id_tok.column or kw.column or 1,
        )
    if sym == "Print":
        kw = child.children[0]
        expr = _lower_expr(child.children[1])
        return PrintNode(
            line=kw.line or 1,
            column=kw.column or 1,
            expression=expr,
        )
    if sym == "If":
        return _lower_if(child)
    if sym == "Loop":
        kw = child.children[0]
        cond = _lower_expr(child.children[2])
        body = _lower_block(child.children[4])
        return LoopNode(
            line=kw.line or 1,
            column=kw.column or 1,
            condition=cond,
            body=body,
        )
    if sym == "Break":
        kw = child.children[0]
        return BreakNode(line=kw.line or 1, column=kw.column or 1)
    if sym == "Block":
        return _lower_block(child)
    raise ValueError(f"Unexpected statement node: {sym}")


def _lower_expr(node: ParseTreeNode) -> ExprNode:
    """Collapse precedence chains (Expr/And/Eq/Rel/Add/Term/Unary/Primary)."""
    sym = node.symbol
    # The guided grammar can assign E to any first active precedence level.
    # Classify its productions by their shape, independent of the short name.
    if len(node.children) == 1 and not node.children[0].is_terminal:
        return _lower_expr(node.children[0])
    if len(node.children) == 3 and node.children[0].symbol != "(":
        left = _lower_expr(node.children[0])
        op = node.children[1]
        right = _lower_expr(node.children[2])
        return BinaryOpNode(
            line=op.line or left.line,
            column=op.column or left.column,
            operator=op.lexeme or op.symbol,
            left=left,
            right=right,
        )
    if len(node.children) == 2:
        op = node.children[0]
        operand = _lower_expr(node.children[1])
        return UnaryOpNode(
            line=op.line or 1,
            column=op.column or 1,
            operator=op.lexeme or op.symbol,
            operand=operand,
        )
    if node.children and node.children[0].is_terminal:
        if len(node.children) == 3:
            return _lower_expr(node.children[1])
        leaf = node.children[0]
        raw = leaf.lexeme or leaf.symbol
        if leaf.symbol == "id":
            return IdentifierNode(
                line=leaf.line or 1,
                column=leaf.column or 1,
                name=raw,
            )
        if leaf.symbol == "int":
            return LiteralNode(
                line=leaf.line or 1,
                column=leaf.column or 1,
                value=int(raw),
                raw_lexeme=raw,
            )
        if leaf.symbol == "float":
            return LiteralNode(
                line=leaf.line or 1,
                column=leaf.column or 1,
                value=float(raw),
                raw_lexeme=raw,
            )
        if leaf.symbol == "string":
            return LiteralNode(
                line=leaf.line or 1,
                column=leaf.column or 1,
                value=raw[1:-1],
                raw_lexeme=raw,
            )
        if leaf.symbol == "sach":
            return LiteralNode(
                line=leaf.line or 1,
                column=leaf.column or 1,
                value=True,
                raw_lexeme="sach",
            )
        if leaf.symbol == "jhoot":
            return LiteralNode(
                line=leaf.line or 1,
                column=leaf.column or 1,
                value=False,
                raw_lexeme="jhoot",
            )
    raise ValueError(f"Unexpected expression node: {sym}")


def build_ast_from_parse_tree(root: ParseTreeNode) -> ProgramNode:
    """Lower Program -> shuru StmtList mukao into a compact ProgramNode AST."""
    shuru = root.children[0]
    stmts = _lower_stmt_list(root.children[1])
    return ProgramNode(
        line=shuru.line or 1,
        column=shuru.column or 1,
        statements=stmts,
    )


def _eof_position(source: str, tokens: list[dict[str, Any]]) -> tuple[int, int]:
    """Compute a clean 1-based EOF caret position right after the last token."""
    if not tokens:
        return 1, 1
    last = tokens[-1]
    return last["line"], last["column"] + len(last["lexeme"])


def count_parse_steps(
    tokens: list[dict[str, Any]],
    table: LRParserTable,
) -> int:
    """Run table silently and return the number of shift/reduce/accept/error steps."""
    stream = list(tokens) + [{"token_type": EOF}]
    state_stack: list[int] = [0]
    pos = 0
    steps = 0
    while True:
        steps += 1
        act = table.action.get(state_stack[-1], {}).get(stream[pos]["token_type"])
        if act is None or act == "acc":
            return steps
        if act.startswith("s"):
            state_stack.append(int(act[1:]))
            pos += 1
            continue
        if act.startswith("r"):
            prod = table.aug_prods[int(act[1:])]
            for _ in range(len(prod.rhs)):
                state_stack.pop()
            state_stack.append(table.goto[state_stack[-1]][prod.lhs])
            continue
        return steps


def parse_tokens(
    tokens: list[dict[str, Any]],
    source: str,
    bundle: CachedParserBundle | None = None,
) -> dict[str, Any]:
    """Parse lexical tokens using the selected parser's real ACTION/GOTO table.

    Stops at the first syntax error. Returns a JSON-serialisable phase result.
    """
    if bundle is None:
        bundle = build_and_select_parsers()
    table: LRParserTable = bundle.winner_table

    eof_line, eof_col = _eof_position(source, tokens)
    stream = list(tokens) + [
        {
            "token_type": EOF,
            "lexeme": EOF,
            "value": None,
            "line": eof_line,
            "column": eof_col,
            "accepting_state": None,
        }
    ]

    state_stack: list[int] = [0]
    sym_stack: list[str] = []
    node_stack: list[ParseTreeNode] = []

    steps: list[dict[str, Any]] = []
    visited_states_order: list[int] = [0]
    visited_set: set[int] = {0}
    id_shift_states: dict[str, set[int]] = {}

    pos = 0
    step_no = 1
    parse_tree: ParseTreeNode | None = None
    ast_root: ProgramNode | None = None
    errors = []

    while True:
        cur_state = state_stack[-1]
        lookahead_tok = stream[pos]
        la = lookahead_tok["token_type"]
        act = table.action.get(cur_state, {}).get(la)

        stack_str = _format_stack(state_stack, sym_stack)
        input_str = _format_input(stream, pos)

        if act is None:
            expected = _simulate_expected_tokens(state_stack, table)
            steps.append(
                {
                    "step": step_no,
                    "stack": stack_str,
                    "input": input_str,
                    "action": "error",
                }
            )
            found_desc = (
                "end of input"
                if la == EOF
                else f"'{lookahead_tok['lexeme']}'"
            )
            exp_desc = ", ".join(expected) if expected else "none"
            hint: dict[str, Any] | None = None
            if ";" in expected and pos > 0:
                prev_tok = stream[pos - 1]
                if lookahead_tok["line"] > prev_tok["line"]:
                    hint_line = prev_tok["line"]
                    hint_col = prev_tok["column"] + len(prev_tok["lexeme"])
                    hint = {
                        "message": (
                            f"Missing ; after '{prev_tok['lexeme']}' "
                            f"on line {hint_line}"
                        ),
                        "line": hint_line,
                        "column": hint_col,
                        "source_line": get_source_line(source, hint_line),
                        "pointer": " " * max(hint_col - 1, 0) + "^",
                    }
            errors.append(
                make_diagnostic(
                    "Syntax",
                    lookahead_tok["line"],
                    lookahead_tok["column"],
                    f"Unexpected {found_desc}; expected one of: {exp_desc}.",
                    source,
                    expected=expected,
                    hint=hint,
                )
            )
            break

        if act.startswith("s"):
            next_state = int(act[1:])
            steps.append(
                {
                    "step": step_no,
                    "stack": stack_str,
                    "input": input_str,
                    "action": f"shift I{next_state}",
                }
            )
            state_stack.append(next_state)
            sym_stack.append(la)
            node_stack.append(
                ParseTreeNode(
                    symbol=la,
                    lexeme=lookahead_tok["lexeme"],
                    line=lookahead_tok["line"],
                    column=lookahead_tok["column"],
                    is_terminal=True,
                )
            )
            if la == "id":
                id_shift_states.setdefault(lookahead_tok["lexeme"], set()).add(
                    next_state
                )
            if next_state not in visited_set:
                visited_set.add(next_state)
                visited_states_order.append(next_state)
            pos += 1
            step_no += 1
            continue

        if act.startswith("r"):
            prod: Production = table.aug_prods[int(act[1:])]
            pop_count = len(prod.rhs)
            children: list[ParseTreeNode] = []
            for _ in range(pop_count):
                state_stack.pop()
                sym_stack.pop()
                children.append(node_stack.pop())
            children.reverse()

            goto_state = table.goto[state_stack[-1]][prod.lhs]
            state_stack.append(goto_state)
            sym_stack.append(prod.lhs)
            node_stack.append(
                ParseTreeNode(symbol=prod.lhs, children=children, is_terminal=False)
            )
            if goto_state not in visited_set:
                visited_set.add(goto_state)
                visited_states_order.append(goto_state)

            steps.append(
                {
                    "step": step_no,
                    "stack": stack_str,
                    "input": input_str,
                    "action": f"reduce by {prod.format_rule()}",
                }
            )
            step_no += 1
            continue

        if act == "acc":
            steps.append(
                {
                    "step": step_no,
                    "stack": stack_str,
                    "input": input_str,
                    "action": "accept",
                }
            )
            parse_tree = node_stack[-1]
            ast_root = build_ast_from_parse_tree(parse_tree)
            break

        raise RuntimeError(f"Invalid parser ACTION entry: {act!r}")

    snapshot = _build_syntax_symbol_table(tokens, id_shift_states)
    return {
        "phase": 4,
        "name": "Syntax",
        "parser_used": bundle.winner_name,
        "status": "failed" if errors else "passed",
        "steps": steps,
        "visited_states": [format_lr_state(s) for s in visited_states_order],
        "error_state": format_lr_state(state_stack[-1]) if errors else None,
        "parse_tree": parse_tree.to_dict() if parse_tree else None,
        "ast": ast_root.to_dict() if ast_root else None,
        "errors": [err.to_dict() for err in errors],
        "warnings": [],
        "symbol_table": snapshot.to_dict(),
    }
