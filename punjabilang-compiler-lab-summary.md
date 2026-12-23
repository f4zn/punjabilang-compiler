# Project Handoff Summary: Multi-Parser Compiler Front-End (`PunjabiLang`)

## 1. Project Context & Evolution

This is a university **Compiler Construction lab project** built in **Python** and executed in **Google Colab** (zero web UI required; outputs consist of styled tables and inline Graphviz PNG diagrams).

### How the Idea Evolved Across the Chat

1. **Initial Goal:** Build a parser lab tool that takes a code snippet, handles grammar rules, constructs a DFA, builds the parsing table, generates a parse tree, and decides which parser is best.
2. **Environment Decision:** Chose **Google Colab** over VS Code/online compilers for fast step-by-step cell execution, Pandas HTML tables, and inline Graphviz diagram rendering.
3. **First Prototype (`CelsiusLang`):**
   * Started with a single-parser **CLR(1)** implementation for Celsius-to-Fahrenheit expressions.
   * Refined the grammar to match textbook notation (`LHS → RHS1 | RHS2`, no inline prose descriptions).
   * Switched to pure numeric input (no trailing `C` required in user input).
   * Added styled blue-header (`#4472C4`) index-free tables and removed the shift-reduce stack trace table per user request.
   * Rendered Graphviz rounded-box LR(1) DFA diagrams and circular grey-node parse trees.
4. **Final Pivot (`PunjabiLang` + Multi-Parser Selection):**
   * Transitioned from a numeric-only input language to a **full custom programming language** inspired by Roman Punjabi (**`PunjabiLang`**).
   * Expanded from a single CLR(1) parser to a **5-parser benchmark & automatic selector** (`LL(1)`, `LR(0)`, `SLR(1)`, `LALR(1)`, `CLR(1)`).
   * Added an evolving **Symbol Table** printed at **every single phase** (Phases 1 through 6).
   * Added **phase-by-phase error handling** with exact `Line` and `Column` pointers (`^`).
   * Added a **Semantic Evaluation pass** inside Phase 6 that checks declarations/updates, catches division by zero, evaluates expressions, and prints `dass` outputs.

---

## 2. Custom Language Specification: `PunjabiLang`

### Keywords & Roles

| Keyword | Role | Meaning |
| :--- | :--- | :--- |
| `rakh` | Declaration | Declare and initialize a new variable |
| `badal` | Update | Reassign an already-declared variable |
| `dass` | Output | Evaluate and print an expression |
| `;` | Terminator | End of statement |

### Other Token Rules

* **Identifiers (`id`):** `[A-Za-z_]\w*`
* **Numbers (`num`):** Integers (`\d+`) and floating-point decimals (`\d+\.\d+`)
* **Operators:** `=`, `+`, `-`, `*`, `/` (including unary minus `- F`)
* **Delimiters:** `(`, `)`, `;`

### Context-Free Grammar (CFG)

```text
P → S P | S
S → rakh id = E ; | badal id = E ; | dass E ;
E → E + T | E - T | T
T → T * F | T / F | F
F → ( E ) | id | num | - F
```

*(Internally augmented with `P' → P` for LR automaton construction; `P'` is hidden from the displayed `FIRST & FOLLOW` table so only actual LHS variables `P, S, E, T, F` are shown.)*

### Sample Valid `PunjabiLang` Programs

* **Celsius to Fahrenheit:**

  ```text
  rakh c = 25.0;
  rakh f = c * 1.8 + 32;
  dass f;
  ```
* **Chai & Naan Bill Split (Average/Split):**

  ```text
  rakh chai = 150.0;
  rakh naan = 80.0;
  rakh dost = 4;
  rakh hissa = (chai + naan) / dost;
  dass hissa;
  ```

  *(Expected output: `57.5`)*
* **3-Subject Average:**

  ```text
  rakh math = 85.5;
  rakh science = 90.0;
  rakh english = 78.5;
  rakh avg = (math + science + english) / 3;
  dass avg;
  ```

  *(Expected output: `84.6667`)*

---

## 3. Complete 6-Phase Google Colab Pipeline

