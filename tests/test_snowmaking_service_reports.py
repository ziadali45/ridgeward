"""Gun service tasks, the critical hold, and snowmaking reports."""

from __future__ import annotations

from conftest import Cli, answer, flags, seed_member, seed_zone
from snowmaking_support import (
    plan_run,
    record_run,
    seed_gun,
    seed_service,
    seed_snow_base,
    seed_source,
    seed_window,
    snow_error,
)


def test_critical_service_holds_gun_until_last_closes(snow_cli: Cli) -> None:
    first = seed_service(snow_cli, priority="critical", title="Cracked nozzle ring")
    assert first["status"] == "open"
    assert first["gun_status"] == "maintenance"
    assert snow_cli.ok("snowmaking", "gun-show", "GUN-01")["status"] == "maintenance"
    second = seed_service(snow_cli, "SVC-02", priority="critical", title="Burst hose")
    assert second["gun_status"] == "maintenance"
    snow_error(snow_cli, "gun_held_by_critical_service", "gun-status", "GUN-01", "ready")
    done_first = snow_cli.ok(
        "snowmaking", "service-advance", "SVC-01", "done", "--on", "2026-01-15"
    )
    assert done_first["status"] == "done"
    assert done_first["completed_on"] == "2026-01-15"
    assert done_first["gun_status"] == "maintenance"
    assert done_first["held_by_critical_service"] is True
    snow_cli.ok("snowmaking", "service-advance", "SVC-02", "in_progress")
    done_second = snow_cli.ok(
        "snowmaking", "service-advance", "SVC-02", "done", "--on", "2026-01-16"
    )
    assert done_second["gun_status"] == "ready"
    assert done_second["held_by_critical_service"] is False
    gun = snow_cli.ok("snowmaking", "gun-show", "GUN-01")
    assert gun["status"] == "ready"
    assert gun["open_critical_service"] == 0
    assert [row["code"] for row in gun["service_tasks"]] == ["SVC-01", "SVC-02"]


def test_normal_service_does_not_hold_gun(snow_cli: Cli) -> None:
    task = seed_service(snow_cli, assigned="M-01")
    assert task["gun_status"] == "ready"
    assert task["assigned_member_code"] == "M-01"
    listed = snow_cli.ok("snowmaking", "service-list", "--as-of", "2026-01-12")
    assert listed[0]["overdue"] is False
    cancelled = snow_cli.ok("snowmaking", "service-advance", "SVC-01", "cancelled")
    assert cancelled["status"] == "cancelled"
    assert cancelled["completed_on"] is None
    assert cancelled["gun_status"] == "ready"
    snow_error(snow_cli, "invalid_state_transition", "service-advance", "SVC-01", "done")


def test_critical_service_during_run_drops_gun_after_completion(snow_cli: Cli) -> None:
    plan_run(snow_cli)
    snow_cli.ok("snowmaking", "run-start", "RUN-01")
    task = seed_service(snow_cli, priority="critical", title="Oil leak at pump")
    assert task["gun_status"] == "running"
    completed = snow_cli.ok(
        "snowmaking",
        "run-complete",
        "RUN-01",
        *flags(
            ended_at="2026-01-11T02:00",
            wet_bulb_c_x10="-45",
            water_litres="96000",
            energy_kwh_x10="4800",
            snow_depth_cm="12",
        ),
    )
    assert completed["gun_status"] == "maintenance"
    assert snow_cli.ok("snowmaking", "gun-show", "GUN-01")["status"] == "maintenance"


