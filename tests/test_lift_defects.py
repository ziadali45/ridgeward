"""Lift defects: severity gates, running-day stops, and resolution."""

import lift_support as ls
from conftest import Cli, answer, flags


def test_noncritical_defect_leaves_status(lift_cli: Cli) -> None:
    raised = ls.defect(lift_cli, severity="high", title="Cracked tower pad")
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
    lift = ls.lift_show(lift_cli)
    assert ls.fields(lift, "status", "open_defects", "open_critical_defects") == {
        "status": "standby",
        "open_defects": 1,
        "open_critical_defects": 0,
    }
    shown = lift_cli.ok("lift", "defect-show", "DEF-01")
    assert ls.fields(shown, "severity", "status") == {"severity": "high", "status": "open"}
    ls.lift_error(lift_cli, "defect_not_found", "defect-show", "DEF-99")
    ls.lift_error(
        lift_cli,
        "duplicate_defect_code",
        "defect-add",
        "DEF-01",
        *flags(lift="LIFT-01", title="Again", reported_by="M-01"),
    )


def test_critical_defect_forces_maintenance_and_resolution_frees(lift_cli: Cli) -> None:
    ls.defect(lift_cli, "DEF-01", severity="critical", title="Grip jaw crack")
    ls.defect(
        lift_cli, "DEF-02", severity="critical", title="Brake disc scoring", at="2026-01-10T09:20"
    )
    lift = ls.lift_show(lift_cli)
    assert ls.fields(lift, "status", "open_critical_defects") == {
        "status": "maintenance",
        "open_critical_defects": 2,
    }
    ls.lift_error(lift_cli, "lift_held_by_critical_defect", "lift-status", "LIFT-01", "standby")
    started = lift_cli.ok(
        "lift", "defect-advance", "DEF-01", "in_progress", *flags(at="2026-01-10T10:00")
    )
    assert ls.fields(started, "status", "resolved_at") == {
        "status": "in_progress",
        "resolved_at": None,
    }
    ls.lift_validation_error(
        lift_cli,
        "resolution_required",
        "defect-advance",
        "DEF-01",
        "resolved",
        *flags(at="2026-01-10T11:00"),
    )
    lift_cli.ok(
        "lift",
        "defect-advance",
        "DEF-01",
        "resolved",
        *flags(at="2026-01-10T11:00", resolution="Grip replaced and torqued"),
    )
    assert ls.lift_show(lift_cli)["status"] == "maintenance"  # DEF-02 still open
    resolved = lift_cli.ok(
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
    lift = ls.lift_show(lift_cli)
    assert ls.fields(lift, "status", "open_critical_defects") == {
        "status": "standby",
        "open_critical_defects": 0,
    }
    ls.lift_error(
        lift_cli,
        "invalid_state_transition",
        "defect-advance",
        "DEF-02",
        "open",
        *flags(at="2026-01-10T13:00"),
    )


def test_defect_advance_time_and_list_order(lift_cli: Cli) -> None:
    ls.defect(lift_cli, "DEF-LOW", severity="low", at="2026-01-10T08:00")
    ls.defect(lift_cli, "DEF-CRIT", severity="critical", at="2026-01-10T09:00")
    ls.defect(lift_cli, "DEF-HIGH", severity="high", at="2026-01-10T07:00")
    listed = answer(lift_cli, 1, "lift", "defect-list", "--open-only")
    assert isinstance(listed, list)
    assert [row["code"] for row in listed] == ["DEF-CRIT", "DEF-HIGH", "DEF-LOW"]
    ls.lift_validation_error(
        lift_cli,
        "invalid_interval",
        "defect-advance",
        "DEF-LOW",
        "in_progress",
        *flags(at="2026-01-10T07:59"),
    )
    by_severity = lift_cli.ok("lift", "defect-list", "--severity", "high")
    assert isinstance(by_severity, list) and len(by_severity) == 1
    searched = lift_cli.ok("lift", "defect-list", "--search", "sheave")
    assert isinstance(searched, list) and len(searched) == 3


def test_critical_defect_stops_running_day(lift_cli: Cli) -> None:
    ls.inspect(lift_cli)
    ls.open_day(lift_cli)
    ls.defect(lift_cli, severity="critical", at="2026-01-10T11:00", title="Cable strand break")
    lift = ls.lift_show(lift_cli)
    assert ls.fields(lift, "status", "open_operation_id") == {
        "status": "maintenance",
        "open_operation_id": None,
    }
    days = lift_cli.ok("lift", "log-list", "--lift", "LIFT-01")
    assert isinstance(days, list) and len(days) == 1
    assert ls.fields(days[0], "status", "closed_at", "minutes", "close_reason") == {
        "status": "closed",
        "closed_at": "2026-01-10T11:00:00",
        "minutes": 180,
        "close_reason": "critical_defect",
    }
