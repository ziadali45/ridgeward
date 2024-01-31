"""CLI contract: exit codes, actor requirement, audit, text output."""

import argparse
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import Cli, answer, seed_member
from ridgeward import __version__
from ridgeward.cli import build_parser, main


def test_mutation_requires_actor(cli: Cli) -> None:
    assert (
        cli.validation_error("member", "add", "M-01", "--name", "Ana", "--role", "lead", actor=None)
        == "actor_required"
    )
    # Reads do not require an actor.
    payload = answer(cli, 0, "member", "list", actor=None)
    assert payload == []


def test_audit_trail_records_mutations(zone_cli: Cli) -> None:
    seed_member(zone_cli, certs=())
    zone_cli.ok("zone", "status", "T-01", "hold")
    entries = zone_cli.ok("audit", "list")
    actions = [(entry["entity"], entry["action"], entry["actor"]) for entry in entries]
    assert actions == [
        ("zone", "status", "dispatch"),
        ("member", "create", "dispatch"),
        ("zone", "create", "dispatch"),
        ("actor_credential", "create", "dispatch"),
    ]
    zone_entries = zone_cli.ok("audit", "list", "--entity", "zone")
    assert len(zone_entries) == 2
    assert zone_entries[0]["detail"] == {"code": "T-01", "from": "open", "to": "hold"}


def test_uninitialized_database_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--db", str(tmp_path / "nope.db"), "--json", "member", "list"])
    captured = capsys.readouterr()
    assert code == 2
    assert json.loads(captured.err)["error"] == "database_not_initialized"


def test_database_file_permissions(cli: Cli) -> None:
    mode = stat.S_IMODE(cli.db_path.stat().st_mode)
    assert mode == 0o600


def test_text_output_tables(zone_cli: Cli) -> None:
    code, out, _ = zone_cli.run("zone", "list")
    assert code == 0
    assert "code" in out
    assert "T-01" in out
    code, out, _ = zone_cli.run("member", "list")
    assert code == 0
    assert out.strip() == "(no records)"


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    assert capsys.readouterr().out.strip() == f"ridgeward {__version__}"


def test_usage_error_exit_2(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["member", "add", "M-01"])  # missing required --name/--role
    assert excinfo.value.code == 2


def test_leaf_command_count() -> None:
    parser = build_parser()
    leaves: list[str] = []

    def walk(current: argparse.ArgumentParser, prefix: str) -> None:
        actions = [
            action for action in current._actions if isinstance(action, argparse._SubParsersAction)
        ]
        if not actions:
            leaves.append(prefix)
            return
        for action in actions:
            for name, sub_parser in action.choices.items():
                walk(sub_parser, f"{prefix} {name}".strip())

    walk(parser, "")
    assert len(leaves) == 898
    assert "shift assign" in leaves
    assert "report coverage" in leaves
    assert "terrain readiness" in leaves
    assert "debrief summary" in leaves
    assert "wellness readiness" in leaves
    assert "snowmaking summary" in leaves
    assert "facility summary" in leaves
    assert "k9 readiness" in leaves
    assert "ticket summary" in leaves
    assert "lift open" in leaves
    assert "lift ops-summary" in leaves
    assert "school summary" in leaves
    assert "event summary" in leaves
    assert "guest summary" in leaves
    assert "dining summary" in leaves
    assert "parking summary" in leaves
    assert "retail summary" in leaves
    assert "tour summary" in leaves
    assert "kids summary" in leaves
    assert "spa summary" in leaves
    assert "lodge summary" in leaves
    assert "banquet summary" in leaves
    assert "loyalty summary" in leaves
    assert "commerce reconciliation" in leaves
    assert "commerce refund-ageing" in leaves
    assert "commerce discount-leakage" in leaves
    assert "commerce cancellation" in leaves
    assert "commerce payment-mix" in leaves
    assert "commerce daily-series" in leaves
    assert "commerce lodge-yield" in leaves
    assert "commerce banquet-conversion" in leaves
    assert "commerce loyalty-movement" in leaves
    assert "commerce spa-yield" in leaves
    assert "commerce tour-yield" in leaves
    assert "commerce parking-yield" in leaves
    assert "errors trend" in leaves
    assert "commerce dining-yield" in leaves
    assert "commerce retail-stock-cover" in leaves
    assert "commerce ticket-yield" in leaves
    assert "commerce event-fill" in leaves
    assert "commerce kids-yield" in leaves
    assert "commerce school-yield" in leaves
    assert "commerce rental-yield" in leaves
    assert "commerce guest-impact" in leaves
    assert "commerce deposit-exposure" in leaves
    assert "commerce receivables-ageing" in leaves
    assert "commerce unused-value" in leaves
    assert "commerce pipeline" in leaves
    assert "commerce lead-time" in leaves
    assert "commerce summary" in leaves


def test_module_entry_point_subprocess(tmp_path: Path) -> None:
    db_path = tmp_path / "sub.db"
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).parent.parent / "src")}
    result = subprocess.run(
        [sys.executable, "-m", "ridgeward", "--db", str(db_path), "init"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "schema_version" in result.stdout
