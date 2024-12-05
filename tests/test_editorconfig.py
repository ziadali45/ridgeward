"""The .editorconfig whitespace contract, enforced on the tracked tree.

Editors honour the config; this guard is what keeps a file edited
without one from quietly breaking the contract (CRLF endings, missing
final newline, trailing whitespace) in a way diffs hide.
"""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def tracked_text_files() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    files = []
    for name in out.splitlines():
        path = ROOT / name
        if path.is_file() and b"\0" not in path.read_bytes():
            files.append(path)
    return files


def test_editorconfig_declares_the_contract() -> None:
    config = (ROOT / ".editorconfig").read_text(encoding="utf-8")
    for rule in (
        "root = true",
        "charset = utf-8",
        "end_of_line = lf",
        "insert_final_newline = true",
        "trim_trailing_whitespace = true",
    ):
        assert rule in config


def test_tracked_files_follow_the_contract() -> None:
    violations: list[str] = []
    for path in tracked_text_files():
        data = path.read_bytes()
        rel = path.relative_to(ROOT)
        if data and not data.endswith(b"\n"):
            violations.append(f"{rel}: missing final newline")
        if b"\r\n" in data:
            violations.append(f"{rel}: CRLF line endings")
        for number, line in enumerate(data.split(b"\n"), start=1):
            if line != line.rstrip():
                violations.append(f"{rel}:{number}: trailing whitespace")
                break
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            violations.append(f"{rel}: not valid UTF-8")
    assert violations == []
