"""Thin FastAPI server exposing cached compiler artefacts and program execution.

Algorithm: Client-server presentation architecture delegating all compilation
to the two-stage pipeline in pipeline.py.
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from pipeline import get_static_artifacts, run_program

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

EXAMPLE_ORDER: tuple[str, ...] = (
    "chai_naan.punj",
    "garmi.punj",
    "loop.punj",
    "faisla.punj",
    "scope.punj",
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
    return _format_ui_floats(run_program(req.code))
