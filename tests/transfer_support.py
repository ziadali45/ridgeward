"""Shared record builders for the requirement and asset import tests.

Both import suites round-trip the same export shapes, so the record
factories and the import runner live here once instead of being copied
into each file.
"""

import json
from collections.abc import Iterable
from pathlib import Path

import pytest

from conftest import Cli, seed_zone


@pytest.fixture(autouse=True)
def asset_zone(cli: Cli) -> None:
    """Asset imports in the importing module land in zone T-01."""
    seed_zone(cli)


def write_records(tmp_path: Path, name: str, records: object) -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(records), encoding="utf-8")
    return path


def other_cli(cli: Cli, tmp_path: Path) -> Cli:
    other = Cli(tmp_path / "other.db", cli.capsys)
    other.init_and_bootstrap()
    return other


def requirement_record(**overrides: object) -> dict[str, object]:
    record: dict[str, object] = {
        "code": "R-01",
        "zone_code": "T-01",
        "role": "patroller",
        "min_count": 2,
        "weekdays": "mon,wed,fri",
        "starts_on": None,
        "ends_on": None,
        "start_time": "07:30",
        "end_time": "15:30",
        "priority": "high",
        "status": "active",
        "notes": "Weekday cover",
    }
    record.update(overrides)
    return record


def asset_record(**overrides: object) -> dict[str, object]:
    record: dict[str, object] = {
        "code": "A-01",
        "name": "Summit AED",
        "kind": "aed",
        "manufacturer": "CardioPeak",
        "model": "CP-9",
        "serial_number": "SN-A-01",
        "acquired_on": "2025-01-15",
        "purchase_cost_cents": 120000,
        "salvage_cents": 20000,
        "useful_life_months": 60,
        "depreciation_method": "straight_line",
        "warranty_months": 24,
        "equipment_code": None,
        "zone_code": "T-01",
        "status": "in_service",
        "notes": "Summit cache",
    }
    record.update(overrides)
    return record


def radio_record() -> dict[str, object]:
    return asset_record(
        code="A-02",
        name="Base radio",
        kind="radio",
        manufacturer="Waveform",
        model="W-7",
        serial_number="SN-RADIO-7",
        acquired_on="2025-09-01",
        purchase_cost_cents=60000,
        salvage_cents=0,
        useful_life_months=36,
        depreciation_method="declining_balance",
        warranty_months=12,
        zone_code=None,
        notes="",
    )


def import_records(cli: Cli, kind: str, path: Path, *, expected: int = 0) -> dict[str, object]:
    code, payload, err = cli.json("import", kind, str(path))
    assert code == expected, f"import {kind}: expected {expected}, got {code}: {err}"
    assert isinstance(payload, dict), err
    return payload


def import_one(
    cli: Cli, tmp_path: Path, kind: str, record: dict[str, object], name: str
) -> tuple[int, dict[str, object], str]:
    """Import one JSON record; the caller judges exit code and payload."""
    path = write_records(tmp_path, name, {"kind": kind, "records": [record]})
    code, payload, err = cli.json("import", kind, str(path))
    assert isinstance(payload, dict), err
    return code, payload, err


def assert_exact_exports(cli: Cli, expected: dict[str, dict[str, object]]) -> None:
    """Each kind exports exactly its one seeded register record."""
    for kind, record in expected.items():
        assert cli.ok("export", kind) == {"kind": kind, "records": [record]}, kind


def assert_empty_exports(cli: Cli, kinds: Iterable[str]) -> None:
    """Each kind exports an empty record list on a fresh database."""
    for kind in kinds:
        assert cli.ok("export", kind) == {"kind": kind, "records": []}, kind


def assert_csv_headers(cli: Cli, headers: dict[str, str]) -> None:
    """Each kind's CSV export is its header plus the one seeded row."""
    for kind, header in headers.items():
        code, out, err = cli.run("export", kind, "--format", "csv")
        assert code == 0, (kind, err)
        lines = out.strip().splitlines()
        assert lines[0] == header, kind
        assert len(lines) == 2, kind


def assert_round_trips(
    cli: Cli,
    tmp_path: Path,
    expected: dict[str, dict[str, object]],
    patches: dict[str, dict[str, object]],
) -> None:
    """Patched exports import back and read back exactly as exported."""
    for kind, patch in patches.items():
        record = {**expected[kind], **patch}
        code, payload, err = import_one(cli, tmp_path, kind, record, f"{kind}.json")
        assert code == 0, (kind, err)
        assert payload["imported"] == [patch["code"]], kind
        assert payload["failed_count"] == 0, kind
        assert record in cli.ok("export", kind)["records"], kind


def assert_gate_refusals(
    cli: Cli,
    tmp_path: Path,
    expected: dict[str, dict[str, object]],
    refusals: tuple[tuple[str, str, str], ...],
    extra_patch: dict[str, dict[str, object]] | None = None,
) -> None:
    """Earned statuses refuse import and nothing lands behind them."""
    for index, (kind, status, error) in enumerate(refusals):
        record = {**expected[kind], "code": f"X-{index:02d}", "status": status}
        record.update((extra_patch or {}).get(kind, {}))
        code, payload, _ = import_one(cli, tmp_path, kind, record, f"bad{index}.json")
        assert code == 1, (kind, status)
        assert payload["imported_count"] == 0, (kind, status)
        failures = payload["failures"]
        assert isinstance(failures, list) and failures[0]["error"] == error, (kind, status)
    for kind in expected:
        assert len(cli.ok("export", kind)["records"]) == 1, kind


def import_defaults(
    cli: Cli, tmp_path: Path, rows: dict[str, dict[str, object]]
) -> dict[str, dict[str, dict[str, object]]]:
    """Import hand-written minimal rows; return exports keyed by code."""
    for kind, record in rows.items():
        code, payload, err = import_one(cli, tmp_path, kind, record, f"d-{kind}.json")
        assert code == 0, (kind, err)
        assert payload["imported"] == [record["code"]], kind
    return {kind: {row["code"]: row for row in cli.ok("export", kind)["records"]} for kind in rows}


def assert_import_accepted(
    cli: Cli, tmp_path: Path, kind: str, record: dict[str, object], name: str
) -> dict[str, object]:
    """One record imports cleanly; return the import payload."""
    code, payload, err = import_one(cli, tmp_path, kind, record, name)
    assert code == 0, (kind, err)
    assert payload["failed_count"] == 0, kind
    return payload


def assert_import_refused(
    cli: Cli,
    tmp_path: Path,
    kind: str,
    record: dict[str, object],
    name: str,
    error: str | None = None,
) -> dict[str, object]:
    """One record refuses import, with its stable error when named."""
    code, payload, _ = import_one(cli, tmp_path, kind, record, name)
    assert code == 1, kind
    assert payload["imported_count"] == 0, kind
    if error is not None:
        failures = payload["failures"]
        assert isinstance(failures, list) and failures[0]["error"] == error, kind
    return payload


def assert_missing_parents(
    cli: Cli,
    tmp_path: Path,
    expected: dict[str, dict[str, object]],
    cases: tuple[tuple[str, dict[str, object], str | None], ...],
) -> None:
    """Orphaned register rows refuse import, error pinned when known."""
    for index, (kind, patch, error) in enumerate(cases):
        record = {**expected[kind], "code": f"ORPHAN-{index}", **patch}
        assert_import_refused(cli, tmp_path, kind, record, f"orphan{index}.json", error)
