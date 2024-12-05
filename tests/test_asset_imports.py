"""Asset register imports: round trips, defaults, and refusals."""

import json
from pathlib import Path

import pytest

from conftest import Cli, seed_zone
from ridgeward import transfer
from ridgeward.errors import RidgewardError
from transfer_support import (
    asset_record,
    import_records,
    other_cli,
    radio_record,
    write_records,
)


@pytest.fixture(autouse=True)
def _zone(cli: Cli) -> None:
    """Asset imports here land in zone T-01."""
    seed_zone(cli)


def test_asset_export_import_round_trip(cli: Cli, tmp_path: Path) -> None:
    cli.ok("equipment", "add", "EQ-01", "--name", "Summit AED", "--kind", "aed", "--zone", "T-01")
    seed_records = [
        asset_record(equipment_code="EQ-01"),
        radio_record(),
    ]
    seeded = import_records(
        cli, "assets", write_records(tmp_path, "seed-assets.json", seed_records)
    )
    assert seeded["imported"] == ["A-01", "A-02"]
    code, out, err = cli.run("export", "assets")
    assert code == 0, err
    export_file = tmp_path / "assets.json"
    export_file.write_text(out, encoding="utf-8")

    other = other_cli(cli, tmp_path)
    seed_zone(other)
    other.ok("equipment", "add", "EQ-01", "--name", "Summit AED", "--kind", "aed", "--zone", "T-01")
    result = import_records(other, "assets", export_file)
    assert result["imported"] == ["A-01", "A-02"]
    assert result["failed_count"] == 0
    shown = other.ok("asset", "show", "A-01", "--as-of", "2025-01-15")
    assert shown["serial_number"] == "SN-A-01"
    assert shown["equipment_code"] == "EQ-01"
    assert shown["zone_code"] == "T-01"
    assert shown["status"] == "in_service"
    assert shown["book_value_cents"] == 120000
    assert shown["warranty_expires_on"] == "2027-01-15"
    assert other.ok("export", "assets")["records"] == json.loads(out)["records"]


def test_asset_csv_import(cli: Cli, tmp_path: Path) -> None:
    csv_file = tmp_path / "assets.csv"
    csv_file.write_text(
        "code,name,kind,manufacturer,model,serial_number,acquired_on,"
        "purchase_cost_cents,salvage_cents,useful_life_months,depreciation_method,"
        "warranty_months,equipment_code,zone_code,status,notes\n"
        "A-01,Summit AED,aed,CardioPeak,CP-9,SN-A-01,2025-01-15,120000,20000,60,"
        "straight_line,24,,T-01,in_service,Summit cache\n",
        encoding="utf-8",
    )
    result = import_records(cli, "assets", csv_file)
    assert result["imported"] == ["A-01"]
    records = cli.ok("export", "assets")["records"]
    assert records == [asset_record()]


def test_asset_import_defaults(cli: Cli, tmp_path: Path) -> None:
    records = [
        {
            "code": "A-MIN",
            "name": "Minimal radio",
            "kind": "radio",
            "manufacturer": "Waveform",
            "serial_number": "SN-MIN",
            "acquired_on": "2025-09-01",
            "purchase_cost_cents": "60000",
            "useful_life_months": "36",
        }
    ]
    result = import_records(cli, "assets", write_records(tmp_path, "assets.json", records))
    assert result["imported"] == ["A-MIN"]
    shown = cli.ok("asset", "show", "A-MIN", "--as-of", "2025-09-01")
    assert shown["purchase_cost_cents"] == 60000
    assert shown["salvage_cents"] == 0
    assert shown["depreciation_method"] == "straight_line"
    assert shown["warranty_months"] == 12
    assert shown["warranty_expires_on"] == "2026-09-01"
    assert shown["status"] == "in_service"
    assert shown["model"] == ""
    assert shown["zone_code"] is None
    assert shown["equipment_code"] is None


def test_asset_import_refuses_lifecycle_states(cli: Cli, tmp_path: Path) -> None:
    records = [
        asset_record(code="A-Q", serial_number="SN-Q", status="quarantined"),
        asset_record(code="A-R", serial_number="SN-R", status="retired"),
        asset_record(code="A-D", serial_number="SN-D", status="disposed"),
        asset_record(code="A-OK", serial_number="SN-OK"),
    ]
    result = import_records(
        cli, "assets", write_records(tmp_path, "assets.json", records), expected=1
    )
    assert result["imported"] == ["A-OK"]
    failures = {row["row"]: row["error"] for row in result["failures"]}
    assert failures == {
        1: "asset_status_not_importable",
        2: "asset_status_not_importable",
        3: "asset_status_not_importable",
    }
    assert [row["code"] for row in cli.ok("asset", "list")] == ["A-OK"]
    assert cli.ok("dashboard")["assets_quarantined"] == 0


