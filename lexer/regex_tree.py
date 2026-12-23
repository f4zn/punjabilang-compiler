"""Regular-expression augmented syntax tree and followpos computation.

Algorithm: Direct RE-to-DFA syntax tree annotations — nullable, firstpos,
lastpos, and followpos over disjoint character classes (Aho, Lam, Sethi,
Ullman — Dragon Book, 2nd ed., Section 3.9.2–3.9.4, Algorithm 3.36).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Pairwise-disjoint character classes partitioning ALL Unicode characters.
CHAR_CLASSES: tuple[str, ...] = (
    "LETTER",   # ASCII A-Z, a-z, _
    "DIGIT",    # ASCII 0-9
    "DOT",      # .
    "QUOTE",    # "
    "SLASH",    # /
    "NEWLINE",  # \n
    "WS",       # space, \t, \r
    "EQ",       # =
    "BANG",     # !
    "LT",       # <
    "GT",       # >
    "AMP",      # &
    "PIPE",     # |
    "PLUS",     # +
    "MINUS",    # -
    "STAR",     # *
    "PERCENT",  # %
    "LPAREN",   # (
    "RPAREN",   # )
    "LBRACE",   # {
    "RBRACE",   # }
    "SEMI",     # ;
    "OTHER",    # every other Unicode character
)

SINGLE_CHAR_CLASS: dict[str, str] = {
    ".": "DOT",
    '"': "QUOTE",
    "/": "SLASH",
    "\n": "NEWLINE",
    " ": "WS",
    "\t": "WS",
    "\r": "WS",
    "=": "EQ",
    "!": "BANG",
    "<": "LT",
    ">": "GT",
    "&": "AMP",
    "|": "PIPE",
    "+": "PLUS",
    "-": "MINUS",
    "*": "STAR",
    "%": "PERCENT",
    "(": "LPAREN",
    ")": "RPAREN",
    "{": "LBRACE",
    "}": "RBRACE",
    ";": "SEMI",
}

CHAR_CLASS_DESCRIPTIONS: dict[str, str] = {
    "LETTER": "A-Z, a-z, _ (ASCII)",
    "DIGIT": "0-9 (ASCII)",
    "DOT": ".",
    "QUOTE": '"',
    "SLASH": "/",
    "NEWLINE": "\\n",
    "WS": "space, \\t, \\r",
    "EQ": "=",
    "BANG": "!",
    "LT": "<",
    "GT": ">",
    "AMP": "&",
    "PIPE": "|",
    "PLUS": "+",
    "MINUS": "-",
    "STAR": "*",
    "PERCENT": "%",
    "LPAREN": "(",
    "RPAREN": ")",
    "LBRACE": "{",
    "RBRACE": "}",
    "SEMI": ";",
    "OTHER": "any other Unicode character",
}

STR_CHAR_CLASSES: tuple[str, ...] = tuple(
    c for c in CHAR_CLASSES if c not in ("QUOTE", "NEWLINE")
)
COMMENT_CHAR_CLASSES: tuple[str, ...] = tuple(
    c for c in CHAR_CLASSES if c != "NEWLINE"
)


def classify_char(ch: str) -> str:
    """Map a single Unicode character to its unique disjoint character class."""
    if ("A" <= ch <= "Z") or ("a" <= ch <= "z") or ch == "_":
        return "LETTER"
    if "0" <= ch <= "9":
        return "DIGIT"
    return SINGLE_CHAR_CLASS.get(ch, "OTHER")


@dataclass
class RegexNode:
    """Base node in an augmented regular-expression syntax tree."""

    nullable: bool = False
    firstpos: set[int] = field(default_factory=set)
    lastpos: set[int] = field(default_factory=set)


@dataclass
class LeafNode(RegexNode):
    """Leaf node matching either a disjoint character class or an endmarker."""

    symbol: str = ""
    position: int = 0
    is_endmarker: bool = False
    token_kind: str | None = None
    priority: int | None = None


@dataclass
class ConcatNode(RegexNode):
    """Concatenation node: left · right."""

    left: RegexNode | None = None
    right: RegexNode | None = None


@dataclass
class OrNode(RegexNode):
    """Alternation node: left | right."""

    left: RegexNode | None = None
    right: RegexNode | None = None


@dataclass
class StarNode(RegexNode):
    """Kleene star node: child*."""

    child: RegexNode | None = None


@dataclass
class PlusNode(RegexNode):
    """Positive closure node: child+ (direct equivalent of child · child*)."""

    child: RegexNode | None = None


@dataclass(frozen=True)
class TokenRule:
    """Display metadata for one token/pattern rule included in the lexer DFA."""

    token_kind: str
    display_regex: str
    category: str  # "token" | "ignored" | "error"
    priority: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "token_kind": self.token_kind,
            "display_regex": self.display_regex,
            "category": self.category,
            "priority": self.priority,
        }


class PositionAllocator:
    """Assigns unique 1-based positions to every syntax-tree leaf."""

    def __init__(self) -> None:
        self._next = 1
        self.pos_to_symbol: dict[int, str] = {}
        self.pos_to_endmarker: dict[int, tuple[str, int]] = {}
        self.pos_to_owner: dict[int, str] = {}

    def leaf(self, symbol: str, owner: str) -> LeafNode:
        pos = self._next
        self._next += 1
        self.pos_to_symbol[pos] = symbol
        self.pos_to_owner[pos] = owner
        return LeafNode(symbol=symbol, position=pos)

    def endmarker(self, token_kind: str, priority: int) -> LeafNode:
        pos = self._next
        self._next += 1
        sym = f"#{token_kind}"
        self.pos_to_symbol[pos] = sym
        self.pos_to_endmarker[pos] = (token_kind, priority)
        self.pos_to_owner[pos] = token_kind
        return LeafNode(
            symbol=sym,
            position=pos,
            is_endmarker=True,
            token_kind=token_kind,
            priority=priority,
        )


def _concat_all(nodes: list[RegexNode]) -> RegexNode:
    acc = nodes[0]
    for node in nodes[1:]:
        acc = ConcatNode(left=acc, right=node)
    return acc


def _or_all(nodes: list[RegexNode]) -> RegexNode:
    acc = nodes[0]
    for node in nodes[1:]:
        acc = OrNode(left=acc, right=node)
    return acc


def _class_union(alloc: PositionAllocator, classes: tuple[str, ...], owner: str) -> RegexNode:
    return _or_all([alloc.leaf(c, owner) for c in classes])


@dataclass
class AugmentedRegexTree:
    """Complete augmented RE syntax tree with computed followpos table."""

    root: RegexNode
    rules: list[TokenRule]
    pos_to_symbol: dict[int, str]
    pos_to_owner: dict[int, str]
    pos_to_endmarker: dict[int, tuple[str, int]]
    followpos: dict[int, set[int]]

    def followpos_table(self) -> list[dict[str, Any]]:
        """Return a JSON-serialisable followpos table ordered by position."""
        rows: list[dict[str, Any]] = []
        for pos in sorted(self.pos_to_symbol):
            rows.append(
                {
                    "position": pos,
                    "symbol": self.pos_to_symbol[pos],
                    "rule": self.pos_to_owner[pos],
                    "is_endmarker": pos in self.pos_to_endmarker,
                    "followpos": sorted(self.followpos.get(pos, set())),
                }
            )
        return rows

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-serialisable summary of character classes, REs, and followpos."""
        return {
            "char_classes": [
                {"name": cls, "description": CHAR_CLASS_DESCRIPTIONS[cls]}
                for cls in CHAR_CLASSES
            ],
            "token_res": [rule.to_dict() for rule in self.rules],
            "root_firstpos": sorted(self.root.firstpos),
            "root_nullable": self.root.nullable,
            "followpos_table": self.followpos_table(),
        }


