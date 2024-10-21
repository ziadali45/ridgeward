"""Deep quality tests: failure injection, fuzz, docs, and guards.

These tests target the seams unit tests usually miss: transaction
rollback under injected failure, parsers under seeded garbage, listing
past the default page size, documented commands actually running, and
structural guards (import hygiene, single version source, documented
flags matching the parser).
"""

import argparse
import ast
import json
import random
import re
import shlex
import string
from pathlib import Path

import pytest

from conftest import TEST_SECRET, Cli
from ridgeward import (
    __version__,
    auth,
    members,
    patients,
    safety,
    safety_inspections,
    safety_signs,
    transfer,
    zones,
)
from ridgeward.cli import build_parser, main
from ridgeward.errors import NotFoundError, RidgewardError, ValidationError
from ridgeward.render import render, render_record, render_table
from ridgeward.store import Store
from ridgeward.validation import require_code, require_email, require_int

REPO_ROOT = Path(__file__).parent.parent


@pytest.fixture()
def store(tmp_path: Path) -> Store:
    opened = Store(tmp_path / "deep.db").open(create=True)
    auth.bootstrap(opened, "dispatch", TEST_SECRET)
    yield opened
    opened.close()


# -- failure injection: transaction boundaries -------------------------


def test_outer_rollback_discards_nested_domain_writes_and_audit(store: Store) -> None:
    with pytest.raises(RuntimeError, match="injected"), store.write_transaction():
        zones.create_zone(store, "dispatch", code="T-01", name="North", kind="trail")
        raise RuntimeError("injected failure after the write")
    assert zones.list_zones(store.conn) == []
    audit_rows = store.conn.execute("SELECT COUNT(*) AS n FROM audit_log").fetchone()
    assert audit_rows["n"] == 0


def test_failed_domain_rule_leaves_no_partial_rows(store: Store) -> None:
    zones.create_zone(store, "dispatch", code="T-01", name="North", kind="trail")
    with pytest.raises(RidgewardError) as excinfo:
        zones.create_zone(store, "dispatch", code="T-01", name="Copy", kind="trail")
    assert excinfo.value.code == "duplicate_zone_code"
    assert [row["code"] for row in zones.list_zones(store.conn)] == ["T-01"]
    # The store is still usable after the refused write.
    zones.create_zone(store, "dispatch", code="T-02", name="South", kind="bowl")
    assert len(zones.list_zones(store.conn)) == 2


def test_import_batch_with_every_row_bad_lands_nothing(store: Store) -> None:
    records = [
        {"code": "bad code!", "name": "X", "kind": "trail"},
        {"code": "T-01", "name": "Y", "kind": "not_a_kind"},
        {"code": "T-02", "name": "Z", "kind": "trail", "surprise": 1},
    ]
    result = transfer.import_records(store, "dispatch", "zones", records)
    assert result["imported"] == []
    assert result["imported_count"] == 0
    assert result["failed_count"] == 3
    failures = result["failures"]
    assert isinstance(failures, list)
    assert [entry["row"] for entry in failures] == [1, 2, 3]
    assert zones.list_zones(store.conn) == []


def test_import_duplicate_inside_one_batch_is_partial(store: Store) -> None:
    record = {"code": "T-01", "name": "North", "kind": "trail"}
    result = transfer.import_records(store, "dispatch", "zones", [record, dict(record)])
    assert result["imported"] == ["T-01"]
    assert result["failed_count"] == 1
    assert [row["code"] for row in zones.list_zones(store.conn)] == ["T-01"]


# -- seeded fuzz over parsers and money --------------------------------


def _garbage(rng: random.Random, length: int) -> str:
    alphabet = string.printable[:-6]
    return "".join(rng.choice(alphabet) for _ in range(length))


def test_seeded_fuzz_validation_never_crashes() -> None:
    rng = random.Random(20261224)
    for _ in range(400):
        text = _garbage(rng, rng.randrange(0, 40))
        for parser in (require_code, require_email):
            try:
                parser(text, "field")
            except ValidationError as exc:
                assert exc.exit_code == 2
                assert exc.code in {
                    "invalid_code",
                    "invalid_email",
                    "blank_field",
                    "field_too_long",
                    "missing_field",
                }
    for value in (True, False, 1.5, "12", None, [1], {"a": 1}):
        with pytest.raises(ValidationError) as excinfo:
            require_int(value, "amount_cents", minimum=1)  # type: ignore[arg-type]
        assert excinfo.value.code == "invalid_int"


def test_seeded_fuzz_import_payloads_fail_loudly() -> None:
    rng = random.Random(4242)
    for _ in range(120):
        text = _garbage(rng, rng.randrange(0, 120))
        for fmt in ("json", "csv"):
            try:
                rows = transfer.parse_import_payload(text, "zones", fmt)
            except RidgewardError as exc:
                assert exc.exit_code == 2
            else:
                assert isinstance(rows, list)
                assert all(isinstance(row, dict) for row in rows)


def test_seeded_fuzz_cli_input_never_tracebacks(
    cli: Cli, capsys: pytest.CaptureFixture[str]
) -> None:
    rng = random.Random(777)
    tokens = [
        "member",
        "zone",
        "add",
        "list",
        "--json",
        "--name",
        "T-01",
        "x",
        "--limit",
        "-3",
        "999999999999999999999",
        "--kind",
        "trail",
        "",
    ]
    for _ in range(60):
        argv = ["--db", str(cli.db_path), "--actor", "dispatch", "--json"]
        argv += [rng.choice(tokens) for _ in range(rng.randrange(1, 6))]
        try:
            code = main(argv)
        except SystemExit as exc:
            assert exc.code in (0, 2)
        else:
            assert code in (0, 1, 2)
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err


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


# -- exhaustive listing past the page size -----------------------------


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


# -- thin areas: exact error codes and empty summaries -----------------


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


# -- documented commands actually run ----------------------------------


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


# -- structural guards ---------------------------------------------------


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
