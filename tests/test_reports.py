"""Reporting aggregations with exact expected values."""

from __future__ import annotations

from conftest import Cli, seed_member, seed_zone


def _roster(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01")
    seed_member(cli, "M-02", role="patroller", certs=("patrol",))
    cli.ok(
        "shift",
        "add",
        "S-01",
        "--zone",
        "T-01",
        "--starts-at",
        "2026-12-25T08:00",
        "--ends-at",
        "2026-12-25T16:00",
        "--min-staff",
        "2",
    )
    cli.ok(
        "shift",
        "add",
        "S-02",
        "--zone",
        "T-01",
        "--starts-at",
        "2026-12-26T08:00",
        "--ends-at",
        "2026-12-26T12:00",
        "--min-staff",
        "1",
    )
    cli.ok("shift", "assign", "S-01", "M-01", "--role", "lead")
    cli.ok("shift", "assign", "S-02", "M-01", "--role", "lead")
    cli.ok("shift", "assign", "S-02", "M-02", "--role", "patroller")


def test_coverage_gaps_report(cli: Cli) -> None:
    _roster(cli)
    code, gaps, _ = cli.json(
        "report",
        "coverage",
        "--from",
        "2026-12-25T00:00",
        "--to",
        "2026-12-27T00:00",
    )
    assert code == 1  # gaps found is a negative answer
    assert gaps == [
        {
            "shift_code": "S-01",
            "zone_code": "T-01",
            "starts_at": "2026-12-25T08:00:00",
            "ends_at": "2026-12-25T16:00:00",
            "min_staff": 2,
            "assigned_count": 1,
            "shortfall": 1,
        }
    ]
    cli.ok("shift", "assign", "S-01", "M-02", "--role", "patroller")
    code, gaps, _ = cli.json(
        "report",
        "coverage",
        "--from",
        "2026-12-25T00:00",
        "--to",
        "2026-12-27T00:00",
    )
    assert code == 0
    assert gaps == []


def test_workload_report(cli: Cli) -> None:
    _roster(cli)
    rows = cli.ok(
        "report",
        "workload",
        "--from",
        "2026-12-25T00:00",
        "--to",
        "2026-12-27T00:00",
    )
    assert rows == [
        {"member_code": "M-01", "member_name": "Member M-01", "shifts": 2, "hours": 12.0},
        {"member_code": "M-02", "member_name": "Member M-02", "shifts": 1, "hours": 4.0},
    ]


def test_certification_reports(cli: Cli) -> None:
    seed_member(cli, "M-01", expires_on="2026-02-01")
    seed_member(cli, "M-02", role="patroller", certs=("patrol",), expires_on="2025-12-01")

    code, rows, _ = cli.json("report", "certs", "--within-days", "30", "--as-of", "2026-01-15")
    assert code == 1
    assert [(row["member_code"], row["kind"], row["days_left"]) for row in rows] == [
        ("M-01", "first_aid", 17),
        ("M-01", "patrol", 17),
    ]

    code, rows, _ = cli.json("report", "expired-certs", "--as-of", "2026-01-15")
    assert code == 1
    assert [(row["member_code"], row["kind"]) for row in rows] == [("M-02", "patrol")]

    # A renewal removes the member from the expired list.
    cli.ok(
        "cert",
        "add",
        "--member",
        "M-02",
        "--kind",
        "patrol",
        "--issued-on",
        "2026-01-16",
        "--expires-on",
        "2028-01-16",
    )
    code, rows, _ = cli.json("report", "expired-certs", "--as-of", "2026-01-20")
    assert code == 0
    assert rows == []


def test_incident_summary_report(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    cli.ok(
        "incident",
        "report",
        "INC-01",
        "--title",
        "Fall",
        "--severity",
        "serious",
        "--reported-at",
        "2026-01-10T10:00",
        "--zone",
        "T-01",
        "--patient-count",
        "2",
        "--lead",
        "M-01",
    )
    cli.ok("incident", "advance", "INC-01", "dispatched", "--at", "2026-01-10T10:05")
    cli.ok("incident", "advance", "INC-01", "on_scene", "--at", "2026-01-10T10:20")
    cli.ok("incident", "advance", "INC-01", "resolved", "--at", "2026-01-10T11:00")
    cli.ok(
        "incident",
        "report",
        "INC-02",
        "--title",
        "Lost skier",
        "--severity",
        "moderate",
        "--reported-at",
        "2026-01-11T09:00",
        "--patient-count",
        "1",
    )
    summary = cli.ok("report", "incidents")
    assert summary["incidents"] == 2
    assert summary["patients"] == 3
    assert summary["open_incidents"] == 1
    assert summary["by_severity"] == {"moderate": 1, "serious": 1}
    assert summary["by_status"] == {"reported": 1, "resolved": 1}
    assert summary["by_zone"] == {"(no zone)": 1, "T-01": 1}
    assert summary["resolved_count"] == 1
    assert summary["avg_resolution_minutes"] == 60.0


def test_equipment_due_report(cli: Cli) -> None:
    cli.ok(
        "equipment",
        "add",
        "EQ-01",
        "--name",
        "AED summit",
        "--kind",
        "aed",
        "--last-checked-on",
        "2026-01-01",
    )
    cli.ok(
        "equipment",
        "add",
        "EQ-02",
        "--name",
        "Radio base",
        "--kind",
        "radio",
        "--last-checked-on",
        "2026-01-01",
    )
    code, rows, _ = cli.json("report", "equipment", "--within-days", "14", "--as-of", "2026-01-25")
    assert code == 0  # due soon but nothing overdue yet
    assert [(row["code"], row["days_left"]) for row in rows] == [("EQ-01", 6)]

    code, rows, _ = cli.json("report", "equipment", "--within-days", "14", "--as-of", "2026-02-05")
    assert code == 1  # EQ-01 is now overdue
    assert rows[0]["code"] == "EQ-01"
    assert rows[0]["days_left"] == -5


def test_dashboard_counts(cli: Cli) -> None:
    seed_zone(cli)
    seed_zone(cli, "L-01", kind="lift")
    cli.ok("zone", "status", "L-01", "closed")
    seed_member(cli)
    cli.ok("equipment", "add", "EQ-01", "--name", "AED", "--kind", "aed")
    assert cli.json("equipment", "check", "EQ-01", "fail")[0] == 1
    dashboard = cli.ok("dashboard")
    assert dashboard["active_members"] == 1
    assert dashboard["open_zones"] == 1
    assert dashboard["closed_zones"] == 1
    assert dashboard["open_incidents"] == 0
    assert dashboard["equipment_out_of_service"] == 1
