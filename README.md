# PunjabiLang Compiler Front-End

PunjabiLang is an offline, web-based compiler construction demonstration.
Source code is compiled through visible lexical, grammar, parser, syntax,
semantic, and execution phases. It uses no lexer or parser libraries.

## Run

Requirements: Python 3.11+.

```bat
run.bat
```

`run.bat` tries `py -3.14`, falls back to `python`, waits for the server, and
opens `http://127.0.0.1:8000`.

Direct start:

```bat
py -3.14 -m uvicorn ui.server:app --host 127.0.0.1 --port 8000
```

Tests:

```bat
py -3.14 -m pytest -q
```

## Keywords

- `shuru`: begin program
- `mukao`: end program
- `rakh`: declare a variable
- `badal`: assign to an existing variable
- `dass`: print an expression
- `vekh`: if statement
- `warna`: else/else-if
- `dohra`: loop
- `ruk`: break from a loop
- `ginti`: integer type
- `ashari`: floating-point type
- `lafz`: string type
- `faisla`: boolean type
- `sach`: true
- `jhoot`: false

## Grammar

```text
Program  -> shuru StmtList mukao
StmtList -> StmtList Stmt | epsilon
Stmt     -> Decl | Assign | Print | If | Loop | Break | Block
Decl     -> rakh Type id = Expr ;
Type     -> ginti | ashari | lafz | faisla
Assign   -> badal id = Expr ;
Print    -> dass Expr ;
If       -> vekh ( Expr ) Block Else
Else     -> warna Block | warna If | epsilon
Loop     -> dohra ( Expr ) Block
Break    -> ruk ;
Block    -> { StmtList }
Expr     -> Expr || And | And
And      -> And && Eq | Eq
Eq       -> Eq == Rel | Eq != Rel | Rel
Rel      -> Rel < Add | Rel > Add | Rel <= Add | Rel >= Add | Add
Add      -> Add + Term | Add - Term | Term
Term     -> Term * Unary | Term / Unary | Term % Unary | Unary
Unary    -> - Unary | ! Unary | Primary
Primary  -> ( Expr ) | id | int | float | string | sach | jhoot
```

## Six phases

1. **Lexical**: direct DFA construction and maximal-munch scanning.
   `lexer/regex_tree.py`, `lexer/followpos_dfa.py`, `lexer/scanner.py`.
2. **Grammar**: FIRST/FOLLOW sets and LL(1) display transformations.
   `grammar/grammar.py`, `grammar/first_follow.py`, `grammar/ll1_transform.py`.
3. **Parser selection**: LL(1), LR(0), SLR(1), LALR(1), and CLR(1) comparison.
   `parser/ll1.py`, `parser/lr_automaton.py`, `parser/lr_tables.py`,
   `parser/selector.py`.
4. **Syntax**: parse-tree construction and smaller AST lowering.
   `parser/engine.py`, `core/ast_nodes.py`.
5. **Semantic**: scoped declarations, types, conditions, control flow, and
   static checks. `semantic/analyzer.py`, `semantic/types.py`.
6. **Output**: AST interpretation and formatted runtime values.
   `runtime/interpreter.py`.

The pipeline builds static artifacts once and caches them. Each program is
tokenized and run through the phases independently, stopping at the first
phase that fails.

## Parser comparison

The original grammar is tested with LL(1), LR(0), SLR(1), LALR(1), and
CLR(1). Selection prefers zero conflicts, then fewest states, then simplest
lookahead: SLR(1), LALR(1), CLR(1). The selected parser's real table drives
the syntax phase.

## Project structure

- `core/`: tokens, diagnostics, symbol table, AST nodes
- `lexer/`: regex tree and direct followpos DFA scanner
- `grammar/`: grammar and FIRST/FOLLOW/LL(1) display
- `parser/`: LR automata, tables, selector, and parse engine
- `semantic/`: types and static analyzer
- `runtime/`: interpreter
- `ui/`: FastAPI server and static frontend
- `examples/`: runnable `.punj` programs
- `tests/`: pytest/unittest suite

## Limitations

- String literals do not support escape sequences.
- Comments run to end of line.
- ASCII identifiers and digits only.
- The UI requires a modern browser and is fully offline.
