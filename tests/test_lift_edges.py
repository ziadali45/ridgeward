"""Lift operations edges: inactive members, retired guards, mid-day stops."""

from __future__ import annotations

import lift_support as ls
from conftest import Cli, answer, flags


def _suspend_m02(cli: Cli) -> None:
    cli.ok("member", "update", "M-02", "--status", "inactive")


def test_inactive_member_cannot_check_report_or_operate(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    _suspend_m02(cli)
    ls.lift_error(
        cli,
        "member_not_active",
        "check-record",
        *flags(lift="LIFT-01", checker="M-02", results=ls.results(), checked_at="2026-01-10T07:30"),
    )
    ls.lift_error(
        cli,
        "member_not_active",
        "defect-add",
        "DEF-01",
        *flags(lift="LIFT-01", title="Noise", reported_by="M-02", reported_at="2026-01-10T09:00"),
    )
    ls.inspect(cli)
    ls.check(cli)
    ls.lift_error(
        cli, "member_not_active", "open", "LIFT-01", *flags(operator="M-02", at="2026-01-10T08:00")
    )
    ls.lift_error(
        cli,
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


def test_retired_lift_refuses_everything(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    cli.ok("lift", "lift-status", "LIFT-01", "retired")
    ls.lift_error(
        cli,
        "lift_retired",
        "defect-add",
        "DEF-01",
        *flags(lift="LIFT-01", title="Rust", reported_by="M-01", reported_at="2026-01-10T09:00"),
    )
    ls.lift_error(
        cli,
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
    ls.lift_error(
        cli, "lift_cannot_open", "open", "LIFT-01", *flags(operator="M-01", at="2026-01-10T08:00")
    )
    # Retired lifts owe no check and no inspection in the reports.
    assert answer(cli, 0, "lift", "checks-missing", "--as-of", "2026-01-10") == []
    assert answer(cli, 0, "lift", "inspections-due", "--as-of", "2026-01-10") == []
    summary = answer(cli, 0, "lift", "ops-summary", "--as-of", "2026-01-10")
    assert isinstance(summary, dict)
    assert ls.fields(summary, "attention", "inspection_states") == {
        "attention": 0,
        "inspection_states": {"current": 0, "overdue": 0, "failed": 0, "never": 0},
    }


def test_midday_failed_check_stops_day(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.inspect(cli)
    ls.open_day(cli)
    cli.ok("lift", "hold", "LIFT-01", *flags(wind_kmh="62", reason="Gusts", at="2026-01-10T10:00"))
    recorded = ls.check(cli, at="2026-01-10T10:30", failed=("grips",))
    assert ls.fields(recorded, "result", "critical_failures") == {
        "result": "fail",
        "critical_failures": 1,
    }
    lift = ls.lift_show(cli)
    assert ls.fields(lift, "status", "open_operation_id") == {
        "status": "maintenance",
        "open_operation_id": None,
    }
    days = cli.ok("lift", "log-list")
    assert isinstance(days, list)
    assert ls.fields(days[0], "minutes", "hold_minutes", "close_reason") == {
        "minutes": 150,
        "hold_minutes": 30,
        "close_reason": "check_failed",
    }


def test_inspection_at_must_match_inspected_on(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.lift_error(
        cli,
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
    recorded = ls.inspect(cli, on="2026-01-10", at="2026-01-10T09:00")
    assert ls.fields(recorded, "inspected_on", "next_due_on") == {
        "inspected_on": "2026-01-10",
        "next_due_on": "2026-02-09",
    }


def test_lift_list_as_of_blockers(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.inspect(cli, on="2026-01-01")
    ls.check(cli, at="2026-01-10T07:30")
    listed = cli.ok("lift", "lift-list", "--as-of", "2026-01-10")
    assert isinstance(listed, list)
    assert ls.fields(listed[0], "checked_today", "inspection_state", "open_blockers") == {
        "checked_today": True,
        "inspection_state": "current",
        "open_blockers": [],
    }
    later = cli.ok("lift", "lift-list", "--as-of", "2026-02-15")
    assert isinstance(later, list)
    assert ls.fields(
        later[0], "checked_today", "inspection_state", "inspection_overdue_days", "open_blockers"
    ) == {
        "checked_today": False,
        "inspection_state": "overdue",
        "inspection_overdue_days": 15,
        "open_blockers": ["no_check_today", "inspection_overdue"],
    }


def test_downtime_includes_idle_lifts(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.seed_lift(
        cli,
        "LIFT-02",
        kind="tbar",
        carriers="30",
        capacity_per_hour="900",
        length_m="600",
        vertical_m="120",
    )
    ls.inspect(cli)
    ls.open_day(cli)
    cli.ok("lift", "close", "LIFT-01", *flags(at="2026-01-10T16:00"))
    report = answer(cli, 0, "lift", "downtime")
    assert isinstance(report, list)
    assert [row["lift_code"] for row in report] == ["LIFT-01", "LIFT-02"]
    assert ls.fields(report[1], "days_operated", "operating_minutes", "availability_pct_x100") == {
        "days_operated": 0,
        "operating_minutes": 0,
        "availability_pct_x100": None,
    }
    assert ls.fields(report[0], "availability_pct_x100") == {"availability_pct_x100": 10000}
