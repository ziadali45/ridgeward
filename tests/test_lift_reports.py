"""Lift reports: summary attention, downtime, availability, holds."""

from __future__ import annotations

import lift_support as ls
from conftest import Cli, answer, flags


def _run_day(cli: Cli, day: str, holds: tuple[tuple[str, str, str], ...]) -> None:
    """One 08:00-16:00 day (480 minutes) with (start, end, wind) holds."""
    ls.open_day(cli, day=day)
    for start, end, wind in holds:
        cli.ok("lift", "hold", "LIFT-01", *flags(wind_kmh=wind, reason="Wind", at=f"{day}T{start}"))
        cli.ok("lift", "resume", "LIFT-01", *flags(at=f"{day}T{end}"))
    cli.ok("lift", "close", "LIFT-01", *flags(at=f"{day}T16:00"))


def test_downtime_and_availability_exact(lift_cli: Cli) -> None:
    ls.inspect(lift_cli)
    _run_day(lift_cli, "2026-01-10", (("10:00", "10:45", "62"),))
    _run_day(lift_cli, "2026-01-11", (("09:00", "09:30", "58"), ("13:00", "13:15", "71")))
    report = answer(
        lift_cli, 1, "lift", "downtime", "--from-on", "2026-01-10", "--to-on", "2026-01-11"
    )
    assert report == [
        {
            "lift_code": "LIFT-01",
            "name": "Lift LIFT-01",
            "status": "standby",
            "from_on": "2026-01-10",
            "to_on": "2026-01-11",
            "days_operated": 2,
            "operating_minutes": 960,
            "downtime_minutes": 90,
            "running_minutes": 870,
            "availability_pct_x100": 9063,
            "holds": 3,
            "longest_hold_minutes": 45,
            "open_operations": 0,
        }
    ]
    one_day = answer(
        lift_cli,
        1,
        "lift",
        "downtime",
        "--lift",
        "LIFT-01",
        "--from-on",
        "2026-01-11",
        "--to-on",
        "2026-01-11",
    )
    assert isinstance(one_day, list)
    assert ls.fields(
        one_day[0], "operating_minutes", "downtime_minutes", "availability_pct_x100", "holds"
    ) == {
        "operating_minutes": 480,
        "downtime_minutes": 45,
        "availability_pct_x100": 9063,
        "holds": 2,
    }
    quiet = answer(
        lift_cli, 0, "lift", "downtime", "--from-on", "2026-02-01", "--to-on", "2026-02-28"
    )
    assert isinstance(quiet, list)
    assert ls.fields(quiet[0], "operating_minutes", "availability_pct_x100") == {
        "operating_minutes": 0,
        "availability_pct_x100": None,
    }
    ls.lift_error(lift_cli, "lift_not_found", "downtime", "--lift", "GHOST-01")
    ls.lift_error(
        lift_cli,
        "invalid_interval",
        "downtime",
        "--from-on",
        "2026-01-11",
        "--to-on",
        "2026-01-10",
        exit_code=2,
    )


def test_downtime_clean_day_exits_zero(lift_cli: Cli) -> None:
    ls.inspect(lift_cli)
    _run_day(lift_cli, "2026-01-10", ())
    report = answer(lift_cli, 0, "lift", "downtime")
    assert isinstance(report, list)
    assert ls.fields(report[0], "downtime_minutes", "availability_pct_x100") == {
        "downtime_minutes": 0,
        "availability_pct_x100": 10000,
    }


def test_wind_holds_report(lift_cli: Cli) -> None:
    ls.seed_lift(lift_cli, "LIFT-02", kind="gondola", carriers="40", wind_limit_kmh="70")
    ls.inspect(lift_cli)
    ls.inspect(lift_cli, lift="LIFT-02")
    _run_day(lift_cli, "2026-01-10", (("10:00", "10:45", "62"), ("14:00", "14:10", "40")))
    ls.open_day(lift_cli, lift="LIFT-02", day="2026-01-10")
    lift_cli.ok(
        "lift",
        "hold",
        "LIFT-02",
        *flags(wind_kmh="75", reason="Summit gusts", at="2026-01-10T11:00"),
    )
    report = answer(
        lift_cli, 1, "lift", "wind-holds", "--from-on", "2026-01-10", "--to-on", "2026-01-10"
    )
    assert report == [
        {
            "lift_code": "LIFT-01",
            "wind_limit_kmh": 55,
            "from_on": "2026-01-10",
            "to_on": "2026-01-10",
            "holds": 2,
            "active_holds": 0,
            "hold_minutes": 55,
            "longest_hold_minutes": 45,
            "max_wind_kmh": 62,
            "over_limit_holds": 1,
        },
        {
            "lift_code": "LIFT-02",
            "wind_limit_kmh": 70,
            "from_on": "2026-01-10",
            "to_on": "2026-01-10",
            "holds": 1,
            "active_holds": 1,
            "hold_minutes": 0,
            "longest_hold_minutes": 0,
            "max_wind_kmh": 75,
            "over_limit_holds": 1,
        },
    ]
    assert (
        answer(
            lift_cli, 0, "lift", "wind-holds", "--from-on", "2026-03-01", "--to-on", "2026-03-31"
        )
        == []
    )