def _annotate(node: RegexNode, followpos: dict[int, set[int]]) -> None:
    """Post-order pass computing nullable, firstpos, lastpos, and followpos."""
    if isinstance(node, LeafNode):
        node.nullable = False
        node.firstpos = {node.position}
        node.lastpos = {node.position}
        followpos.setdefault(node.position, set())
        return

    if isinstance(node, OrNode):
        assert node.left is not None and node.right is not None
        _annotate(node.left, followpos)
        _annotate(node.right, followpos)
        node.nullable = node.left.nullable or node.right.nullable
        node.firstpos = node.left.firstpos | node.right.firstpos
        node.lastpos = node.left.lastpos | node.right.lastpos
        return

    if isinstance(node, ConcatNode):
        assert node.left is not None and node.right is not None
        _annotate(node.left, followpos)
        _annotate(node.right, followpos)
        node.nullable = node.left.nullable and node.right.nullable
        node.firstpos = (
            node.left.firstpos | node.right.firstpos
            if node.left.nullable
            else set(node.left.firstpos)
        )
        node.lastpos = (
            node.left.lastpos | node.right.lastpos
            if node.right.nullable
            else set(node.right.lastpos)
        )
        for i in node.left.lastpos:
            followpos[i] |= node.right.firstpos
        return

    if isinstance(node, StarNode):
        assert node.child is not None
        _annotate(node.child, followpos)
        node.nullable = True
        node.firstpos = set(node.child.firstpos)
        node.lastpos = set(node.child.lastpos)
        for i in node.lastpos:
            followpos[i] |= node.firstpos
        return

    if isinstance(node, PlusNode):
        assert node.child is not None
        _annotate(node.child, followpos)
        node.nullable = node.child.nullable
        node.firstpos = set(node.child.firstpos)
        node.lastpos = set(node.child.lastpos)
        for i in node.lastpos:
            followpos[i] |= node.firstpos
        return

    raise TypeError(f"Unsupported regex AST node: {type(node).__name__}")


