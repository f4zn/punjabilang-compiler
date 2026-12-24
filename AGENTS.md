# PunjabiLang: compiler front-end with visible phases

## Guided workflow (takes precedence over older screen and phase numbering below)
- Preserve the current design. Welcome and language guide -> editor -> Tokenize
  -> token table, selectable token DFA and symbol table. Show errors in the
  responsible phase and block progression on errors. Use Punjabi navigation.
- Syntax uses a program-specific subset of the defined grammar for all five
  independent parser tabs. Show each method's complete steps and conflicts.
  Recommend a successful parser with reasons. Users can generate a parse
  tree from any conflict-free parser that accepts their input.
- Semantic uses the chosen tree. Show unique productions and semantic rules
  in two columns, then Generate Annotated Parse Tree, inherited and synthesized
  attributes, checks and updated symbols. Show statically known values in
  both tree and table. Mark runtime-dependent values explicitly.
- Later phases are intermediate code generation, optimization and target code.

University compiler construction project. Users write PunjabiLang in a web
page and see the output of EVERY phase. Students must defend all code in a
viva, so prefer clear textbook algorithms over clever code.

## Hard rules
- Python 3.11+, FastAPI, pytest. Frontend: plain HTML/CSS/JS, no framework.
- Do NOT use `re`, PLY, Lark, ANTLR or any lexer/parser library in the compiler.
- Each phase RETURNS a JSON-serialisable result. It never prints or draws.
- The UI only displays results. No compiler logic in JavaScript.
- Must run offline: store JS libraries in ui/static/vendor.
- Every module starts with a docstring naming the textbook algorithm it uses.
- Never change the grammar or keywords without asking me.

## Structure
```text
core/      tokens.py errors.py symbol_table.py ast_nodes.py
lexer/     regex_tree.py followpos_dfa.py scanner.py
grammar/   grammar.py first_follow.py ll1_transform.py
parser/    ll1.py lr_automaton.py lr_tables.py selector.py engine.py
semantic/  types.py analyzer.py
runtime/   interpreter.py
pipeline.py
ui/        server.py static/
examples/  tests/
```

## Source of truth
`AGENTS.md` is the only source of truth. Ignore `punjabilang-compiler-lab-summary.md`.

## Two pipelines
1. Build once and cache: token REs -> lexer DFA; grammar -> FIRST/FOLLOW ->
   LR automata -> tables -> selected parser.
2. Run per program: code -> tokens -> parse tree -> AST -> semantics -> output.
   Stop at the first phase with errors, but still show all earlier phases.
   Warnings do not stop execution.
   - Lexical phase reports all errors.
   - Syntax phase stops at the first error.
   - Semantic phase reports all errors.

## Tokens
- Keywords: shuru mukao rakh badal dass vekh warna dohra ruk
  ginti ashari lafz faisla sach jhoot
- id: letter(letter|digit)*, ASCII only (A-Z, a-z, _ and 0-9)
- int: digit+    float: digit+ . digit+    string: "..." on one line
- badnum (error pattern in DFA):
  digit+ letter (letter|digit)* | digit+ . digit+ letter (letter|digit)*
- Operators: = + - * / % == != < > <= >= && || !
- Delimiters: ( ) { } ;
- Whitespace (space, \t, \r, \n) and comments (// to end of line, EOF allowed
  without trailing newline) are modeled inside the same followpos DFA as
  ignored accepting states.
- Strings: no escape sequences; store both raw lexeme and unquoted value.
  Strings and comments may contain any Unicode character.
- Scan keywords as id, then use a keyword lookup. Show id in the DFA and the
  keyword lookup table separately.
- Longest match wins, backing up to the last accepting state.
- Do not add a special rule for 9abc in scanner.py: badnum is part of the DFA,
  so longest match selects it and its accepting state reports a lexical error.
- For "9." and "1.2.3", report the unexpected "." as a lexical error.
- Lexical errors include: 9abc, @, a lone & or |, unclosed string, unexpected ".".
- Every token stores its real 1-based line and column (\r\n normalized to \n,
  tab width = 1 column).

Build the lexer DFA directly: RE -> augmented syntax tree -> nullable,
firstpos, lastpos, followpos -> DFA. Use disjoint character classes. The
scanner must run on this DFA.

