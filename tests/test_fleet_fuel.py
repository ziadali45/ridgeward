"""Fuel logs with engine hours and exact consumption reporting."""

from __future__ import annotations

from conftest import Cli
from fleet_support import TODAY, leaf_error, leaf_ok, seed_fleet_base


def _fill(cli: Cli, litres: str, km: str, hours: str, cost: str) -> object:
    return cli.ok(
        "fleet",
        "fuel-log",
        "--vehicle",
        "CAT-01",
        "--litres-tenths",
        litres,
        "--odometer-km",
        km,
        "--engine-hours",
        hours,
        "--cost-cents",
        cost,
        "--at",
        f"{TODAY}T08:00",
    )


def test_fuel_log_records_engine_hours(cli: Cli) -> None:
    seed_fleet_base(cli)
    entry = _fill(cli, "800", "12000", "2000", "14400")
    assert (entry["litres_tenths"], entry["engine_hours"], entry["cost_cents"]) == (
        800,
        2000,
        14400,
    )
    leaf_error(
        cli,
        "engine_hours_backwards",
        "fuel-log",
        exit_code=2,
        vehicle="CAT-01",
        litres_tenths="100",
        odometer_km="12100",
        engine_hours="1999",
        cost_cents="1800",
    )


def test_consumption_per_hour_and_per_100km(cli: Cli) -> None:
    seed_fleet_base(cli)
    _fill(cli, "800", "12000", "2000", "14400")
    _fill(cli, "600", "12300", "2020", "10800")
    _fill(cli, "400", "12500", "2030", "7200")
    report = leaf_ok(cli, "fuel-report", vehicle="CAT-01")
    row = report["vehicles"][0]
    # Burned after first fill: 100.0 litres over 30 hours, 500 km.
    assert (row["fills"], row["litres_tenths"], row["cost_cents"]) == (3, 1800, 32400)
    assert (row["distance_km"], row["engine_hours_span"]) == (500, 30)
    assert row["litres_per_hour_x100"] == 333  # 3.33 L/h
    assert row["litres_per_100km_x100"] == 2000  # 20.00 L/100km
    assert (report["total_litres_tenths"], report["total_cost_cents"]) == (1800, 32400)


def test_fuel_report_window_and_empty(cli: Cli) -> None:
    seed_fleet_base(cli)
    _fill(cli, "800", "12000", "2000", "14400")
    empty = leaf_ok(cli, "fuel-report", vehicle="SM-01")
    assert empty["vehicles"] == [] and empty["total_cost_cents"] == 0
    single = leaf_ok(cli, "fuel-report", from_on=TODAY, to_on=TODAY)
    assert single["vehicles"][0]["litres_per_hour_x100"] is None
    leaf_error(
        cli,
        "window_backwards",
        "fuel-report",
        exit_code=2,
        from_on="2026-02-01",
        to_on="2026-01-01",
    )
