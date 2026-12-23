"""Structured compiler diagnostics and closest-identifier suggestion.

Algorithm: Source-line caret pointer diagnostics paired with Wagner–Fischer
dynamic programming for Levenshtein edit distance (Wagner & Fischer, 1974).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CompilerError:
    """A single phase diagnostic (error or warning) with caret pointer."""

    phase: str
    line: int
    column: int
    message: str
    source_line: str
    pointer: str
    expected: list[str] | None = None
    suggestion: str | None = None
    severity: str = "error"
    hint: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dictionary representation."""
        return {
            "phase": self.phase,
            "severity": self.severity,
            "line": self.line,
            "column": self.column,
            "message": self.message,
            "source_line": self.source_line,
            "pointer": self.pointer,
            "expected": self.expected,
            "suggestion": self.suggestion,
            "hint": self.hint,
        }

    def format_text(self) -> str:
        """Format the diagnostic as plain text with a ^ pointer line."""
        header = f"[{self.phase} {self.severity.title()}] Line {self.line}, Col {self.column}: {self.message}"
        lines = [header, f"  {self.source_line}", f"  {self.pointer}"]
        if self.expected:
            lines.append(f"  Expected: {', '.join(self.expected)}")
        if self.hint:
            lines.append(f"  Hint: {self.hint['message']}")
        if self.suggestion:
            lines.append(f"  Did you mean '{self.suggestion}'?")
        return "\n".join(lines)


def get_source_line(source: str, line: int) -> str:
    """Return the 1-based line from source (with CRLF normalized to LF)."""
    normalized = source.replace("\r\n", "\n")
    lines = normalized.split("\n")
    if 1 <= line <= len(lines):
        return lines[line - 1]
    return ""


def make_diagnostic(
    phase: str,
    line: int,
    column: int,
    message: str,
    source: str,
    *,
    expected: list[str] | None = None,
    suggestion: str | None = None,
    severity: str = "error",
    hint: dict[str, Any] | None = None,
) -> CompilerError:
    """Build a CompilerError with the matching source line and ^ pointer."""
    source_line = get_source_line(source, line)
    pointer = " " * max(column - 1, 0) + "^"
    return CompilerError(
        phase=phase,
        line=line,
        column=column,
        message=message,
        source_line=source_line,
        pointer=pointer,
        expected=expected,
        suggestion=suggestion,
        severity=severity,
        hint=hint,
    )


def levenshtein_distance(a: str, b: str) -> int:
    """Compute Levenshtein edit distance using Wagner–Fischer DP."""
    m, n = len(a), len(b)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(m + 1):
        dp[i][0] = i
    for j in range(n + 1):
        dp[0][j] = j

    for i in range(1, m + 1):
        for j in range(1, n + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            dp[i][j] = min(
                dp[i - 1][j] + 1,      # deletion
                dp[i][j - 1] + 1,      # insertion
                dp[i - 1][j - 1] + cost,  # substitution
            )
    return dp[m][n]


def suggest_closest_name(
    target: str,
    candidates: Iterable[str],
    max_distance: int = 2,
) -> str | None:
    """Return the closest candidate within max_distance, or None."""
    best_name: str | None = None
    best_dist = max_distance + 1

    for name in sorted(set(candidates)):
        if name == target:
            continue
        dist = levenshtein_distance(target, name)
        if dist < best_dist:
            best_dist = dist
            best_name = name

    return best_name if best_dist <= max_distance else None
