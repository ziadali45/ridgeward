"""Snow guns, water sources, and weather windows: registers and rules."""

from __future__ import annotations

from conftest import Cli, answer, flags, seed_member, seed_zone
from snowmaking_support import seed_gun, seed_source, seed_window, snow_error


def test_gun_create_lists_and_filters(zone_cli: Cli) -> None:
    seed_member(zone_cli)
    gun = seed_gun(zone_cli)
    assert gun["code"] == "GUN-01"
    assert gun["zone_code"] == "T-01"
    assert gun["kind"] == "fan"
    assert gun["status"] == "ready"
    assert gun["rated_flow_lpm"] == 400
    assert gun["installed_on"] == "2025-11-01"
    assert gun["runs_total"] == 0
    assert gun["completed_runs"] == 0
    assert gun["total_water_litres"] == 0
    assert gun["season_kwh_per_m3_x100"] is None
    assert gun["last_run_ended_at"] is None
    seed_gun(zone_cli, "GUN-02", kind="lance", name="Summit lance", rated_flow_lpm="120")
    seed_zone(zone_cli, "T-02")
    seed_gun(zone_cli, "GUN-03", zone="T-02", kind="tower", rated_flow_lpm="650")
    rows = zone_cli.ok("snowmaking", "gun-list")
    assert [row["code"] for row in rows] == ["GUN-01", "GUN-02", "GUN-03"]
    lances = zone_cli.ok("snowmaking", "gun-list", "--kind", "lance")
    assert [row["code"] for row in lances] == ["GUN-02"]
    east = zone_cli.ok("snowmaking", "gun-list", "--zone", "T-02")
    assert [row["rated_flow_lpm"] for row in east] == [650]
    found = zone_cli.ok("snowmaking", "gun-list", "--search", "summit")
    assert [row["code"] for row in found] == ["GUN-02"]
    ready = zone_cli.ok("snowmaking", "gun-list", "--status", "ready")
    assert len(ready) == 3


def test_gun_create_refusals(snow_cli: Cli) -> None:
    dupe = flags(zone="T-01", name="Dupe", kind="fan", rated_flow_lpm="300")
    snow_error(snow_cli, "duplicate_gun_code", "gun-add", "GUN-01", *dupe)
    lost = flags(zone="NOPE", name="Lost", kind="fan", rated_flow_lpm="300")
    snow_error(snow_cli, "zone_not_found", "gun-add", "GUN-09", *lost)
    weak = flags(zone="T-01", name="Weak", kind="fan", rated_flow_lpm="5")
    snow_error(snow_cli, "out_of_range", "gun-add", "GUN-09", *weak, exit_code=2)
    huge = flags(zone="T-01", name="Huge", kind="fan", rated_flow_lpm="2001")
    snow_error(snow_cli, "out_of_range", "gun-add", "GUN-09", *huge, exit_code=2)
    future = flags(
        zone="T-01", name="Future", kind="fan", rated_flow_lpm="300", installed_on="2999-01-01"
    )
    snow_error(snow_cli, "date_in_future", "gun-add", "GUN-09", *future, exit_code=2)
    snow_error(snow_cli, "gun_not_found", "gun-show", "GUN-99")


def test_gun_status_transitions_and_retirement(snow_cli: Cli) -> None:
    # Running is earned by a started run, never declared by hand.
    snow_error(snow_cli, "invalid_state_transition", "gun-status", "GUN-01", "running")
    snow_error(snow_cli, "invalid_state_transition", "gun-status", "GUN-01", "ready")
    assert (
        snow_cli.ok("snowmaking", "gun-status", "GUN-01", "maintenance")["status"] == "maintenance"
    )
    assert snow_cli.ok("snowmaking", "gun-status", "GUN-01", "ready")["status"] == "ready"
    assert snow_cli.ok("snowmaking", "gun-status", "GUN-01", "retired")["status"] == "retired"
    snow_error(snow_cli, "invalid_state_transition", "gun-status", "GUN-01", "ready")
    snow_error(snow_cli, "invalid_state_transition", "gun-status", "GUN-01", "maintenance")
    snow_error(snow_cli, "gun_retired", "gun-update", "GUN-01", "--name", "Ghost")


