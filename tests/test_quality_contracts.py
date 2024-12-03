"""CLI contracts: exit codes, rendering, docs examples, and guard rails."""

import argparse
import ast
import json
import re
import shlex
from pathlib import Path

import pytest

from conftest import Cli
from ridgeward import (
    __version__,
    members,
    patients,
    safety,
    safety_inspections,
    safety_signs,
)
from ridgeward.cli import build_parser, main
from ridgeward.errors import NotFoundError
from ridgeward.render import render, render_record, render_table
from ridgeward.store import Store

REPO_ROOT = Path(__file__).parent.parent


def _documented_commands(path: Path) -> list[list[str]]:
    commands: list[list[str]] = []
    in_bash = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("```bash"):
            in_bash = True
        elif line.startswith("```"):
            in_bash = False
        elif in_bash and line.startswith("ridgeward "):
            commands.append(shlex.split(line)[1:])
    return commands


def _leaf_commands() -> dict[str, argparse.ArgumentParser]:
    leaves: dict[str, argparse.ArgumentParser] = {}

    def walk(parser: argparse.ArgumentParser, prefix: str) -> None:
        actions = [
            action for action in parser._actions if isinstance(action, argparse._SubParsersAction)
        ]
        if not actions:
            leaves[prefix] = parser
            return
        for action in actions:
            for name, sub_parser in action.choices.items():
                walk(sub_parser, f"{prefix} {name}".strip())

    walk(build_parser(), "")
    return leaves


def test_fractional_cents_refused_at_the_cli(cli: Cli) -> None:
    with pytest.raises(SystemExit) as excinfo:
        cli.run(
            "billing",
            "invoice-pay",
            "--invoice",
            "INV-01",
            "--amount-cents",
            "10.50",
            "--method",
            "card",
        )
    assert excinfo.value.code == 2


def test_listing_past_default_page_size_is_exhaustive(store: Store) -> None:
    for index in range(1, 251):
        members.create_member(
            store, "dispatch", code=f"M-{index:03d}", name=f"Member {index}", role="patroller"
        )
    default_page = members.list_members(store.conn)
    assert len(default_page) == 200
    everyone = members.list_members(store.conn, limit=1000)
    assert len(everyone) == 250
    assert everyone[0]["code"] == "M-001"
    assert everyone[-1]["code"] == "M-250"
    assert len({row["code"] for row in everyone}) == 250


def test_not_found_codes_are_stable_and_exit_1(store: Store) -> None:
    checks = [
        (lambda: safety.get_campaign(store.conn, "C-99"), "campaign_not_found"),
        (lambda: safety_signs.get_sign(store.conn, "S-99"), "sign_not_found"),
        (lambda: patients.get_patient(store.conn, "P-99"), "patient_not_found"),
    ]
    for call, expected_code in checks:
        with pytest.raises(NotFoundError) as excinfo:
            call()
        assert excinfo.value.code == expected_code
        assert excinfo.value.exit_code == 1


def test_empty_summaries_report_exact_zeros(store: Store) -> None:
    assert safety_inspections.overdue_signs(store.conn) == []
    summary = safety_inspections.safety_summary(store.conn)
    assert summary["campaigns_by_status"] == {}
    assert summary["signs_by_status"] == {}
    assert summary["overdue_inspections"] == []
    assert summary["needs_repair"] == []
    patient_summary = patients.patient_summary(store.conn)
    assert patient_summary["by_status"] == {}
    assert patient_summary["by_triage"] == {}


def test_render_edge_shapes() -> None:
    assert render_table([]) == "(no records)"
    assert render([], json_output=False) == "(no records)"
    assert render(None, json_output=False) == "-"
    assert render(True, json_output=False) == "yes"
    assert render({"a": None, "b": [1, 2], "c": {"d": False}}, json_output=False) == (
        "a  -\nb: 1, 2\nc:\n  d: no"
    )
    assert render_record({}) == ""
    assert json.loads(render({"b": 1, "a": 2}, json_output=True)) == {"a": 2, "b": 1}
    table = render_table([{"code": "T-01", "open": True}, {"code": "T-02", "open": None}])
    assert table.splitlines()[0].split() == ["code", "open"]
    assert "yes" in table and "-" in table


def test_readme_quickstart_runs_end_to_end(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET", "choose-a-long-secret")
    commands = _documented_commands(REPO_ROOT / "README.md")
    runnable = [argv for argv in commands if argv != ["--version"]]
    assert len(runnable) == 10
    exit_codes: list[int] = []
    for argv in runnable:
        code = main(["--db", str(tmp_path / "readme.db"), "--actor", "dispatch", *argv])
        capsys.readouterr()
        exit_codes.append(code)
    # The coverage report is the one negative answer, by design.
    assert exit_codes == [0, 0, 0, 0, 0, 0, 0, 0, 1, 0]


def test_runbook_morning_commands_run_on_fresh_database(zone_cli: Cli) -> None:
    for argv in (
        ("dashboard",),
        ("report", "equipment", "--within-days", "7"),
        ("report", "certs", "--within-days", "30"),
        ("observation", "list", "--kind", "avalanche", "--limit", "5"),
        ("closure", "list", "--status", "active"),
    ):
        code, _, err = zone_cli.run(*argv)
        assert code == 0, f"{argv}: {err}"


def test_every_leaf_command_is_documented() -> None:
    reference = (REPO_ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    undocumented = [leaf for leaf in _leaf_commands() if f"`{leaf}" not in reference]
    assert undocumented == []


def test_documented_flags_exist_in_the_parser() -> None:
    known: set[str] = set()
    for parser in [build_parser(), *_leaf_commands().values()]:
        for action in parser._actions:
            known.update(action.option_strings)
    documented: set[str] = set()
    for path in (REPO_ROOT / "docs").glob("*.md"):
        documented.update(re.findall(r"--[a-z][a-z0-9-]*", path.read_text(encoding="utf-8")))
    documented.update(re.findall(r"--[a-z][a-z0-9-]*", (REPO_ROOT / "README.md").read_text()))
    # Flags of other tools named in prose (uv sync --locked --extra dev).
    documented -= {"--locked", "--extra"}
    assert documented <= known, f"documented but unparsed: {sorted(documented - known)}"


def test_no_function_local_imports_in_source() -> None:
    offenders: list[str] = []
    for source in sorted((REPO_ROOT / "src" / "ridgeward").glob("*.py")):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for child in ast.walk(node):
                    if isinstance(child, (ast.Import, ast.ImportFrom)):
                        offenders.append(f"{source.name}:{node.name}")
    assert offenders == []


def test_version_has_one_source_of_truth() -> None:
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version = "([^"]+)"', pyproject, flags=re.MULTILINE)
    assert match is not None
    assert match.group(1) == __version__
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## [{__version__}]" in changelog or "## [Unreleased]" in changelog