def test_summary_quiet_and_attention(lift_cli: Cli) -> None:
    ls.inspect(lift_cli)
    ls.check(lift_cli)
    quiet = answer(lift_cli, 0, "lift", "ops-summary", "--as-of", "2026-01-10")
    assert quiet == {
        "as_of": "2026-01-10",
        "lifts_total": 1,
        "by_status": {"operating": 0, "standby": 1, "maintenance": 0, "closed": 0, "retired": 0},
        "by_kind": {"chairlift": 1, "gondola": 0, "tbar": 0, "magic_carpet": 0},
        "operating_now": 0,
        "on_hold_now": 0,
        "inspection_states": {"current": 1, "overdue": 0, "failed": 0, "never": 0},
        "inspections_due": 0,
        "open_defects": 0,
        "open_critical_defects": 0,
        "lifts_not_checked_today": 0,
        "checks_failed_today": 0,
        "attention": 0,
    }
    # Next day: unchecked standby lift is one attention item.
    stale = answer(lift_cli, 1, "lift", "ops-summary", "--as-of", "2026-01-11")
    assert isinstance(stale, dict)
    assert ls.fields(stale, "lifts_not_checked_today", "attention") == {
        "lifts_not_checked_today": 1,
        "attention": 1,
    }


def test_summary_counts_every_problem(lift_cli: Cli) -> None:
    ls.seed_lift(lift_cli, "LIFT-02", kind="gondola", carriers="40")
    ls.seed_tbar(lift_cli, "LIFT-03")
    # LIFT-01: overdue inspection, critical defect, in maintenance.
    ls.inspect(lift_cli, on="2025-12-01")
    ls.defect(lift_cli, severity="critical")
    # LIFT-02: never inspected, standby, unchecked today.
    # LIFT-03: current inspection, failed check today, maintenance.
    ls.inspect(lift_cli, lift="LIFT-03", on="2026-01-01")
    ls.check(lift_cli, lift="LIFT-03", failed=("cable",))
    summary = answer(lift_cli, 1, "lift", "ops-summary", "--as-of", "2026-01-10")
    assert isinstance(summary, dict)
    assert ls.fields(
        summary,
        "lifts_total",
        "by_status",
        "inspection_states",
        "inspections_due",
        "open_defects",
        "open_critical_defects",
        "lifts_not_checked_today",
        "checks_failed_today",
        "attention",
    ) == {
        "lifts_total": 3,
        "by_status": {"operating": 0, "standby": 1, "maintenance": 2, "closed": 0, "retired": 0},
        "inspection_states": {"current": 1, "overdue": 1, "failed": 0, "never": 1},
        "inspections_due": 2,
        "open_defects": 1,
        "open_critical_defects": 1,
        "lifts_not_checked_today": 1,
        "checks_failed_today": 1,
        "attention": 5,
    }


def test_summary_operating_and_on_hold(lift_cli: Cli) -> None:
    ls.inspect(lift_cli)
    ls.open_day(lift_cli)
    lift_cli.ok(
        "lift", "hold", "LIFT-01", *flags(wind_kmh="62", reason="Gusts", at="2026-01-10T10:00")
    )
    summary = answer(lift_cli, 0, "lift", "ops-summary", "--as-of", "2026-01-10")
    assert isinstance(summary, dict)
    assert ls.fields(summary, "operating_now", "on_hold_now", "attention") == {
        "operating_now": 1,
        "on_hold_now": 1,
        "attention": 0,
    }
    downtime = answer(lift_cli, 0, "lift", "downtime", "--lift", "LIFT-01")
    assert isinstance(downtime, list)
    assert ls.fields(downtime[0], "open_operations", "operating_minutes") == {
        "open_operations": 1,
        "operating_minutes": 0,
    }


def test_audit_trail_for_lift_mutations(lift_cli: Cli) -> None:
    ls.inspect(lift_cli)
    ls.open_day(lift_cli)
    lift_cli.ok("lift", "close", "LIFT-01", *flags(at="2026-01-10T16:00"))
    entries = lift_cli.ok("audit", "list", "--entity", "lift")
    assert isinstance(entries, list)
    actions = [(entry["action"], entry["actor"]) for entry in entries]
    assert actions == [
        ("status", "dispatch"),
        ("status", "dispatch"),
        ("create", "dispatch"),
    ]
    details = [entry["detail"] for entry in entries]
    assert details[0] == {
        "code": "LIFT-01",
        "from": "operating",
        "to": "standby",
        "reason": "closed",
    }
    assert details[1] == {
        "code": "LIFT-01",
        "from": "standby",
        "to": "operating",
        "reason": "opened",
    }
    operations = lift_cli.ok("audit", "list", "--entity", "lift_operation")
    assert isinstance(operations, list)
    assert [entry["action"] for entry in operations] == ["close", "open"]
    assert operations[0]["detail"] == {
        "lift": "LIFT-01",
        "reason": "scheduled",
        "minutes": 480,
    }


def test_mutations_require_actor(lift_cli: Cli) -> None:
    assert (
        lift_cli.error("lift", "lift-status", "LIFT-01", "closed", actor=None, exit_code=2)
        == "actor_required"
    )
    code, payload, _err = lift_cli.json("lift", "lift-list", actor=None)
    assert code == 0
    assert isinstance(payload, list) and len(payload) == 1


def test_text_output_smoke(lift_cli: Cli) -> None:
    code, out, _err = lift_cli.run("lift", "lift-list")
    assert code == 0
    assert "LIFT-01" in out and "standby" in out
