"""Production runs: planning, starting, completing, recording, refusals."""

from __future__ import annotations

from conftest import Cli, coded_seed, flags, seed_member
from snowmaking_support import (
    plan_run,
    record_run,
    seed_gun,
    seed_source,
    seed_window,
    snow_error,
    snow_validation_error,
)

_complete = coded_seed(
    "snowmaking",
    "run-complete",
    "RUN-01",
    snow_depth_cm="12",
    energy_kwh_x10="4800",
    water_litres="96000",
    wet_bulb_c_x10="-45",
    ended_at="2026-01-11T02:00",
)


_PLAN_DEFAULTS = {
    "operator": "M-01",
    "gun": "GUN-01",
    "source": "SRC-01",
    "starts_at": "2026-01-10T22:00",
    "ends_at": "2026-01-11T02:00",
}
_RECORD_DEFAULTS = {
    "snow_depth_cm": "12",
    **_PLAN_DEFAULTS,
    "started_at": "2026-01-10T22:00",
    "ended_at": "2026-01-11T02:00",
    "wet_bulb_c_x10": "-45",
    "water_litres": "96000",
    "energy_kwh_x10": "4800",
}


def _plan_error(cli: Cli, expected: str, code: str = "RUN-01", **overrides: str) -> None:
    values = {**_PLAN_DEFAULTS, **overrides}
    snow_error(cli, expected, "run-plan", code, *flags(**values))


def _record_error(cli: Cli, expected: str, **overrides: str) -> None:
    values = {
        k: v
        for k, v in {**_RECORD_DEFAULTS, **overrides}.items()
        if k not in ("starts_at", "ends_at")
    }
    snow_validation_error(cli, expected, "run-record", "RUN-01", *flags(**values))


def test_record_run_derives_rates_and_draws_water(snow_cli: Cli) -> None:
    run = record_run(snow_cli)
    assert run["status"] == "completed"
    assert run["gun_code"] == "GUN-01"
    assert run["zone_code"] == "T-01"
    assert run["source_code"] == "SRC-01"
    assert run["operator_code"] == "M-01"
    assert run["window_code"] is None
    assert run["duration_minutes"] == 240
    assert run["flow_lpm_x10"] == 4000
    assert run["rated_flow_pct_x10"] == 1000
    # 480.0 kWh over 96 cubic metres is exactly 5.00 kWh per m3.
    assert run["kwh_per_m3_x100"] == 500
    assert run["depth_cm_per_kl_x10"] == 1
    assert run["planned_water_pct_x10"] is None
    assert run["gun_status"] == "ready"
    assert run["source_level_litres"] == 704_000
    assert run["source_low"] is False
    gun = snow_cli.ok("snowmaking", "gun-show", "GUN-01")
    assert gun["completed_runs"] == 1
    assert gun["total_water_litres"] == 96_000
    assert gun["total_energy_kwh_x10"] == 4800
    assert gun["total_snow_depth_cm"] == 12
    assert gun["season_kwh_per_m3_x100"] == 500
    assert gun["last_run_ended_at"] == "2026-01-11T02:00:00"
    assert [row["code"] for row in gun["runs"]] == ["RUN-01"]
    source = snow_cli.ok("snowmaking", "source-show", "SRC-01")
    assert source["level_litres"] == 704_000
    assert [(row["kind"], row["run_code"], row["litres"]) for row in source["adjustments"]] == [
        ("draw", "RUN-01", 96_000)
    ]


