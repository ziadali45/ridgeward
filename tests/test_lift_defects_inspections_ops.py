"""Defects, inspections, and operating days: safety gates exact."""

from __future__ import annotations

import lift_support as ls
from conftest import Cli, answer, flags


def test_noncritical_defect_leaves_status(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    raised = ls.defect(cli, severity="high", title="Cracked tower pad")
    assert ls.fields(
        raised,
        "code",
        "lift_code",
        "title",
        "severity",
        "status",
        "reported_by_code",
        "reported_at",
        "resolved_at",
        "resolution",
    ) == {
        "code": "DEF-01",
        "lift_code": "LIFT-01",
        "title": "Cracked tower pad",
        "severity": "high",
        "status": "open",
        "reported_by_code": "M-02",
        "reported_at": "2026-01-10T09:00:00",
        "resolved_at": None,
        "resolution": "",
    }
    lift = ls.lift_show(cli)
    assert ls.fields(lift, "status", "open_defects", "open_critical_defects") == {
        "status": "standby",
        "open_defects": 1,
        "open_critical_defects": 0,
    }
    shown = cli.ok("lift", "defect-show", "DEF-01")
    assert ls.fields(shown, "severity", "status") == {"severity": "high", "status": "open"}
    ls.lift_error(cli, "defect_not_found", "defect-show", "DEF-99")
    ls.lift_error(
        cli,
        "duplicate_defect_code",
        "defect-add",
        "DEF-01",
        *flags(lift="LIFT-01", title="Again", reported_by="M-01"),
    )


def test_critical_defect_forces_maintenance_and_resolution_frees(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.defect(cli, "DEF-01", severity="critical", title="Grip jaw crack")
    ls.defect(cli, "DEF-02", severity="critical", title="Brake disc scoring", at="2026-01-10T09:20")
    lift = ls.lift_show(cli)
    assert ls.fields(lift, "status", "open_critical_defects") == {
        "status": "maintenance",
        "open_critical_defects": 2,
    }
    ls.lift_error(cli, "lift_held_by_critical_defect", "lift-status", "LIFT-01", "standby")
    started = cli.ok(
        "lift", "defect-advance", "DEF-01", "in_progress", *flags(at="2026-01-10T10:00")
    )
    assert ls.fields(started, "status", "resolved_at") == {
        "status": "in_progress",
        "resolved_at": None,
    }
    ls.lift_error(
        cli,
        "resolution_required",
        "defect-advance",
        "DEF-01",
        "resolved",
        *flags(at="2026-01-10T11:00"),
        exit_code=2,
    )
    cli.ok(
        "lift",
        "defect-advance",
        "DEF-01",
        "resolved",
        *flags(at="2026-01-10T11:00", resolution="Grip replaced and torqued"),
    )
    assert ls.lift_show(cli)["status"] == "maintenance"  # DEF-02 still open
    resolved = cli.ok(
        "lift",
        "defect-advance",
        "DEF-02",
        "resolved",
        *flags(at="2026-01-10T12:30", resolution="Disc skimmed"),
    )
    assert ls.fields(resolved, "status", "resolved_at", "resolution") == {
        "status": "resolved",
        "resolved_at": "2026-01-10T12:30:00",
        "resolution": "Disc skimmed",
    }
    lift = ls.lift_show(cli)
    assert ls.fields(lift, "status", "open_critical_defects") == {
        "status": "standby",
        "open_critical_defects": 0,
    }
    ls.lift_error(
        cli,
        "invalid_state_transition",
        "defect-advance",
        "DEF-02",
        "open",
        *flags(at="2026-01-10T13:00"),
    )


def test_defect_advance_time_and_list_order(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.defect(cli, "DEF-LOW", severity="low", at="2026-01-10T08:00")
    ls.defect(cli, "DEF-CRIT", severity="critical", at="2026-01-10T09:00")
    ls.defect(cli, "DEF-HIGH", severity="high", at="2026-01-10T07:00")
    listed = answer(cli, 1, "lift", "defect-list", "--open-only")
    assert isinstance(listed, list)
    assert [row["code"] for row in listed] == ["DEF-CRIT", "DEF-HIGH", "DEF-LOW"]
    ls.lift_error(
        cli,
        "invalid_interval",
        "defect-advance",
        "DEF-LOW",
        "in_progress",
        *flags(at="2026-01-10T07:59"),
        exit_code=2,
    )
    by_severity = cli.ok("lift", "defect-list", "--severity", "high")
    assert isinstance(by_severity, list) and len(by_severity) == 1
    searched = cli.ok("lift", "defect-list", "--search", "sheave")
    assert isinstance(searched, list) and len(searched) == 3


def test_critical_defect_stops_running_day(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.inspect(cli)
    ls.open_day(cli)
    ls.defect(cli, severity="critical", at="2026-01-10T11:00", title="Cable strand break")
    lift = ls.lift_show(cli)
    assert ls.fields(lift, "status", "open_operation_id") == {
        "status": "maintenance",
        "open_operation_id": None,
    }
    days = cli.ok("lift", "log-list", "--lift", "LIFT-01")
    assert isinstance(days, list) and len(days) == 1
    assert ls.fields(days[0], "status", "closed_at", "minutes", "close_reason") == {
        "status": "closed",
        "closed_at": "2026-01-10T11:00:00",
        "minutes": 180,
        "close_reason": "critical_defect",
    }


def test_inspection_due_dates_exact(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    monthly = ls.inspect(cli, on="2026-01-01")
    assert ls.fields(monthly, "kind", "inspected_on", "result", "next_due_on") == {
        "kind": "monthly",
        "inspected_on": "2026-01-01",
        "result": "pass",
        "next_due_on": "2026-01-31",
    }
    annual = ls.inspect(cli, kind="annual", on="2025-06-15")
    assert ls.fields(annual, "next_due_on") == {"next_due_on": "2026-06-15"}
    listed = cli.ok("lift", "inspection-list", "--lift", "LIFT-01")
    assert isinstance(listed, list)
    assert [row["kind"] for row in listed] == ["monthly", "annual"]
    lift = ls.lift_show(cli)
    assert ls.fields(lift, "last_inspection_kind", "inspection_next_due_on") == {
        "last_inspection_kind": "monthly",
        "inspection_next_due_on": "2026-01-31",
    }


def test_inspection_overdue_blocks_open(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.inspect(cli, on="2025-12-01")  # due 2025-12-31
    due = answer(cli, 1, "lift", "inspections-due", "--as-of", "2026-01-10")
    assert due == [
        {
            "lift_code": "LIFT-01",
            "name": "Lift LIFT-01",
            "status": "standby",
            "inspection_state": "overdue",
            "last_inspection_kind": "monthly",
            "last_inspection_on": "2025-12-01",
            "last_inspection_result": "pass",
            "inspection_next_due_on": "2025-12-31",
            "inspection_overdue_days": 10,
            "as_of": "2026-01-10",
        }
    ]
    ls.check(cli)
    ls.lift_error(
        cli, "lift_cannot_open", "open", "LIFT-01", *flags(operator="M-01", at="2026-01-10T08:00")
    )
    ls.inspect(cli, on="2026-01-10")
    assert answer(cli, 0, "lift", "inspections-due", "--as-of", "2026-01-10") == []
    opened = cli.ok("lift", "open", "LIFT-01", *flags(operator="M-01", at="2026-01-10T08:05"))
    assert ls.fields(opened, "status") == {"status": "open"}


def test_failed_inspection_closes_until_pass(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.inspect(cli, result="fail", on="2026-01-05")
    lift = ls.lift_show(cli)
    assert ls.fields(lift, "status", "inspection_state") == {
        "status": "closed",
        "inspection_state": "failed",
    }
    ls.lift_error(cli, "lift_held_by_failed_inspection", "lift-status", "LIFT-01", "standby")
    due = answer(cli, 1, "lift", "inspections-due", "--as-of", "2026-01-10")
    assert isinstance(due, list) and due[0]["inspection_state"] == "failed"
    ls.inspect(cli, result="pass", on="2026-01-09")
    listed = cli.ok("lift", "lift-list", "--as-of", "2026-01-10")
    assert isinstance(listed, list)
    assert ls.fields(listed[0], "status", "inspection_state") == {
        "status": "standby",
        "inspection_state": "current",
    }


def test_failed_inspection_pass_with_critical_defect_goes_maintenance(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.defect(cli, severity="critical")
    ls.inspect(cli, result="fail", on="2026-01-10")
    assert ls.lift_show(cli)["status"] == "closed"
    ls.inspect(cli, result="pass", on="2026-01-10")
    assert ls.lift_show(cli)["status"] == "maintenance"


def test_failed_inspection_stops_running_day(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.inspect(cli)
    ls.open_day(cli)
    ls.lift_error(
        cli,
        "missing_field",
        "inspection-record",
        *flags(
            lift="LIFT-01",
            inspector="M-01",
            kind="monthly",
            result="fail",
            inspected_on="2026-01-10",
        ),
        exit_code=2,
    )
    ls.inspect(cli, result="fail", on="2026-01-10", at="2026-01-10T13:00")
    lift = ls.lift_show(cli)
    assert ls.fields(lift, "status", "open_operation_id") == {
        "status": "closed",
        "open_operation_id": None,
    }
    days = cli.ok("lift", "log-list")
    assert isinstance(days, list)
    assert ls.fields(days[0], "minutes", "close_reason") == {
        "minutes": 300,
        "close_reason": "inspection_failed",
    }


def test_open_gates_each_blocker(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    # No check, no inspection.
    ls.lift_error(
        cli, "lift_cannot_open", "open", "LIFT-01", *flags(operator="M-01", at="2026-01-10T08:00")
    )
    ls.inspect(cli)
    # Inspection current, still no check today.
    ls.lift_error(
        cli, "lift_cannot_open", "open", "LIFT-01", *flags(operator="M-01", at="2026-01-10T08:00")
    )
    ls.check(cli, at="2026-01-09T07:30")  # yesterday's check does not count
    ls.lift_error(
        cli, "lift_cannot_open", "open", "LIFT-01", *flags(operator="M-01", at="2026-01-10T08:00")
    )
    ls.check(cli)
    # Wind at the 55 km/h limit refuses; 54 opens.
    ls.lift_error(
        cli,
        "wind_over_limit",
        "open",
        "LIFT-01",
        *flags(operator="M-01", at="2026-01-10T08:00", wind_kmh="55"),
    )
    opened = cli.ok(
        "lift", "open", "LIFT-01", *flags(operator="M-01", at="2026-01-10T08:00", wind_kmh="54")
    )
    assert ls.fields(opened, "status", "operator_code", "active_hold") == {
        "status": "open",
        "operator_code": "M-01",
        "active_hold": False,
    }
    assert ls.lift_show(cli)["status"] == "operating"
    ls.lift_error(
        cli, "lift_cannot_open", "open", "LIFT-01", *flags(operator="M-01", at="2026-01-10T09:00")
    )
    ls.lift_error(cli, "invalid_state_transition", "lift-status", "LIFT-01", "standby")
    ls.lift_error(
        cli, "lift_operating", "lift-update", "LIFT-01", "--wind-limit-kmh", "70", exit_code=2
    )


def test_open_after_failed_check_blocked(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.inspect(cli)
    ls.check(cli, failed=("towers",))
    cli.ok("lift", "lift-status", "LIFT-01", "standby")
    ls.lift_error(
        cli, "lift_cannot_open", "open", "LIFT-01", *flags(operator="M-01", at="2026-01-10T08:00")
    )


def test_hold_resume_close_exact_minutes(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.inspect(cli)
    ls.open_day(cli, wind="20")
    ls.lift_error(cli, "lift_not_held", "resume", "LIFT-01", *flags(at="2026-01-10T09:00"))
    held = cli.ok(
        "lift",
        "hold",
        "LIFT-01",
        *flags(wind_kmh="62", reason="Ridge gusts", at="2026-01-10T10:00"),
    )
    assert ls.fields(
        held,
        "lift_code",
        "started_at",
        "ended_at",
        "minutes",
        "wind_kmh",
        "wind_limit_kmh",
        "over_limit",
        "reason",
    ) == {
        "lift_code": "LIFT-01",
        "started_at": "2026-01-10T10:00:00",
        "ended_at": None,
        "minutes": None,
        "wind_kmh": 62,
        "wind_limit_kmh": 55,
        "over_limit": True,
        "reason": "Ridge gusts",
    }
    ls.lift_error(
        cli,
        "lift_already_held",
        "hold",
        "LIFT-01",
        *flags(wind_kmh="70", reason="More", at="2026-01-10T10:10"),
    )
    ls.lift_error(
        cli, "invalid_interval", "resume", "LIFT-01", *flags(at="2026-01-10T10:00"), exit_code=2
    )
    resumed = cli.ok("lift", "resume", "LIFT-01", *flags(at="2026-01-10T10:45"))
    assert ls.fields(resumed, "ended_at", "minutes") == {
        "ended_at": "2026-01-10T10:45:00",
        "minutes": 45,
    }
    # A second, below-limit hold is allowed and says so.
    calm = cli.ok(
        "lift",
        "hold",
        "LIFT-01",
        *flags(wind_kmh="40", reason="Icing on grips", at="2026-01-10T14:00"),
    )
    assert ls.fields(calm, "over_limit") == {"over_limit": False}
    closed = cli.ok("lift", "close", "LIFT-01", *flags(at="2026-01-10T16:00"))
    assert ls.fields(
        closed,
        "status",
        "minutes",
        "hold_minutes",
        "running_minutes",
        "holds",
        "active_hold",
        "close_reason",
    ) == {
        "status": "closed",
        "minutes": 480,
        "hold_minutes": 165,
        "running_minutes": 315,
        "holds": 2,
        "active_hold": False,
        "close_reason": "scheduled",
    }
    assert ls.lift_show(cli)["status"] == "standby"
    ls.lift_error(cli, "lift_not_operating", "close", "LIFT-01", *flags(at="2026-01-10T17:00"))
    ls.lift_error(
        cli,
        "lift_not_operating",
        "hold",
        "LIFT-01",
        *flags(wind_kmh="60", reason="Late", at="2026-01-10T17:00"),
    )


def test_close_time_must_follow_open_same_day(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.inspect(cli)
    ls.open_day(cli)
    ls.lift_error(
        cli, "invalid_interval", "close", "LIFT-01", *flags(at="2026-01-10T08:00"), exit_code=2
    )
    ls.lift_error(
        cli, "invalid_interval", "close", "LIFT-01", *flags(at="2026-01-11T08:00"), exit_code=2
    )
    ls.lift_error(
        cli,
        "invalid_interval",
        "hold",
        "LIFT-01",
        *flags(wind_kmh="60", reason="Early", at="2026-01-10T07:59"),
        exit_code=2,
    )
    closed = cli.ok(
        "lift", "close", "LIFT-01", *flags(at="2026-01-10T09:30", reason="Storm inbound")
    )
    assert ls.fields(closed, "minutes", "close_reason") == {
        "minutes": 90,
        "close_reason": "Storm inbound",
    }


def test_second_lift_independent(cli: Cli) -> None:
    ls.seed_lift_base(cli)
    ls.seed_lift(cli, "LIFT-02", kind="gondola", carriers="40", wind_limit_kmh="70")
    ls.inspect(cli)
    ls.inspect(cli, lift="LIFT-02")
    ls.open_day(cli)
    ls.open_day(cli, lift="LIFT-02", at="08:15")
    ls.defect(cli, severity="critical", at="2026-01-10T10:00")
    assert ls.lift_show(cli, "LIFT-01")["status"] == "maintenance"
    assert ls.lift_show(cli, "LIFT-02")["status"] == "operating"
    days = cli.ok("lift", "log-list", "--status", "open")
    assert isinstance(days, list)
    assert [row["lift_code"] for row in days] == ["LIFT-02"]