def test_asset_import_partial_failures(cli: Cli, tmp_path: Path) -> None:
    cli.ok("equipment", "add", "EQ-01", "--name", "Summit AED", "--kind", "aed", "--zone", "T-01")
    missing_cost = asset_record(code="A-02", serial_number="SN-2")
    del missing_cost["purchase_cost_cents"]
    records = [
        asset_record(),
        missing_cost,
        asset_record(code="A-03", serial_number="SN-3", salvage_cents=120000),
        asset_record(code="A-04", serial_number="sn-a-01"),
        asset_record(code="A-05", serial_number="SN-5", colour="red"),
        asset_record(code="A-06", serial_number="SN-6", kind="radio", equipment_code="EQ-01"),
        asset_record(code="A-07", serial_number="SN-7", kind=None),
        asset_record(code="A-08", serial_number="SN-8", purchase_cost_cents=True),
        asset_record(code="A-09", serial_number="SN-9", acquired_on="2999-01-01"),
        asset_record(
            code="A-10",
            serial_number="SN-10",
            kind="radio",
            manufacturer="Waveform",
            model="W-7",
        ),
    ]
    result = import_records(
        cli, "assets", write_records(tmp_path, "assets.json", records), expected=1
    )
    assert result["imported"] == ["A-01", "A-10"]
    assert result["failed_count"] == 8
    failures = {row["row"]: row["error"] for row in result["failures"]}
    assert failures == {
        2: "missing_field",
        3: "salvage_not_below_cost",
        4: "duplicate_serial_number",
        5: "unknown_field",
        6: "asset_kind_mismatch",
        7: "missing_field",
        8: "invalid_type",
        9: "date_in_future",
    }
    listed = cli.ok("asset", "list")
    assert [row["code"] for row in listed] == ["A-01", "A-10"]


def test_bulletins_are_not_importable() -> None:
    with pytest.raises(RidgewardError) as refused:
        transfer.parse_import_payload('{"kind": "bulletins", "records": []}', "bulletins", "json")
    assert refused.value.code == "invalid_choice"
    assert refused.value.exit_code == 2
    assert "bulletins" not in transfer.IMPORT_KINDS
    assert "requirements" in transfer.IMPORT_KINDS
    assert "assets" in transfer.IMPORT_KINDS


def test_import_kind_mismatch_for_new_kinds(cli: Cli, tmp_path: Path) -> None:
    mismatch = write_records(
        tmp_path, "mismatch.json", {"kind": "assets", "records": [asset_record()]}
    )
    assert cli.validation_error("import", "requirements", str(mismatch)) == "kind_mismatch"
    assert cli.ok("schedule", "requirement-list") == []
    empty = write_records(tmp_path, "empty.json", {"kind": "assets", "records": []})
    assert cli.validation_error("import", "assets", str(empty)) == "empty_import"


def test_asset_import_inherits_kind_from_equipment(cli: Cli, tmp_path: Path) -> None:
    cli.ok(
        "equipment",
        "add",
        "EQ-07",
        "--name",
        "Cirque oxygen",
        "--kind",
        "oxygen",
        "--zone",
        "T-01",
    )
    record = asset_record(
        code="A-O2",
        name="Cirque oxygen set",
        kind=None,
        manufacturer="AlpenAir",
        model="O2-4",
        serial_number="SN-O2-4",
        equipment_code="EQ-07",
        purchase_cost_cents=45000,
        salvage_cents=5000,
        useful_life_months=48,
    )
    result = import_records(cli, "assets", write_records(tmp_path, "oxygen.json", [record]))
    assert result["imported"] == ["A-O2"]
    shown = cli.ok("asset", "show", "A-O2", "--as-of", "2025-01-15")
    assert shown["kind"] == "oxygen"
    assert shown["equipment_code"] == "EQ-07"
    assert shown["manufacturer"] == "AlpenAir"
    assert shown["book_value_cents"] == 45000
    exported = cli.ok("export", "assets")["records"]
    assert exported[0]["kind"] == "oxygen"
    assert exported[0]["serial_number"] == "SN-O2-4"


def test_asset_import_preserves_explicit_zeroes(cli: Cli, tmp_path: Path) -> None:
    record = asset_record(
        code="A-ZERO",
        serial_number="SN-ZERO",
        salvage_cents=0,
        warranty_months=0,
        notes="",
    )
    result = import_records(cli, "assets", write_records(tmp_path, "zero.json", [record]))
    assert result["failed_count"] == 0
    shown = cli.ok("asset", "show", "A-ZERO", "--as-of", "2025-01-15")
    assert shown["salvage_cents"] == 0
    assert shown["warranty_months"] == 0
    assert shown["warranty_expires_on"] == "2025-01-15"
    assert shown["notes"] == ""


def test_asset_csv_export_import_round_trip(cli: Cli, tmp_path: Path) -> None:
    seeded = import_records(cli, "assets", write_records(tmp_path, "seed.json", [asset_record()]))
    assert seeded["imported"] == ["A-01"]
    code, out, err = cli.run("export", "assets", "--format", "csv")
    assert code == 0, err
    csv_file = tmp_path / "assets.csv"
    csv_file.write_text(out, encoding="utf-8")
    other = other_cli(cli, tmp_path)
    seed_zone(other)
    result = import_records(other, "assets", csv_file)
    assert result["imported"] == ["A-01"]
    assert other.ok("export", "assets")["records"] == [asset_record()]
    shown = other.ok("asset", "show", "A-01", "--as-of", "2026-01-15")
    assert shown["months_elapsed"] == 12
    assert shown["accumulated_depreciation_cents"] == 19992
    assert shown["book_value_cents"] == 100008