def test_gun_update_corrections(snow_cli: Cli) -> None:
    updated = snow_cli.ok(
        "snowmaking",
        "gun-update",
        "GUN-01",
        "--name",
        "Base fan",
        "--rated-flow-lpm",
        "450",
        "--notes",
        "new nozzle ring",
    )
    assert updated["name"] == "Base fan"
    assert updated["rated_flow_lpm"] == 450
    assert updated["notes"] == "new nozzle ring"
    snow_error(snow_cli, "no_changes", "gun-update", "GUN-01", "--name", "Base fan", exit_code=2)
    snow_error(snow_cli, "no_changes", "gun-update", "GUN-01", exit_code=2)
    snow_error(
        snow_cli, "out_of_range", "gun-update", "GUN-01", "--rated-flow-lpm", "9", exit_code=2
    )


def test_source_create_derived_levels(zone_cli: Cli) -> None:
    seed_member(zone_cli)
    source = seed_source(zone_cli)
    assert source["capacity_litres"] == 1_000_000
    assert source["level_litres"] == 800_000
    assert source["level_pct_x10"] == 800
    assert source["headroom_litres"] == 200_000
    assert source["low"] is False
    # 200,000 litres of headroom at 500 lpm is 400 minutes = 6.7 hours.
    assert source["hours_to_full_x10"] == 67
    assert source["adjustments_total"] == 0
    dry = seed_source(
        zone_cli, "SRC-02", capacity_litres="50000", level_litres="10000", refill_lpm="0"
    )
    assert dry["level_pct_x10"] == 200
    assert dry["low"] is True
    assert dry["hours_to_full_x10"] is None
    rows = zone_cli.ok("snowmaking", "source-list")
    assert [row["code"] for row in rows] == ["SRC-01", "SRC-02"]
    low = answer(zone_cli, 1, "snowmaking", "source-list", "--low-only")
    assert [row["code"] for row in low] == ["SRC-02"]


def test_source_create_refusals(snow_cli: Cli) -> None:
    over = flags(name="Over", capacity_litres="1000", level_litres="1001")
    snow_error(snow_cli, "level_over_capacity", "source-add", "SRC-09", *over, exit_code=2)
    dupe = flags(name="Dupe", capacity_litres="1000", level_litres="500")
    snow_error(snow_cli, "duplicate_source_code", "source-add", "SRC-01", *dupe)
    zero = flags(name="Zero", capacity_litres="0", level_litres="0")
    snow_error(snow_cli, "out_of_range", "source-add", "SRC-09", *zero, exit_code=2)
    snow_error(snow_cli, "source_not_found", "source-show", "SRC-99")


def _adjust(cli: Cli, kind: str, litres: str, reason: str, at: str) -> object:
    return cli.ok(
        "snowmaking",
        "source-adjust",
        "SRC-01",
        *flags(kind=kind, litres=litres, reason=reason, at=at),
    )


def test_source_adjustments_move_level_and_audit(snow_cli: Cli) -> None:
    drawn = _adjust(snow_cli, "draw", "150000", "night run", "2026-01-10T23:00")
    assert drawn["kind"] == "draw"
    assert drawn["litres"] == 150_000
    assert drawn["level_after_litres"] == 650_000
    assert drawn["source_level_litres"] == 650_000
    assert drawn["source_low"] is False
    assert drawn["run_code"] is None
    refilled = _adjust(snow_cli, "refill", "50000", "stream intake", "2026-01-11T08:00")
    assert refilled["level_after_litres"] == 700_000
    shown = snow_cli.ok("snowmaking", "source-show", "SRC-01")
    assert shown["level_litres"] == 700_000
    assert shown["level_pct_x10"] == 700
    assert shown["total_drawn_litres"] == 150_000
    assert shown["total_refilled_litres"] == 50_000
    history = [(row["kind"], row["reason"]) for row in shown["adjustments"]]
    assert history == [("draw", "night run"), ("refill", "stream intake")]
    entries = snow_cli.ok("audit", "list", "--entity", "snow_source_adjustment")
    assert [entry["action"] for entry in entries] == ["refill", "draw"]


def test_source_adjustment_refusals(snow_cli: Cli) -> None:
    too_draw = flags(kind="draw", litres="800001", reason="too much")
    snow_error(snow_cli, "insufficient_water", "source-adjust", "SRC-01", *too_draw)
    too_fill = flags(kind="refill", litres="200001", reason="too much")
    snow_error(snow_cli, "source_over_capacity", "source-adjust", "SRC-01", *too_fill)
    nothing = flags(kind="draw", litres="0", reason="nothing")
    snow_error(snow_cli, "out_of_range", "source-adjust", "SRC-01", *nothing, exit_code=2)
    tomorrow = flags(kind="draw", litres="10", reason="tomorrow", at="2999-01-01T00:00")
    snow_error(snow_cli, "date_in_future", "source-adjust", "SRC-01", *tomorrow, exit_code=2)
    shown = snow_cli.ok("snowmaking", "source-show", "SRC-01")
    assert shown["level_litres"] == 800_000
    assert shown["adjustments"] == []


