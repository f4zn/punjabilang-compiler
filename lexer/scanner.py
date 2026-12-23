"""Table-driven maximal-munch lexical scanner running on the followpos DFA.

Algorithm: Longest-match (maximal munch) DFA simulation with backup to the
last accepting state and keyword table lookup (Aho, Lam, Sethi, Ullman —
Dragon Book, 2nd ed., Section 3.4 & Section 3.7.4).
"""

from __future__ import annotations

from typing import Any

from core.errors import CompilerError, make_diagnostic
from core.symbol_table import build_lexical_snapshot
from core.tokens import KEYWORDS, Token, keyword_lookup
from lexer.followpos_dfa import LexerDFA, build_followpos_dfa
from lexer.regex_tree import classify_char


def _advance_position(text: str, line: int, column: int) -> tuple[int, int]:
    """Advance 1-based (line, column) over text (tab width = 1 column)."""
    for ch in text:
        if ch == "\n":
            line += 1
            column = 1
        else:
            column += 1
    return line, column


def scan(source: str, dfa: LexerDFA | None = None) -> dict[str, Any]:
    """Tokenize PunjabiLang source using the compiled followpos DFA.

    Reports ALL lexical errors without stopping at the first error.
    Returns a JSON-serialisable phase result dictionary.
    """
    if dfa is None:
        dfa = build_followpos_dfa()

    # Normalize CRLF line endings to LF before scanning.
    normalized = source.replace("\r\n", "\n")
    length = len(normalized)

    tokens: list[Token] = []
    errors: list[CompilerError] = []
    ignored_counts = {"ws": 0, "comment": 0}

    i = 0
    line = 1
    column = 1

    while i < length:
        state = dfa.start_state
        j = i
        last_accept_state: int | None = None
        last_accept_pos = i

        while j < length:
            cls = classify_char(normalized[j])
            next_state = dfa.transitions[state].get(cls)
            if next_state is None:
                break
            state = next_state
            j += 1
            if state in dfa.accepting:
                last_accept_state = state
                last_accept_pos = j

        if last_accept_state is not None:
            lexeme = normalized[i:last_accept_pos]
            kind = dfa.accepting[last_accept_state]
            category = dfa.accepting_categories[last_accept_state]

            if category == "ignored":
                ignored_counts[kind] = ignored_counts.get(kind, 0) + 1
            elif category == "error":
                # badnum is matched directly by the DFA via longest match.
                errors.append(
                    make_diagnostic(
                        "Lexical",
                        line,
                        column,
                        f"Invalid numeric literal '{lexeme}'.",
                        normalized,
                    )
                )
            elif kind == "id":
                terminal = keyword_lookup(lexeme)
                value: str | int | float | bool | None = None
                if terminal == "sach":
                    value = True
                elif terminal == "jhoot":
                    value = False
                elif terminal == "id":
                    value = lexeme
                tokens.append(
                    Token(
                        token_type=terminal,
                        lexeme=lexeme,
                        value=value,
                        line=line,
                        column=column,
                        accepting_state=last_accept_state,
                    )
                )
            elif kind == "int":
                tokens.append(
                    Token(
                        token_type="int",
                        lexeme=lexeme,
                        value=int(lexeme),
                        line=line,
                        column=column,
                        accepting_state=last_accept_state,
                    )
                )
            elif kind == "float":
                tokens.append(
                    Token(
                        token_type="float",
                        lexeme=lexeme,
                        value=float(lexeme),
                        line=line,
                        column=column,
                        accepting_state=last_accept_state,
                    )
                )
            elif kind == "string":
                tokens.append(
                    Token(
                        token_type="string",
                        lexeme=lexeme,
                        value=lexeme[1:-1],
                        line=line,
                        column=column,
                        accepting_state=last_accept_state,
                    )
                )
            else:
                tokens.append(
                    Token(
                        token_type=kind,
                        lexeme=lexeme,
                        value=None,
                        line=line,
                        column=column,
                        accepting_state=last_accept_state,
                    )
                )

            line, column = _advance_position(lexeme, line, column)
            i = last_accept_pos
            continue

        # No accepting state reached: emit exact diagnostic and recover.
        ch = normalized[i]
        if ch == '"':
            end = i + 1
            while end < length and normalized[end] != "\n":
                end += 1
            errors.append(
                make_diagnostic(
                    "Lexical",
                    line,
                    column,
                    "Unclosed string literal.",
                    normalized,
                )
            )
            bad_slice = normalized[i:end]
            line, column = _advance_position(bad_slice, line, column)
            i = end
        elif ch == "&":
            errors.append(
                make_diagnostic(
                    "Lexical",
                    line,
                    column,
                    "Unexpected '&' (did you mean '&&'?).",
                    normalized,
                )
            )
            line, column = _advance_position(ch, line, column)
            i += 1
        elif ch == "|":
            errors.append(
                make_diagnostic(
                    "Lexical",
                    line,
                    column,
                    "Unexpected '|' (did you mean '||'?).",
                    normalized,
                )
            )
            line, column = _advance_position(ch, line, column)
            i += 1
        elif ch == ".":
            errors.append(
                make_diagnostic(
                    "Lexical",
                    line,
                    column,
                    "Unexpected '.'.",
                    normalized,
                )
            )
            line, column = _advance_position(ch, line, column)
            i += 1
        else:
            errors.append(
                make_diagnostic(
                    "Lexical",
                    line,
                    column,
                    f"Unexpected character '{ch}'.",
                    normalized,
                )
            )
            line, column = _advance_position(ch, line, column)
            i += 1

    snapshot = build_lexical_snapshot(tokens)
    status = "failed" if errors else "passed"

    return {
        "phase": 1,
        "name": "Lexical",
        "status": status,
        "keywords": list(KEYWORDS),
        "tokens": [tok.to_dict() for tok in tokens],
        "errors": [err.to_dict() for err in errors],
        "warnings": [],
        "ignored": ignored_counts,
        "symbol_table": snapshot.to_dict(),
    }