def test_plan_start_complete_lifecycle(snow_cli: Cli) -> None:
    seed_window(snow_cli)
    planned = plan_run(snow_cli, window="WIN-01", planned_water_litres="100000")
    assert planned["status"] == "planned"
    assert planned["window_code"] == "WIN-01"
    assert planned["duration_minutes"] == 240
    assert planned["flow_lpm_x10"] is None
    assert planned["water_litres"] is None
    window = snow_cli.ok("snowmaking", "window-list")[0]
    assert window["open_planned_runs"] == 1
    assert window["guns_planned"] == 1
    started = snow_cli.ok("snowmaking", "run-start", "RUN-01")
    assert started["status"] == "started"
    assert started["actual_started_at"] == "2026-01-10T22:00:00"
    assert started["gun_status"] == "running"
    assert snow_cli.ok("snowmaking", "gun-show", "GUN-01")["status"] == "running"
    snow_error(snow_cli, "invalid_state_transition", "gun-status", "GUN-01", "maintenance")
    snow_validation_error(
        snow_cli, "gun_running", "gun-update", "GUN-01", "--rated-flow-lpm", "450"
    )
    completed = _complete(snow_cli)
    assert completed["status"] == "completed"
    assert completed["actual_ended_at"] == "2026-01-11T02:00:00"
    assert completed["planned_water_pct_x10"] == 960
    assert completed["gun_status"] == "ready"
    assert snow_cli.ok("snowmaking", "gun-show", "GUN-01")["status"] == "ready"
    snow_error(snow_cli, "invalid_state_transition", "run-cancel", "RUN-01")
    snow_error(snow_cli, "invalid_state_transition", "run-start", "RUN-01")


def test_cancel_planned_and_started_runs(snow_cli: Cli) -> None:
    plan_run(snow_cli)
    cancelled = snow_cli.ok("snowmaking", "run-cancel", "RUN-01")
    assert cancelled["status"] == "cancelled"
    assert cancelled["gun_status"] == "ready"
    # A cancelled run frees the gun's interval for a fresh plan.
    plan_run(snow_cli, "RUN-02")
    snow_cli.ok("snowmaking", "run-start", "RUN-02", "--at", "2026-01-10T22:30")
    assert snow_cli.ok("snowmaking", "gun-show", "GUN-01")["status"] == "running"
    stopped = snow_cli.ok("snowmaking", "run-cancel", "RUN-02")
    assert stopped["gun_status"] == "ready"
    assert snow_cli.ok("snowmaking", "source-show", "SRC-01")["level_litres"] == 800_000
    rows = snow_cli.ok("snowmaking", "run-list", "--status", "cancelled")
    assert [row["code"] for row in rows] == ["RUN-01", "RUN-02"]


def test_run_overlap_refused_per_gun(snow_cli: Cli) -> None:
    seed_gun(snow_cli, "GUN-02", kind="lance", rated_flow_lpm="120")
    plan_run(snow_cli)
    _plan_error(
        snow_cli, "run_overlap", "RUN-02", starts_at="2026-01-11T01:00", ends_at="2026-01-11T05:00"
    )
    touching = plan_run(
        snow_cli, "RUN-02", starts_at="2026-01-11T02:00", ends_at="2026-01-11T06:00"
    )
    assert touching["status"] == "planned"
    other_gun = plan_run(snow_cli, "RUN-03", gun="GUN-02")
    assert other_gun["gun_code"] == "GUN-02"
    overlap_values = {
        k: v for k, v in _RECORD_DEFAULTS.items() if k not in ("starts_at", "ends_at")
    }
    overlap_values.update(
        started_at="2026-01-10T23:00",
        ended_at="2026-01-11T01:00",
        water_litres="48000",
        energy_kwh_x10="2400",
        snow_depth_cm="6",
    )
    snow_error(snow_cli, "run_overlap", "run-record", "RUN-04", *flags(**overlap_values))


def test_plan_window_rules(snow_cli: Cli) -> None:
    seed_window(snow_cli, "WIN-WARM", wet_bulb_c_x10="-10", wind_kmh="5")
    _plan_error(snow_cli, "window_unsuitable", window="WIN-WARM")
    seed_window(snow_cli)
    _plan_error(
        snow_cli,
        "run_outside_window",
        starts_at="2026-01-10T18:00",
        ends_at="2026-01-10T23:00",
        window="WIN-01",
    )
    _plan_error(snow_cli, "insufficient_water", planned_water_litres="800001")
    _plan_error(snow_cli, "window_not_found", window="WIN-99")


def test_record_run_refusals(snow_cli: Cli) -> None:
    _record_error(snow_cli, "wet_bulb_too_warm", wet_bulb_c_x10="-19")
    _record_error(snow_cli, "flow_above_rated", water_litres="144001")
    _record_error(
        snow_cli, "interval_too_long", started_at="2026-01-10T00:00", ended_at="2026-01-11T00:01"
    )
    _record_error(snow_cli, "invalid_interval", ended_at="2026-01-10T21:00")
    assert snow_cli.ok("snowmaking", "run-list") == []
    assert snow_cli.ok("snowmaking", "source-show", "SRC-01")["level_litres"] == 800_000