def test_window_verdicts(snow_cli: Cli) -> None:
    cold = seed_window(snow_cli)
    assert cold["verdict"] == "suitable"
    assert cold["suitable"] is True
    assert cold["duration_minutes"] == 600
    assert cold["open_planned_runs"] == 0
    edge = seed_window(
        snow_cli,
        "WIN-02",
        starts_at="2026-01-11T20:00",
        ends_at="2026-01-12T04:00",
        wet_bulb_c_x10="-30",
        wind_kmh="30",
    )
    assert edge["verdict"] == "suitable"
    windy = seed_window(
        snow_cli,
        "WIN-03",
        starts_at="2026-01-12T20:00",
        ends_at="2026-01-13T04:00",
        wet_bulb_c_x10="-25",
        wind_kmh="45",
    )
    assert windy["verdict"] == "marginal"
    warm = seed_window(
        snow_cli,
        "WIN-04",
        starts_at="2026-01-13T20:00",
        ends_at="2026-01-14T04:00",
        wet_bulb_c_x10="-19",
        wind_kmh="5",
    )
    assert warm["verdict"] == "unsuitable"
    gale = seed_window(
        snow_cli,
        "WIN-05",
        starts_at="2026-01-14T20:00",
        ends_at="2026-01-15T04:00",
        wet_bulb_c_x10="-60",
        wind_kmh="51",
    )
    assert gale["verdict"] == "unsuitable"
    suitable = snow_cli.ok("snowmaking", "window-list", "--verdict", "suitable")
    assert [row["code"] for row in suitable] == ["WIN-01", "WIN-02"]
    ranged = snow_cli.ok(
        "snowmaking", "window-list", "--from-on", "2026-01-12", "--to-on", "2026-01-13"
    )
    assert [row["code"] for row in ranged] == ["WIN-02", "WIN-03", "WIN-04"]


def test_window_create_refusals(snow_cli: Cli) -> None:
    seed_window(snow_cli)
    dupe = flags(
        starts_at="2026-01-20T20:00",
        ends_at="2026-01-21T04:00",
        wet_bulb_c_x10="-40",
        wind_kmh="10",
    )
    snow_error(snow_cli, "duplicate_window_code", "window-add", "WIN-01", *dupe)
    backwards = flags(
        starts_at="2026-01-20T20:00",
        ends_at="2026-01-20T19:00",
        wet_bulb_c_x10="-40",
        wind_kmh="10",
    )
    snow_error(snow_cli, "invalid_interval", "window-add", "WIN-09", *backwards, exit_code=2)
    long = flags(
        starts_at="2026-01-20T00:00",
        ends_at="2026-01-23T01:00",
        wet_bulb_c_x10="-40",
        wind_kmh="10",
    )
    snow_error(snow_cli, "interval_too_long", "window-add", "WIN-09", *long, exit_code=2)
    absurd = flags(
        starts_at="2026-01-20T20:00",
        ends_at="2026-01-21T04:00",
        wet_bulb_c_x10="-601",
        wind_kmh="10",
    )
    snow_error(snow_cli, "out_of_range", "window-add", "WIN-09", *absurd, exit_code=2)


def test_window_report_exit_codes(snow_cli: Cli) -> None:
    empty = answer(snow_cli, 1, "snowmaking", "window-report", "--as-of", "2026-01-10")
    assert empty["windows_upcoming"] == 0
    assert empty["next_suitable_code"] is None
    assert empty["attention"] == 1
    seed_window(snow_cli)
    seed_window(
        snow_cli,
        "WIN-02",
        starts_at="2026-01-11T20:00",
        ends_at="2026-01-12T04:00",
        wet_bulb_c_x10="-25",
        wind_kmh="45",
    )
    report = answer(snow_cli, 0, "snowmaking", "window-report", "--as-of", "2026-01-10")
    assert report["windows_upcoming"] == 2
    assert report["by_verdict"] == {"suitable": 1, "marginal": 1, "unsuitable": 0}
    assert report["minutes_by_verdict"] == {"suitable": 600, "marginal": 480, "unsuitable": 0}
    assert report["suitable_minutes"] == 600
    assert report["next_suitable_code"] == "WIN-01"
    assert report["next_suitable_starts_at"] == "2026-01-10T20:00:00"
    assert report["next_marginal_code"] == "WIN-02"
    past = answer(snow_cli, 1, "snowmaking", "window-report", "--as-of", "2026-02-01")
    assert past["windows_upcoming"] == 0