| Cell | Phase | Core Responsibilities | Outputs |
| :--- | :--- | :--- | :--- |
| **Cell 1** | **Phase 1: Lexical Analysis & Language Identification** | Single-prompt `input()` (auto-strips trailing `END`), regex tokenization, language signature check (`rakh`/`badal`/`dass`), defines shared `style_table()` helper and `report_phase_error()`. | Styled Syntax Classification Table + Symbol Table (Phase 1) |
| **Cell 2** | **Phase 2: CFG & `FIRST`/`FOLLOW` Sets** | Validates grammar productions, displays clean textbook CFG, computes `FIRST` and `FOLLOW` sets. | Styled `FIRST & FOLLOW` Table (LHS vars only, no `P'`) + Symbol Table (Phase 2) |
| **Cell 3** | **Phase 3: Multi-Parser Benchmark & Selection** | Evaluates `LL(1)` (left-recursion check), `LR(0)`, `SLR(1)`, `LALR(1)`, and `CLR(1)`. Filters to 0-conflict candidates, picks minimum DFA state count, breaks ties by lookahead power (`LALR(1) > CLR(1) > SLR(1) > LR(0)`). | Benchmark Comparison Table + Green HTML Winner Banner (`LALR(1)` wins) + Symbol Table (Phase 3) |
| **Cell 4** | **Phase 4: Selected Parser DFA** | Renders rounded-box Graphviz DFA diagram with grouped lookaheads and directed labeled arrows (`I0 → I1`). | Graphviz DFA PNG + Styled DFA Transition Table + Symbol Table (Phase 4, linked to `id` transitions) |
| **Cell 5** | **Phase 5: Selected Parser Table** | Displays the conflict-free `ACTION` and `GOTO` parsing table for the selected parser. | Styled `ACTION`/`GOTO` Table + Symbol Table (Phase 5, linked to `id` shift actions) |
| **Cell 6** | **Phase 6: Parse Tree & Semantic Evaluation** | Silently runs the selected parser (no shift-reduce trace table) to build `ParseNode` tree, reports syntax errors with exact line/col `^` pointers, traverses tree to check `rakh`/`badal` semantics & division by zero, evaluates expressions, renders circular grey-node Graphviz PNG via `IPython.display.Image(dot.pipe(format="png"))`. | Program `dass` Output + Circular Parse Tree PNG + Final Evaluated Symbol Table |

---

## 4. Strict Formatting & UI Preferences

* **Tables:** Every table must use the shared `style_table(df, center_cols)` Pandas Styler:
  * Blue header background (`#4472C4`), white header text.
  * Solid dark cell borders (`1px solid #444`), `8px` padding.
  * **No row index column** (`hide(axis="index")`).
* **Grammar Display:** Textbook format only (`A → α | β`), **no** inline prose descriptions.
* **`FIRST & FOLLOW` Table:** Combined 3-column table (`Non-Terminal`, `First ( )`, `Follow ( )`), showing **only actual LHS non-terminals** (exclude augmented start symbol `P'` / `S'`).
* **No Shift-Reduce Trace Table:** Parsing executes silently in Phase 6 to go straight to the Parse Tree.
* **DFA Diagram:** Graphviz `box` with `style="rounded"`, green text (`#1B5E20`), grouped lookaheads (`A -> α • β, a|b`).
* **Parse Tree Diagram:** Graphviz `circle` nodes with `style="filled"`, `fillcolor="#D9D9D9"`, `arrowhead="none"` straight edges, top-down (`rankdir="TB"`).

---

## 5. Key Issues Encountered & Resolved

1. **Multi-line `input()` loop hanging in Colab:**
   * *Cause:* Pasting multi-line code into a single Google Colab `input()` box collapsed newlines into spaces on Line 1, leaving `END` as an unexpected `id` token at the end of Line 1 and opening a second `input()` box that waited indefinitely.
   * *Fix:* Replaced the `while True:` loop in Cell 1 with a **single `input()` call** plus regex cleanup:

     ```python
     raw_code = input("Enter your PunjabiLang code (e.g., rakh c = 25.0; rakh f = c * 1.8 + 32; dass f;): ").strip()
     USER_CODE = re.sub(r"[\s;]*\bEND\b[\s;]*$", "", raw_code, flags=re.IGNORECASE).strip()
     ```
2. **Parse Tree PNG not displaying reliably in Cell 6:**
   * *Fix:* Updated `render_visual_parse_tree()` to explicitly return `Image(dot.pipe(format="png"))` and call `display(...)` right before `render_symbol_table("PHASE 6 (FINAL)")`.
3. **Code Delivery Rule:** Always provide **full, copy-paste-ready cell blocks** rather than partial snippets when fixing a cell.