def test_service_overdue_and_list_filters(snow_cli: Cli) -> None:
    seed_service(snow_cli, due_on="2026-01-08", priority="high")
    seed_service(snow_cli, "SVC-02", due_on="2026-01-25", priority="low")
    seed_service(snow_cli, "SVC-03", due_on="2026-01-09", priority="critical")
    assert answer(snow_cli, 0, "snowmaking", "service-overdue", "--as-of", "2026-01-08") == []
    overdue = answer(snow_cli, 1, "snowmaking", "service-overdue", "--as-of", "2026-01-12")
    assert [(row["code"], row["overdue_days"]) for row in overdue] == [
        ("SVC-03", 3),
        ("SVC-01", 4),
    ]
    listed = answer(
        snow_cli, 1, "snowmaking", "service-list", "--overdue-only", "--as-of", "2026-01-12"
    )
    assert [row["code"] for row in listed] == ["SVC-03", "SVC-01"]
    highs = snow_cli.ok("snowmaking", "service-list", "--priority", "high", "--as-of", "2026-01-12")
    assert [row["code"] for row in highs] == ["SVC-01"]
    assert highs[0]["overdue"] is True
    snow_cli.ok("snowmaking", "service-advance", "SVC-03", "done", "--on", "2026-01-12")
    still = answer(snow_cli, 1, "snowmaking", "service-overdue", "--as-of", "2026-01-12")
    assert [row["code"] for row in still] == ["SVC-01"]


def test_service_create_and_advance_refusals(snow_cli: Cli) -> None:
    seed_member(snow_cli, "M-02", certs=())
    snow_cli.ok("member", "update", "M-02", "--status", "inactive")
    inactive = flags(gun="GUN-01", title="Filter swap", due_on="2026-01-20", assigned="M-02")
    snow_error(snow_cli, "member_not_active", "service-add", "SVC-01", *inactive)
    backwards = flags(
        gun="GUN-01", title="Filter swap", opened_on="2026-01-10", due_on="2026-01-09"
    )
    snow_error(snow_cli, "due_before_opened", "service-add", "SVC-01", *backwards, exit_code=2)
    seed_service(snow_cli)
    dupe = flags(gun="GUN-01", title="Again", due_on="2026-01-20")
    snow_error(snow_cli, "duplicate_service_code", "service-add", "SVC-01", *dupe)
    early = flags(on="2026-01-04")
    snow_error(
        snow_cli,
        "completed_before_opened",
        "service-advance",
        "SVC-01",
        "done",
        *early,
        exit_code=2,
    )
    snow_error(
        snow_cli,
        "gun_not_found",
        "service-add",
        "SVC-09",
        *flags(gun="GUN-99", title="Lost", due_on="2026-01-20"),
    )
    snow_cli.ok("snowmaking", "gun-status", "GUN-01", "retired")
    snow_error(
        snow_cli,
        "gun_retired",
        "service-add",
        "SVC-09",
        *flags(gun="GUN-01", title="Too late", due_on="2026-01-20"),
    )


def _seed_production(cli: Cli) -> None:
    seed_snow_base(cli)
    seed_zone(cli, "T-02")
    seed_gun(cli, "GUN-02", zone="T-02", kind="tower", rated_flow_lpm="650")
    record_run(cli)
    record_run(
        cli,
        "RUN-02",
        ended_at="2026-01-13T02:00",
        started_at="2026-01-12T22:00",
        gun="GUN-02",
        wet_bulb_c_x10="-35",
        water_litres="120000",
        energy_kwh_x10="6000",
        snow_depth_cm="15",
    )
    record_run(
        cli,
        "RUN-03",
        started_at="2026-01-12T22:00",
        ended_at="2026-01-13T02:00",
        wet_bulb_c_x10="-25",
        water_litres="72000",
        energy_kwh_x10="3600",
        snow_depth_cm="9",
    )


def test_production_report_groupings(cli: Cli) -> None:
    _seed_production(cli)
    by_zone = cli.ok("snowmaking", "production", "--by", "zone")
    assert by_zone == [
        {
            "key": "T-01",
            "runs": 2,
            "minutes": 480,
            "water_litres": 168_000,
            "energy_kwh_x10": 8400,
            "snow_depth_cm": 21,
            "flow_lpm_x10": 3500,
            "kwh_per_m3_x100": 500,
        },
        {
            "key": "T-02",
            "runs": 1,
            "minutes": 240,
            "water_litres": 120_000,
            "energy_kwh_x10": 6000,
            "snow_depth_cm": 15,
            "flow_lpm_x10": 5000,
            "kwh_per_m3_x100": 500,
        },
    ]
    by_day = cli.ok("snowmaking", "production", "--by", "day")
    assert [(row["key"], row["runs"], row["water_litres"]) for row in by_day] == [
        ("2026-01-10", 1, 96_000),
        ("2026-01-12", 2, 192_000),
    ]
    by_gun = cli.ok(
        "snowmaking",
        "production",
        "--by",
        "gun",
        "--from-on",
        "2026-01-12",
        "--to-on",
        "2026-01-12",
    )
    assert [(row["key"], row["water_litres"], row["flow_lpm_x10"]) for row in by_gun] == [
        ("GUN-01", 72_000, 3000),
        ("GUN-02", 120_000, 5000),
    ]
    assert cli.ok("snowmaking", "production", "--from-on", "2026-02-01") == []


