"""Import support for coverage requirements.

Requirements round-trip from export keeping their weekday or date-range
shape and suspended status, and an imported requirement drives planning
and the dashboard exactly like a hand-entered one.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import Cli, seed_zone
from transfer_support import import_records, other_cli, requirement_record, write_records


@pytest.fixture(autouse=True)
def _zone(cli: Cli) -> None:
    """Requirement imports here land in zone T-01."""
    seed_zone(cli)


def test_requirement_export_import_round_trip(cli: Cli, tmp_path: Path) -> None:
    seed_records = [
        requirement_record(code="R-WEEK"),
        requirement_record(
            code="R-RANGE",
            role="medic",
            min_count=1,
            weekdays="",
            starts_on="2027-02-01",
            ends_on="2027-02-14",
            start_time="08:00",
            end_time="16:00",
            priority="critical",
            status="suspended",
            notes="",
        ),
    ]
    seeded = import_records(cli, "requirements", write_records(tmp_path, "seed.json", seed_records))
    assert seeded["imported"] == ["R-WEEK", "R-RANGE"]
    code, out, err = cli.run("export", "requirements")
    assert code == 0, err
    export_file = tmp_path / "requirements.json"
    export_file.write_text(out, encoding="utf-8")

    other = other_cli(cli, tmp_path)
    seed_zone(other)
    result = import_records(other, "requirements", export_file)
    assert result["kind"] == "requirements"
    assert result["imported"] == ["R-RANGE", "R-WEEK"]
    assert result["imported_count"] == 2
    assert result["failed_count"] == 0
    assert result["failures"] == []
    week = other.ok("schedule", "requirement-show", "R-WEEK")
    assert week["weekdays"] == ["mon", "wed", "fri"]
    assert week["min_count"] == 2
    assert week["start_time"] == "07:30"
    assert week["end_time"] == "15:30"
    assert week["priority"] == "high"
    assert week["status"] == "active"
    assert week["notes"] == "Weekday cover"
    ranged = other.ok("schedule", "requirement-show", "R-RANGE")
    assert ranged["weekdays"] == []
    assert ranged["starts_on"] == "2027-02-01"
    assert ranged["ends_on"] == "2027-02-14"
    assert ranged["status"] == "suspended"
    assert ranged["role"] == "medic"
    # Re-exporting the imported copy reproduces the original records.
    assert other.ok("export", "requirements")["records"] == json.loads(out)["records"]


def test_requirement_csv_import(cli: Cli, tmp_path: Path) -> None:
    csv_file = tmp_path / "requirements.csv"
    csv_file.write_text(
        "code,zone_code,role,min_count,weekdays,starts_on,ends_on,start_time,"
        "end_time,priority,status,notes\n"
        'R-01,T-01,patroller,2,"mon,wed",,,07:30,15:30,high,active,Weekday cover\n'
        "R-02,T-01,medic,1,,2027-02-01,2027-02-14,08:00,16:00,critical,suspended,\n",
        encoding="utf-8",
    )
    result = import_records(cli, "requirements", csv_file)
    assert result["imported"] == ["R-01", "R-02"]
    week = cli.ok("schedule", "requirement-show", "R-01")
    assert week["weekdays"] == ["mon", "wed"]
    assert week["min_count"] == 2
    ranged = cli.ok("schedule", "requirement-show", "R-02")
    assert ranged["starts_on"] == "2027-02-01"
    assert ranged["status"] == "suspended"
    assert ranged["priority"] == "critical"


def test_requirement_import_defaults_and_weekday_list(cli: Cli, tmp_path: Path) -> None:
    records = [
        {"code": "R-MIN", "zone_code": "T-01", "role": "dispatcher", "weekdays": ["tue", "thu"]},
        requirement_record(code="R-FULL", role="lead", weekdays="sat,sun"),
    ]
    result = import_records(cli, "requirements", write_records(tmp_path, "req.json", records))
    assert result["imported"] == ["R-MIN", "R-FULL"]
    minimal = cli.ok("schedule", "requirement-show", "R-MIN")
    assert minimal["weekdays"] == ["tue", "thu"]
    assert minimal["min_count"] == 1
    assert minimal["priority"] == "normal"
    assert minimal["start_time"] == "08:00"
    assert minimal["end_time"] == "16:00"
    assert minimal["status"] == "active"
    assert minimal["notes"] == ""


def test_requirement_import_partial_failures(cli: Cli, tmp_path: Path) -> None:
    records = [
        requirement_record(),
        requirement_record(),  # duplicate code
        requirement_record(code="R-02", weekdays="funday"),
        requirement_record(code="R-03", starts_on="2027-02-01", ends_on="2027-02-14"),
        requirement_record(code="R-04", zone_code="T-99"),
        requirement_record(code="R-05", status="paused"),
        requirement_record(code="R-06", colour="red"),
        requirement_record(code="R-07", min_count=0),
        requirement_record(code="R-08", weekdays=3),
        requirement_record(code="R-09", role="medic", weekdays="sat"),
    ]
    result = import_records(
        cli, "requirements", write_records(tmp_path, "req.json", records), expected=1
    )
    assert result["imported"] == ["R-01", "R-09"]
    assert result["imported_count"] == 2
    assert result["failed_count"] == 8
    failures = {row["row"]: row["error"] for row in result["failures"]}
    assert failures == {
        2: "duplicate_requirement_code",
        3: "invalid_weekday",
        4: "requirement_schedule_ambiguous",
        5: "zone_not_found",
        6: "invalid_choice",
        7: "unknown_field",
        8: "out_of_range",
        9: "invalid_type",
    }
    listed = cli.ok("schedule", "requirement-list")
    assert [row["code"] for row in listed] == ["R-01", "R-09"]


def test_requirement_csv_export_import_round_trip(cli: Cli, tmp_path: Path) -> None:
    records = [
        requirement_record(code="R-CSV"),
        requirement_record(
            code="R-CSV2",
            role="dispatcher",
            weekdays="",
            starts_on="2027-03-01",
            ends_on="2027-03-31",
            priority="low",
            notes="March desk cover",
        ),
    ]
    seeded = import_records(cli, "requirements", write_records(tmp_path, "seed.json", records))
    assert seeded["imported_count"] == 2
    code, out, err = cli.run("export", "requirements", "--format", "csv")
    assert code == 0, err
    csv_file = tmp_path / "requirements.csv"
    csv_file.write_text(out, encoding="utf-8")
    other = other_cli(cli, tmp_path)
    seed_zone(other)
    result = import_records(other, "requirements", csv_file)
    assert result["imported"] == ["R-CSV", "R-CSV2"]
    assert (
        other.ok("export", "requirements")["records"] == cli.ok("export", "requirements")["records"]
    )
    desk = other.ok("schedule", "requirement-show", "R-CSV2")
    assert desk["role"] == "dispatcher"
    assert desk["priority"] == "low"
    assert desk["notes"] == "March desk cover"
    assert desk["starts_on"] == "2027-03-01"


def test_imported_requirement_drives_plan_and_dashboard(cli: Cli, tmp_path: Path) -> None:
    record = requirement_record(
        code="R-PLAN",
        weekdays="thu",
        min_count=2,
        priority="critical",
        start_time="08:00",
        end_time="16:00",
        notes="Thursday summit cover",
    )
    result = import_records(cli, "requirements", write_records(tmp_path, "plan.json", [record]))
    assert result["imported"] == ["R-PLAN"]
    code, plan, err = cli.json("schedule", "plan-generate", "P-IMPORT", "--starts-on", "2026-12-24")
    assert code == 1, err  # unfilled seats are a negative answer
    assert plan["code"] == "P-IMPORT"
    assert plan["status"] == "draft"
    assert plan["slots"] == 2
    assert plan["filled"] == 0
    assert plan["unfilled"] == 2
    assert plan["blocking_unfilled"] == 2
    show_code, shown, show_err = cli.json("schedule", "plan-show", "P-IMPORT")
    assert show_code == 1, show_err  # unfilled seats again
    seats = shown["assignments"]
    assert [seat["requirement_code"] for seat in seats] == ["R-PLAN", "R-PLAN"]
    assert [seat["seat"] for seat in seats] == [1, 2]
    assert [seat["status"] for seat in seats] == ["unfilled", "unfilled"]
    assert [seat["member_code"] for seat in seats] == [None, None]
    assert seats[0]["on_date"] == "2026-12-24"
    assert seats[0]["starts_at"] == "2026-12-24T08:00:00"
    assert seats[0]["ends_at"] == "2026-12-24T16:00:00"
    dashboard = cli.ok("dashboard")
    assert dashboard["schedule_latest_draft_unfilled_seats"] == 2
    assert dashboard["schedule_latest_draft_blocking_unfilled"] == 2
    assert dashboard["forecast_stale_regions"] == 0
    assert dashboard["assets_quarantined"] == 0