def _build_rule_specs(
    alloc: PositionAllocator,
) -> tuple[list[TokenRule], list[RegexNode]]:
    """Build the ordered list of augmented token RE branches."""
    rules: list[TokenRule] = []
    branches: list[RegexNode] = []

    def add(kind: str, display: str, category: str, expr: RegexNode) -> None:
        priority = len(rules)
        rules.append(TokenRule(kind, display, category, priority))
        branches.append(ConcatNode(left=expr, right=alloc.endmarker(kind, priority)))

    # 1. Ignored: whitespace and single-line comments (Unicode allowed in comments)
    add(
        "ws",
        "(WS | NEWLINE)+",
        "ignored",
        PlusNode(child=_or_all([alloc.leaf("WS", "ws"), alloc.leaf("NEWLINE", "ws")])),
    )
    add(
        "comment",
        "// (Σ \\ {NEWLINE})*",
        "ignored",
        _concat_all(
            [
                alloc.leaf("SLASH", "comment"),
                alloc.leaf("SLASH", "comment"),
                StarNode(child=_class_union(alloc, COMMENT_CHAR_CLASSES, "comment")),
            ]
        ),
    )

    # 2. String literal: single line, no escapes, Unicode allowed
    add(
        "string",
        '" (Σ \\ {QUOTE, NEWLINE})* "',
        "token",
        _concat_all(
            [
                alloc.leaf("QUOTE", "string"),
                StarNode(child=_class_union(alloc, STR_CHAR_CLASSES, "string")),
                alloc.leaf("QUOTE", "string"),
            ]
        ),
    )

    # 3. Error pattern: badnum (must sit in the DFA for longest-match rejection)
    badnum_int = _concat_all(
        [
            PlusNode(child=alloc.leaf("DIGIT", "badnum")),
            alloc.leaf("LETTER", "badnum"),
            StarNode(
                child=_or_all(
                    [alloc.leaf("LETTER", "badnum"), alloc.leaf("DIGIT", "badnum")]
                )
            ),
        ]
    )
    badnum_float = _concat_all(
        [
            PlusNode(child=alloc.leaf("DIGIT", "badnum")),
            alloc.leaf("DOT", "badnum"),
            PlusNode(child=alloc.leaf("DIGIT", "badnum")),
            alloc.leaf("LETTER", "badnum"),
            StarNode(
                child=_or_all(
                    [alloc.leaf("LETTER", "badnum"), alloc.leaf("DIGIT", "badnum")]
                )
            ),
        ]
    )
    add(
        "badnum",
        "DIGIT+ LETTER (LETTER | DIGIT)* | DIGIT+ DOT DIGIT+ LETTER (LETTER | DIGIT)*",
        "error",
        OrNode(left=badnum_int, right=badnum_float),
    )

    # 4. Numbers and identifiers (keywords resolved after id scan)
    add(
        "float",
        "DIGIT+ DOT DIGIT+",
        "token",
        _concat_all(
            [
                PlusNode(child=alloc.leaf("DIGIT", "float")),
                alloc.leaf("DOT", "float"),
                PlusNode(child=alloc.leaf("DIGIT", "float")),
            ]
        ),
    )
    add("int", "DIGIT+", "token", PlusNode(child=alloc.leaf("DIGIT", "int")))
    add(
        "id",
        "LETTER (LETTER | DIGIT)*",
        "token",
        ConcatNode(
            left=alloc.leaf("LETTER", "id"),
            right=StarNode(
                child=_or_all([alloc.leaf("LETTER", "id"), alloc.leaf("DIGIT", "id")])
            ),
        ),
    )

    # 5. Two-character operators
    two_char_ops: tuple[tuple[str, str, str], ...] = (
        ("==", "EQ", "EQ"),
        ("!=", "BANG", "EQ"),
        ("<=", "LT", "EQ"),
        (">=", "GT", "EQ"),
        ("&&", "AMP", "AMP"),
        ("||", "PIPE", "PIPE"),
    )
    for tok, c1, c2 in two_char_ops:
        add(
            tok,
            f"{c1} {c2}",
            "token",
            ConcatNode(left=alloc.leaf(c1, tok), right=alloc.leaf(c2, tok)),
        )

    # 6. Single-character operators and delimiters
    one_char_tokens: tuple[tuple[str, str], ...] = (
        ("=", "EQ"),
        ("+", "PLUS"),
        ("-", "MINUS"),
        ("*", "STAR"),
        ("/", "SLASH"),
        ("%", "PERCENT"),
        ("<", "LT"),
        (">", "GT"),
        ("!", "BANG"),
        ("(", "LPAREN"),
        (")", "RPAREN"),
        ("{", "LBRACE"),
        ("}", "RBRACE"),
        (";", "SEMI"),
    )
    for tok, cls in one_char_tokens:
        add(tok, cls, "token", alloc.leaf(cls, tok))

    return rules, branches


def build_lexer_regex_tree() -> AugmentedRegexTree:
    """Build the augmented RE syntax tree and compute followpos for PunjabiLang."""
    alloc = PositionAllocator()
    rules, branches = _build_rule_specs(alloc)
    root = _or_all(branches)
    followpos: dict[int, set[int]] = {}
    _annotate(root, followpos)
    return AugmentedRegexTree(
        root=root,
        rules=rules,
        pos_to_symbol=alloc.pos_to_symbol,
        pos_to_owner=alloc.pos_to_owner,
        pos_to_endmarker=alloc.pos_to_endmarker,
        followpos=followpos,
    )