## Grammar
```text
Program  -> shuru StmtList mukao
StmtList -> StmtList Stmt | ε
Stmt     -> Decl | Assign | Print | If | Loop | Break | Block
Decl     -> rakh Type id = Expr ;
Type     -> ginti | ashari | lafz | faisla
Assign   -> badal id = Expr ;
Print    -> dass Expr ;
If       -> vekh ( Expr ) Block Else
Else     -> warna Block | warna If | ε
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

## Parsers
- Build LL(1), LR(0), SLR(1), LALR(1) and CLR(1). Report states, conflicts
  and the exact reason for each failure.
- LL(1) display shows three steps:
  1. original grammar
  2. left recursion removed
  3. left factored (`Else -> warna ElseTail | ε ; ElseTail -> Block | If`)
  Build the LL(1) table for the final version and report whether it is
  conflict-free. This is display only.
- Selection tests LL(1) on the original grammar.
- Selection: zero conflicts, then fewest states, then simplest lookahead
  method (SLR(1) before LALR(1) before CLR(1)). Return the reason as text.
- The selected parser's real table must drive the parse. Record each step as
  stack | remaining input | action.
- Build the full parse tree, then a smaller AST (drop punctuation, wrapper
  nonterminals, and precedence chains; keep clean program/block/stmt/expr nodes).

## Semantic rules
- Block scopes. Shadowing is allowed; duplicates in one scope are errors.
- A variable must be declared before use and is not visible in its own
  initialiser (when shadowing, the RHS resolves to the outer variable).
- ginti may widen to ashari. ashari to ginti is an error.
- / always gives ashari. % needs two ginti and gives ginti.
- Unary - applies to ginti and ashari only (preserving type).
- lafz + lafz joins strings (strict: no implicit conversion with other types).
- < > <= >= need numbers. == != need equal or numeric types.
- && || ! and all vekh/dohra conditions need faisla.
- ruk is only allowed inside dohra.
- Division/modulo by literal zero (0, 0.0, -0, (0)) is a static error.
  Runtime division/modulo by a zero-valued variable is an Execution error.
- Unused variables give a warning (write-only via badal still counts as
  unused). Warnings do not stop execution.
- Report all semantic errors (using an internal error sentinel type to avoid
  cascading errors) and annotate AST nodes with their types.
- Semantic checklist is grouped by rule category with counts, expandable to
  every individual check with its line number and result.
- The interpreter stops after 10,000 loop iterations in total across the whole
  program with a clear Execution-phase error message.
- dass output: faisla prints as `sach`/`jhoot`, lafz prints unquoted, and
  ashari prints rounded to at most 4 decimals with trailing zeros removed while
  keeping at least one decimal (e.g. `77.0`, `57.5`, `84.6667`). Keep full
  precision internally.

## Symbol table: snapshots after phases 1, 4, 5 and 6
Only `id` tokens get symbol table rows.
Columns: Symbol | Category | Terminal | Scope | First Seen | Phase Status |
DFA States | Data Type | Value
- `Category` is always `"Identifier"`; `Terminal` is always `"id"`.
- Phases 2 and 3 show: `"Symbol table unchanged: this phase works on the grammar, not on your program."`
- Lexical (phase 1): grouped by identifier name; position, lexer accepting
  state. Type `"Pending"`, value `"Unassigned"`.
- Syntax (phase 4): grouped by identifier name; LR states entered when
  shifting this id (merged across shifts).
- Semantic (phase 5): type and scope (e.g. `global`, `global/vekh#1`,
  `global/dohra#1`), with one row per symbol per scope. A name that is used
  but never declared keeps its row with Data Type `"Undeclared"`.
- Execution (phase 6): final value (keep inner-scope rows with their last
  assigned value, or `"Unassigned"` if their branch never executed). Format
  `ashari` the same way as `dass` output (keep full precision internally).

## Errors
Format: phase, line, column, message, source line, ^ pointer. Syntax errors
list the expected tokens. Undeclared names suggest the closest declared name
in visible scopes (Levenshtein edit distance <= 2).

## UI
Left: code editor with line numbers, example picker (`.punj` files), Run
button, program output. Right: one phase at a time, with six equal tabs as the
top step navigation, bottom Previous/Next controls, and left/right arrow-key navigation
when the editor is not focused. Later tabs are faded and not clickable.
After Run, open phase 1, or the failed phase when there is an error.
The UI uses a code-editor layout with a 10px phulkari strip, a logo header,
flat phase tabs, file-tabbed source editor, Problems/Output panels, and a
28px status bar. The active phase shows a short plain-English description,
one large result, one small supporting line, and collapsible detail sections.
Only the first section opens initially.
1. Lexical: Tokens, Symbol table, Lexer DFA, How the DFA was built
2. Grammar: Grammar rules, FIRST and FOLLOW, LL(1) version
3. Parser: Parser comparison, LR DFA, ACTION and GOTO table
4. Syntax: AST, Full parse tree, Stack/input/action, Symbol table
5. Semantic: Checks performed, Symbol table, Annotated tree
6. Execution: Final symbol table
An Open all details control opens every detail section for the active phase;
the choice remains while switching phases. No inner vertical scrolling is used
for the tokens table. Followpos, transition, ACTION/GOTO and stack tables may
scroll inside their own boxes.
Theme: white page with a phulkari strip across the top, maroon #8E1B4B titles,
buttons and table headers, maroon dark #701339 hover, tint #FBF1F5 for
highlighted rows, and #E6E6E6 light row lines. Sarson #F2B90F is used only
for the active-tab underline and flower, never for text. Passed status is
#1E7A3C with a check icon; failed status is #C62828 on #FDECEA with a cross
icon. Errors never use maroon. Diagrams use white/grey normal nodes, visited
LR nodes use #FFF6D6 with a maroon border, and error nodes use #FDECEA with
a #C62828 border.
Diagrams: vendor Viz.js (Graphviz WebAssembly) in `ui/static/vendor` for
layout, with vanilla JS for zoom, pan and search. No CDN at runtime.
LR DFA: show the winning parser by default with a dropdown for others; draw
compact nodes with state numbers and show items on click; include a "visited
states only" toggle and highlight states visited by the current program
(including up to a syntax error). If an automaton has more than 150 states,
show a searchable state table instead of a diagram.
Tables: blue #4472C4 header, bordered, no index column, sticky header. Must
be readable on a projector.

## Examples & Tests
- Example files use the `.punj` extension.
- Required tests:
  - 25.0 * 1.8 + 32 prints 77.0
  - (150.0 + 80.0) / 4 prints 57.5
  - A dohra loop adding 1 to 5 prints 15
  - vekh / warna vekh / warna each take the correct branch
  - Errors: 9abc; missing ;; missing mukao; ginti given a lafz; undeclared
    name; duplicate name; ruk outside a loop
