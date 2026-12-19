"""Evaluation | Enforce source documentation, core boundaries and phase records."""

import ast
import re
from pathlib import Path


def test_source():
    """Require module headers and public documentation, rejecting provider imports in core."""
    for root in ("src", "tests", "infra", "lab"):
        for path in Path(root).rglob("*.py"):
            tree = ast.parse(path.read_text())
            assert ast.get_docstring(tree) and tree.body[0].lineno == 1, path
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    if not node.name.startswith("_"):
                        assert ast.get_docstring(node), (path, node.name)
                if "core" in path.parts and isinstance(node, (ast.Import, ast.ImportFrom)):
                    names = [node.module] if isinstance(node, ast.ImportFrom) else [n.name for n in node.names]
                    assert all(name.split(".")[0] in {"contracts", "typing", "pydantic", "ports", "policy", "verification", "dataclasses"} for name in names)


def test_records():
    """Check authored headers, Phase 1 tags, linked local files and documented Make targets."""
    make = Path("Makefile").read_text()
    for path in ("Makefile", "pyproject.toml", ".github/workflows/check.yml", ".gitignore", ".env.example"):
        assert Path(path).read_text().startswith("# "), path
    for path in [*Path(".").glob("*.md"), *Path("docs").rglob("*.md")]:
        if path.name == "FestiveOps-Master-Implementation-Plan.md":
            continue
        content = path.read_text()
        assert content.startswith("<!--") and re.search(r"Phase [123]", content), path
        for link in re.findall(r"\]\(([^)]+)\)", content):
            if not link.startswith("https://"):
                assert (path.parent / link).is_file(), link
        for command in re.findall(r"\bmake ([a-z][a-z0-9-]*)", content):
            assert any(command in line.split(":")[0].split() for line in make.splitlines() if ":" in line and not line.startswith(".")), command