def test_run_gun_and_operator_state_refusals(snow_cli: Cli) -> None:
    seed_member(snow_cli, "M-02", certs=())
    snow_cli.ok("member", "update", "M-02", "--status", "inactive")
    _plan_error(snow_cli, "member_not_active", operator="M-02")
    snow_cli.ok("snowmaking", "gun-status", "GUN-01", "maintenance")
    _plan_error(snow_cli, "gun_maintenance")
    snow_cli.ok("snowmaking", "gun-status", "GUN-01", "ready")
    plan_run(snow_cli)
    snow_cli.ok("snowmaking", "gun-status", "GUN-01", "maintenance")
    snow_error(snow_cli, "gun_maintenance", "run-start", "RUN-01")
    snow_cli.ok("snowmaking", "gun-status", "GUN-01", "ready")
    snow_error(snow_cli, "gun_has_open_runs", "gun-status", "GUN-01", "retired")
    snow_cli.ok("snowmaking", "run-cancel", "RUN-01")
    snow_cli.ok("snowmaking", "gun-status", "GUN-01", "retired")
    _plan_error(
        snow_cli, "gun_retired", "RUN-02", starts_at="2026-01-12T22:00", ends_at="2026-01-13T02:00"
    )


def test_complete_run_insufficient_water_rolls_back(snow_cli: Cli) -> None:
    seed_source(snow_cli, "SRC-02", capacity_litres="50000", level_litres="40000")
    plan_run(snow_cli, source="SRC-02")
    snow_cli.ok("snowmaking", "run-start", "RUN-01")
    too_much = flags(
        ended_at="2026-01-11T02:00",
        wet_bulb_c_x10="-45",
        water_litres="48000",
        energy_kwh_x10="2400",
        snow_depth_cm="6",
    )
    snow_error(snow_cli, "insufficient_water", "run-complete", "RUN-01", *too_much)
    run = snow_cli.ok("snowmaking", "run-show", "RUN-01")
    assert run["status"] == "started"
    assert run["water_litres"] is None
    assert snow_cli.ok("snowmaking", "gun-show", "GUN-01")["status"] == "running"
    assert snow_cli.ok("snowmaking", "source-show", "SRC-02")["level_litres"] == 40_000
    done = _complete(snow_cli, water_litres="40000", energy_kwh_x10="2000", snow_depth_cm="5")
    assert done["source_level_litres"] == 0
    assert done["source_low"] is True
    assert done["flow_lpm_x10"] == 1667


def test_run_list_filters(snow_cli: Cli) -> None:
    seed_gun(snow_cli, "GUN-02", kind="tower", rated_flow_lpm="650")
    record_run(snow_cli)
    record_run(
        snow_cli,
        "RUN-02",
        gun="GUN-02",
        started_at="2026-01-12T22:00",
        ended_at="2026-01-13T02:00",
        water_litres="120000",
        energy_kwh_x10="6000",
        snow_depth_cm="15",
    )
    plan_run(snow_cli, "RUN-03", starts_at="2026-01-20T22:00", ends_at="2026-01-21T02:00")
    by_gun = snow_cli.ok("snowmaking", "run-list", "--gun", "GUN-02")
    assert [row["code"] for row in by_gun] == ["RUN-02"]
    assert by_gun[0]["flow_lpm_x10"] == 5000
    assert by_gun[0]["kwh_per_m3_x100"] == 500
    completed = snow_cli.ok("snowmaking", "run-list", "--status", "completed")
    assert [row["code"] for row in completed] == ["RUN-01", "RUN-02"]
    ranged = snow_cli.ok(
        "snowmaking", "run-list", "--from-on", "2026-01-12", "--to-on", "2026-01-19"
    )
    assert [row["code"] for row in ranged] == ["RUN-02"]
    by_operator = snow_cli.ok("snowmaking", "run-list", "--operator", "M-01")
    assert len(by_operator) == 3
    snow_error(snow_cli, "run_not_found", "run-show", "RUN-99")
    snow_error(snow_cli, "gun_not_found", "run-list", "--gun", "GUN-99")
