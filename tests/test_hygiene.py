"""Tracked-tree hygiene guard.

Fails if internal notes, secrets, caches, or build artifacts ever enter
the tracked tree. Runs against ``git ls-files`` when available and falls
back to scanning the working tree in exported source archives.
"""

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent

FORBIDDEN_NAMES = {
    "STATE.md",
    "TODO.md",
    "PLAN.md",
    "NOTES.md",
    "SCRATCH.md",
    ".env",
    ".DS_Store",
}
FORBIDDEN_SUFFIXES = (".log", ".db", ".sqlite", ".sqlite3", ".swp", ".swo", "~")
FORBIDDEN_PARTS = {"__pycache__", ".pytest_cache", ".flake8_cache", ".mypy_cache", "htmlcov"}


def _tracked_files() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    )
    if result.returncode == 0:
        return result.stdout.splitlines()
    return [
        str(path.relative_to(REPO_ROOT))
        for path in REPO_ROOT.rglob("*")
        if path.is_file() and ".git" not in path.parts
    ]


def test_no_internal_or_secret_files_tracked() -> None:
    offenders: list[str] = []
    for relative in _tracked_files():
        path = Path(relative)
        forbidden = (
            path.name in FORBIDDEN_NAMES
            or (path.name.startswith(".env.") and path.name != ".env.example")
            or relative.endswith(FORBIDDEN_SUFFIXES)
            or bool(FORBIDDEN_PARTS.intersection(path.parts))
        )
        if forbidden:
            offenders.append(relative)
    assert offenders == []


def test_no_todo_markers_in_source() -> None:
    offenders: list[str] = []
    for source in (REPO_ROOT / "src").rglob("*.py"):
        text = source.read_text(encoding="utf-8")
        for marker in ("TODO", "FIXME", "XXX"):
            if marker in text:
                offenders.append(f"{source.name}: {marker}")
    assert offenders == []


def test_no_bare_asserts_in_source() -> None:
    """Production narrowing must survive ``python -O``.

    records.dict_list states the rule; this pins it tree-wide so a
    bare assert cannot creep back into a report or register.
    """
    import ast

    offenders = []
    for source in (REPO_ROOT / "src").rglob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                offenders.append(f"{source.name}:{node.lineno}")
    assert offenders == []
