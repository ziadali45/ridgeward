"""Lift operations edges: inactive members, retired guards, mid-day stops."""

from __future__ import annotations

import lift_support as ls
from conftest import Cli, answer, flags


def _suspend_m02(cli: Cli) -> None:
    cli.ok("member", "update", "M-02", "--status", "inactive")


def test_inactive_member_cannot_check_report_or_operate(lift_cli: Cli) -> None:
    _suspend_m02(lift_cli)
    ls.lift_error(
        lift_cli,
        "member_not_active",
        "check-record",
        *flags(lift="LIFT-01", checker="M-02", results=ls.results(), checked_at="2026-01-10T07:30"),
    )
    ls.lift_error(
        lift_cli,
        "member_not_active",
        "defect-add",
        "DEF-01",
        *flags(lift="LIFT-01", title="Noise", reported_by="M-02", reported_at="2026-01-10T09:00"),
    )
    ls.inspect(lift_cli)
    ls.check(lift_cli)
    ls.lift_error(
        lift_cli,
        "member_not_active",
        "open",
        "LIFT-01",
        *flags(operator="M-02", at="2026-01-10T08:00"),
    )
    ls.lift_error(
        lift_cli,
        "member_not_active",
        "inspection-record",
        *flags(
            lift="LIFT-01",
            inspector="M-02",
            kind="monthly",
            result="pass",
            inspected_on="2026-01-10",
        ),
    )


def test_retired_lift_refuses_everything(lift_cli: Cli) -> None:
    lift_cli.ok("lift", "lift-status", "LIFT-01", "retired")
    ls.lift_error(
        lift_cli,
        "lift_retired",
        "defect-add",
        "DEF-01",
        *flags(lift="LIFT-01", title="Rust", reported_by="M-01", reported_at="2026-01-10T09:00"),
    )
    ls.lift_error(
        lift_cli,
        "lift_retired",
        "inspection-record",
        *flags(
            lift="LIFT-01",
            inspector="M-01",
            kind="annual",
            result="pass",
            inspected_on="2026-01-10",
        ),
    )
    ls.cannot_open(lift_cli)
    # Retired lifts owe no check and no inspection in the reports.
    assert answer(lift_cli, 0, "lift", "checks-missing", "--as-of", "2026-01-10") == []
    assert answer(lift_cli, 0, "lift", "inspections-due", "--as-of", "2026-01-10") == []
    summary = answer(lift_cli, 0, "lift", "ops-summary", "--as-of", "2026-01-10")
    assert isinstance(summary, dict)
    assert ls.fields(summary, "attention", "inspection_states") == {
        "attention": 0,
        "inspection_states": {"current": 0, "overdue": 0, "failed": 0, "never": 0},
    }


def test_midday_failed_check_stops_day(lift_cli: Cli) -> None:
    ls.inspect(lift_cli)
    ls.open_day(lift_cli)
    lift_cli.ok(
        "lift", "hold", "LIFT-01", *flags(wind_kmh="62", reason="Gusts", at="2026-01-10T10:00")
    )
    recorded = ls.check(lift_cli, at="2026-01-10T10:30", failed=("grips",))
    assert ls.fields(recorded, "result", "critical_failures") == {
        "result": "fail",
        "critical_failures": 1,
    }
    lift = ls.lift_show(lift_cli)
    assert ls.fields(lift, "status", "open_operation_id") == {
        "status": "maintenance",
        "open_operation_id": None,
    }
    days = lift_cli.ok("lift", "log-list")
    assert isinstance(days, list)
    assert ls.fields(days[0], "minutes", "hold_minutes", "close_reason") == {
        "minutes": 150,
        "hold_minutes": 30,
        "close_reason": "check_failed",
    }


def test_inspection_at_must_match_inspected_on(lift_cli: Cli) -> None:
    ls.lift_error(
        lift_cli,
        "invalid_interval",
        "inspection-record",
        *flags(
            lift="LIFT-01",
            inspector="M-01",
            kind="monthly",
            result="pass",
            inspected_on="2026-01-10",
            at="2026-01-11T09:00",
        ),
        exit_code=2,
    )
    recorded = ls.inspect(lift_cli, on="2026-01-10", at="2026-01-10T09:00")
    assert ls.fields(recorded, "inspected_on", "next_due_on") == {
        "inspected_on": "2026-01-10",
        "next_due_on": "2026-02-09",
    }


def test_lift_list_as_of_blockers(lift_cli: Cli) -> None:
    ls.inspect(lift_cli, on="2026-01-01")
    ls.check(lift_cli, at="2026-01-10T07:30")
    listed = lift_cli.ok("lift", "lift-list", "--as-of", "2026-01-10")
    assert isinstance(listed, list)
    assert ls.fields(listed[0], "checked_today", "inspection_state", "open_blockers") == {
        "checked_today": True,
        "inspection_state": "current",
        "open_blockers": [],
    }
    later = lift_cli.ok("lift", "lift-list", "--as-of", "2026-02-15")
    assert isinstance(later, list)
    assert ls.fields(
        later[0], "checked_today", "inspection_state", "inspection_overdue_days", "open_blockers"
    ) == {
        "checked_today": False,
        "inspection_state": "overdue",
        "inspection_overdue_days": 15,
        "open_blockers": ["no_check_today", "inspection_overdue"],
    }


def test_downtime_includes_idle_lifts(lift_cli: Cli) -> None:
    ls.seed_tbar(lift_cli, "LIFT-02")
    ls.inspect(lift_cli)
    ls.open_day(lift_cli)
    lift_cli.ok("lift", "close", "LIFT-01", *flags(at="2026-01-10T16:00"))
    report = answer(lift_cli, 0, "lift", "downtime")
    assert isinstance(report, list)
    assert [row["lift_code"] for row in report] == ["LIFT-01", "LIFT-02"]
    assert ls.fields(report[1], "days_operated", "operating_minutes", "availability_pct_x100") == {
        "days_operated": 0,
        "operating_minutes": 0,
        "availability_pct_x100": None,
    }
    assert ls.fields(report[0], "availability_pct_x100") == {"availability_pct_x100": 10000}
