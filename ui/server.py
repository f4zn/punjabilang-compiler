"""Thin FastAPI server exposing cached compiler artefacts and program execution.

Algorithm: Client-server presentation architecture delegating all compilation
to the two-stage pipeline in pipeline.py.
"""

from __future__ import annotations

from pathlib import Path
from functools import lru_cache
import sys
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.tokens import KEYWORDS
from icg.guided import emit_unpatched, generate_guided_icg, listing
from icg.dag import build_dags
from icg.tac import generate_tac
from parser.guided import analyze_syntax
from semantic.guided import analyze_selected
from pipeline import get_static_artifacts, run_program, tokenize_program

EXAMPLES_DIR = ROOT_DIR / "examples"
STATIC_DIR = Path(__file__).resolve().parent / "static"

DEFAULT_EXAMPLE = "chai_naan.punj"


def _format_ui_float(value: float) -> str:
    """Format presentation-only float values with at least one decimal."""
    rounded = round(float(value), 4)
    text = f"{rounded:.4f}".rstrip("0")
    if text.endswith("."):
        text += "0"
    return "0.0" if text == "-0.0" else text


def _format_ui_floats(value: Any) -> Any:
    """Recursively format floats before serializing UI response payloads."""
    if isinstance(value, float):
        return _format_ui_float(value)
    if isinstance(value, dict):
        return {key: _format_ui_floats(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_format_ui_floats(item) for item in value]
    if isinstance(value, tuple):
        return [_format_ui_floats(item) for item in value]
    return value


def _char_class(ch: str) -> str:
    if ("A" <= ch <= "Z") or ("a" <= ch <= "z") or ch == "_":
        return "LETTER"
    if "0" <= ch <= "9":
        return "DIGIT"
    if ch == ".":
        return "DOT"
    if ch == '"':
        return "QUOTE"
    if ch == "/":
        return "SLASH"
    if ch == "\n":
        return "NEWLINE"
    if ch in (" ", "\t", "\r"):
        return "WS"
    mapping = {
        "=": "EQ", "!": "BANG", "<": "LT", ">": "GT", "&": "AMP",
        "|": "PIPE", "+": "PLUS", "-": "MINUS", "*": "STAR",
        "%": "PERCENT", "(": "LPAREN", ")": "RPAREN",
        "{": "LBRACE", "}": "RBRACE", ";": "SEMI",
    }
    return mapping.get(ch, "OTHER")


def _add_lexer_usage(payload: dict[str, Any], code: str) -> dict[str, Any]:
    dfa = payload.get("lexer_dfa")
    if not isinstance(dfa, dict):
        return payload
    start = dfa.get("start_state", 0)
    transitions: dict[str, dict[str, int]] = {}
    for state_row in dfa.get("states", []):
        transitions[str(state_row["state"])] = state_row.get("transitions", {})
    used_states = {start}
    used_edges: dict[str, str] = {}
    i = 0
    normalized = code.replace("\r\n", "\n")
    while i < len(normalized):
        state = start
        j = i
        last_accept_pos = i
        while j < len(normalized):
            cls = _char_class(normalized[j])
            next_state = transitions.get(str(state), {}).get(cls)
            if next_state is None:
                break
            used_states.add(int(next_state))
            key = f"{state}->{next_state}"
            label = used_edges.setdefault(key, cls)
            if cls not in used_edges[key]:
                used_edges[key] = f"{used_edges[key]},{cls}"
            state = int(next_state)
            j += 1
        i = j if j > i else i + 1
    payload["used_lexer_states"] = sorted(used_states)
    payload["used_lexer_edges"] = [
        {"from": int(key.split("->")[0]), "to": int(key.split("->")[1]), "labels": labels.split(",")}
        for key, labels in used_edges.items()
    ]
    return payload

EXAMPLE_ORDER: tuple[str, ...] = (
    "chai_naan.punj",
    "garmi.punj",
    "loop.punj",
    "faisla.punj",
    "scope.punj",
    "murabba.punj",
    "error_lexical.punj",
    "error_syntax.punj",
    "error_semantic.punj",
    "error_runtime.punj",
)

EXAMPLE_LABELS: dict[str, str] = {
    "chai_naan.punj": "chai_naan.punj — Bill split (57.5)",
    "garmi.punj": "garmi.punj — Celsius to Fahrenheit (77.0)",
    "loop.punj": "loop.punj — dohra loop (kul & wari)",
    "faisla.punj": "faisla.punj — vekh / warna vekh / warna",
    "scope.punj": "scope.punj — Block scoping & shadowing",
    "error_lexical.punj": "error_lexical.punj — Lexical errors",
    "error_syntax.punj": "error_syntax.punj — Syntax error (missing ;)",
    "error_semantic.punj": "error_semantic.punj — Semantic errors",
    "error_runtime.punj": "error_runtime.punj — Runtime error (div by 0)",
}

app = FastAPI(title="PunjabiLang Compiler Front-End")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class RunRequest(BaseModel):
    code: str


@app.get("/")
def serve_index() -> FileResponse:
    """Serve the offline single-page UI."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/keywords")
def keywords() -> dict[str, Any]:
    return {"keywords": list(KEYWORDS)}


@app.post("/api/tokenize")
def tokenize(req: RunRequest) -> dict[str, Any]:
    return _format_ui_floats(tokenize_program(req.code))


class SemanticRequest(RunRequest):
    parser: str


# Both routes share the same immutable parser results, including the selected tree.
program_parsers = lru_cache(maxsize=4)(analyze_syntax)


@lru_cache(maxsize=4)
def selected_semantics(code: str, name: str):
    parser = program_parsers(code).get("parsers", {}).get(name, {})
    run = parser.get("run", {})
    if run.get("status") != "passed" or parser.get("conflict_count"):
        raise HTTPException(422, "Choose a parser that accepted this program.")
    return analyze_selected(code, name, run)


@app.post("/api/semantic")
def semantic(req: SemanticRequest):
    result = selected_semantics(req.code, req.parser)
    payload = {key: value for key, value in result.items() if key != "annotated_ast"}
    if not result["errors"]:
        code, _, pending = emit_unpatched(result["annotated_ast"])
        payload["has_jumps"] = bool(pending)
        payload["tac"] = listing(code)
    return payload


def checked_ast(req: SemanticRequest):
    result = selected_semantics(req.code, req.parser)
    if result["errors"]:
        raise HTTPException(422, "Fix semantic errors before generating intermediate code.")
    return result["annotated_ast"]


@app.post("/api/icg")
def icg(req: SemanticRequest):
    return generate_guided_icg(checked_ast(req))


@app.post("/api/icg/ast")
@app.post("/api/semantic/ast")
def icg_ast(req: SemanticRequest):
    return checked_ast(req)


@app.post("/api/icg/dag")
def icg_dag(req: SemanticRequest):
    return build_dags(generate_tac(checked_ast(req)))["blocks"]


@app.post("/api/syntax")
def syntax(req: RunRequest) -> dict[str, Any]:
    return _format_ui_floats(program_parsers(req.code))


@app.get("/api/static")
def api_static() -> dict[str, Any]:
    """Return cached static build artefacts (lexer DFA, grammar, parsers)."""
    return _format_ui_floats(get_static_artifacts())


@app.get("/api/examples")
def api_examples() -> dict[str, Any]:
    """List available .punj example files in deterministic display order."""
    available = {p.name for p in EXAMPLES_DIR.glob("*.punj") if p.is_file()}
    ordered = [name for name in EXAMPLE_ORDER if name in available]
    extras = sorted(available - set(ordered))
    names = ordered + extras
    return {
        "default": DEFAULT_EXAMPLE if DEFAULT_EXAMPLE in available else (names[0] if names else None),
        "examples": [
            {"name": name, "label": EXAMPLE_LABELS.get(name, name)}
            for name in names
        ],
    }


@app.get("/api/examples/{filename}")
def api_example_content(filename: str) -> dict[str, str]:
    """Return the source text of a single .punj example file safely."""
    if Path(filename).name != filename or not filename.endswith(".punj"):
        raise HTTPException(status_code=400, detail="Invalid example filename.")
    target = (EXAMPLES_DIR / filename).resolve()
    if target.parent != EXAMPLES_DIR.resolve() or not target.is_file():
        raise HTTPException(status_code=404, detail="Example not found.")
    return {
        "name": filename,
        "code": target.read_text(encoding="utf-8"),
    }


@app.post("/api/run")
def api_run(req: RunRequest) -> dict[str, Any]:
    """Run the per-program PunjabiLang compiler pipeline and return JSON."""
    payload = _format_ui_floats(run_program(req.code))
    _add_lexer_usage(payload["phases"][0], req.code)
    return payload