def test_season_totals(cli: Cli) -> None:
    _seed_production(cli)
    season = cli.ok("snowmaking", "season")
    assert season["runs"] == 3
    assert season["minutes"] == 720
    assert season["water_litres"] == 288_000
    assert season["energy_kwh_x10"] == 14_400
    assert season["snow_depth_cm"] == 36
    assert season["flow_lpm_x10"] == 4000
    assert season["kwh_per_m3_x100"] == 500
    assert season["guns_used"] == 2
    assert season["sources_used"] == 1
    assert season["zones_covered"] == 2
    assert season["avg_wet_bulb_c_x10"] == -35
    assert season["coldest_wet_bulb_c_x10"] == -45
    assert [(row["key"], row["runs"]) for row in season["by_kind"]] == [
        ("fan", 2),
        ("tower", 1),
    ]
    empty = cli.ok("snowmaking", "season", "--from-on", "2026-03-01")
    assert empty["runs"] == 0
    assert empty["flow_lpm_x10"] is None
    assert empty["avg_wet_bulb_c_x10"] is None
    assert empty["by_kind"] == []


def test_utilization_report(cli: Cli) -> None:
    _seed_production(cli)
    rows = cli.ok("snowmaking", "utilization", "--from-on", "2026-01-10", "--to-on", "2026-01-16")
    assert rows == [
        {
            "gun_code": "GUN-01",
            "kind": "fan",
            "status": "ready",
            "runs": 2,
            "run_minutes": 480,
            "period_minutes": 10_080,
            "utilization_pct_x10": 48,
            "water_litres": 168_000,
        },
        {
            "gun_code": "GUN-02",
            "kind": "tower",
            "status": "ready",
            "runs": 1,
            "run_minutes": 240,
            "period_minutes": 10_080,
            "utilization_pct_x10": 24,
            "water_litres": 120_000,
        },
    ]
    snow_error(
        cli,
        "invalid_interval",
        "utilization",
        "--from-on",
        "2026-01-16",
        "--to-on",
        "2026-01-10",
        exit_code=2,
    )


def test_summary_attention_exit_codes(cli: Cli) -> None:
    _seed_production(cli)
    seed_window(cli, "WIN-09", starts_at="2026-01-15T20:00", ends_at="2026-01-16T06:00")
    plan_run(
        cli, "RUN-09", starts_at="2026-01-15T22:00", ends_at="2026-01-16T02:00", window="WIN-09"
    )
    quiet = answer(cli, 0, "snowmaking", "summary", "--as-of", "2026-01-13")
    assert quiet["guns_by_status"] == {"ready": 2}
    assert quiet["runs_by_status"] == {"completed": 3, "planned": 1}
    assert quiet["low_sources"] == []
    assert quiet["overdue_service"] == 0
    assert quiet["planned_runs_next_7d"] == 1
    assert quiet["completed_runs_last_7d"] == 3
    assert quiet["water_litres_last_7d"] == 288_000
    assert quiet["suitable_windows_upcoming"] == 1
    assert quiet["attention"] == 0
    seed_service(cli, due_on="2026-01-12")
    seed_source(cli, "SRC-02", capacity_litres="100000", level_litres="15000")
    loud = answer(cli, 1, "snowmaking", "summary", "--as-of", "2026-01-13")
    assert loud["low_sources"] == ["SRC-02"]
    assert loud["overdue_service"] == 1
    assert loud["sources_total"] == 2
    assert loud["attention"] == 2
