"""Operations analytics: fleet cost, fuel, and workshop."""

import ops_support as seed
from conftest import Cli


def _vehicle(cli: Cli, code: str = "VEH-01", odometer: int = 10000, hours: int = 500) -> int:
    return seed.vehicle(
        cli, code, f"Vehicle {code}", "snowcat", "in_service", odometer, hours, "2022-01-01"
    )


def _fuel(cli: Cli, vehicle_id: int, at: str, tenths: int, odo: int, cost: int, hours: int) -> int:
    return seed.fuel_log(cli, vehicle_id, at, tenths, odo, cost, hours)


def test_fleet_cost_per_hour_trend_months(cli: Cli) -> None:
    vehicle = _vehicle(cli)
    _fuel(cli, vehicle, "2026-01-01T08:00:00", 200, 10000, 10000, 100)
    _fuel(cli, vehicle, "2026-01-31T08:00:00", 200, 10500, 10000, 150)
    _fuel(cli, vehicle, "2026-02-01T08:00:00", 100, 10500, 5000, 150)
    _fuel(cli, vehicle, "2026-02-28T08:00:00", 260, 10800, 13000, 180)
    report = seed.report(cli, 1, "ops", "fleet-cost-per-hour-trend", attention=1)
    assert seed.values(report, "months")[0] == [40000, None, 50, 20000, 0, "2026-01", False, 20000]
    assert seed.values(report, "months")[1] == [60000, 5000, 30, 18000, 0, "2026-02", True, 18000]


def test_fleet_fuel_anomalies_median(cli: Cli) -> None:
    vehicle = _vehicle(cli)
    _fuel(cli, vehicle, "2026-01-01T08:00:00", 200, 10000, 10000, 100)
    _fuel(cli, vehicle, "2026-01-08T08:00:00", 200, 10100, 10000, 110)
    _fuel(cli, vehicle, "2026-01-15T08:00:00", 200, 10200, 10000, 120)
    _fuel(cli, vehicle, "2026-01-22T08:00:00", 400, 10300, 20000, 130)
    report = seed.report(cli, 1, "ops", "fleet-fuel-anomalies", attention=1)
    assert [s["litres_per_100km_x100"] for s in report["segments"]] == [2000, 2000, 4000]
    assert [s["anomaly"] for s in report["segments"]] == [False, False, True]
    assert report["segments"][2]["median_litres_per_100km_x100"] == 2000
    assert report["segments"][2]["distance_km"] == 100


def test_fleet_work_backlog_ages(cli: Cli) -> None:
    vehicle = _vehicle(cli)
    cases = [
        ("FW-01", "critical", "2026-01-20"),
        ("FW-02", "critical", "2026-01-30"),
        ("FW-03", "normal", "2025-12-15"),
        ("FW-04", "low", "2026-01-25"),
    ]
    for code, priority, opened in cases:
        seed.fleet_work_open(cli, code, vehicle, f"Fault {code}", priority, "open", opened)
    seed.fleet_work_closed(
        cli, "FW-05", vehicle, "Done", "critical", "closed", "2025-11-01", "2025-11-05", "Fixed"
    )
    report = seed.report(cli, 1, "ops", "fleet-work-backlog", "--as-of", "2026-02-01", attention=2)
    assert seed.values(report, "priorities")[0] == [12, 2, 0, "critical"]
    assert seed.values(report, "priorities")[1] == [None, 0, 0, "high"]
    assert seed.values(report, "priorities")[2] == [48, 1, 1, "normal"]
    assert seed.values(report, "priorities")[3] == [7, 1, 0, "low"]
    assert report["open_orders"] == 4


def test_fleet_parts_labour_mix_shares(cli: Cli) -> None:
    member_id = seed.member(cli, role="patroller")
    first = _vehicle(cli, "VEH-01")
    second = _vehicle(cli, "VEH-02")
    work_one = seed.fleet_work_closed(
        cli, "FW-01", first, "Track", "normal", "closed", "2026-01-10", "2026-01-12", "Fixed"
    )
    seed.fleet_work_part(cli, work_one, "Track pad", 2, 5000, 10000)
    seed.fleet_work_labour(cli, work_one, member_id, "M-01", 120, 6000, 12000, "2026-01-11")
    work_two = seed.fleet_work_closed(
        cli, "FW-02", second, "Electrics", "high", "closed", "2026-01-10", "2026-01-12", "Fixed"
    )
    seed.fleet_work_part(cli, work_two, "Fuse", 1, 1000, 1000)
    seed.fleet_work_labour(cli, work_two, member_id, "M-01", 180, 6000, 18000, "2026-01-11")
    report = seed.report(cli, 1, "ops", "fleet-parts-labour-mix", attention=1)
    assert seed.values(report, "vehicles")[0] == [
        600000,
        12000,
        120,
        5455,
        False,
        10000,
        22000,
        "VEH-01",
    ]
    assert seed.values(report, "vehicles")[1] == [
        600000,
        18000,
        180,
        9474,
        True,
        1000,
        19000,
        "VEH-02",
    ]


def test_fleet_maintenance_forecast_states(cli: Cli) -> None:
    first = _vehicle(cli, "VEH-01", odometer=10400)
    second = _vehicle(cli, "VEH-02", odometer=8000)
    seed.maintenance_record(cli, first, "service", "scheduled", "2026-03-01", 10400)
    seed.maintenance_record(cli, second, "inspection", "scheduled", "2026-02-10", 9000)
    seed.maintenance_record(cli, second, "track", "scheduled", "2026-06-01", 12000)
    report = seed.report(
        cli, 1, "ops", "fleet-maintenance-forecast", "--as-of", "2026-02-01", attention=1
    )
    assert seed.values(report, "entries")[0] == [
        28,
        10400,
        "2026-03-01",
        "service",
        0,
        "overdue",
        "VEH-01",
    ]
    assert seed.values(report, "entries")[1] == [
        9,
        9000,
        "2026-02-10",
        "inspection",
        1000,
        "due_soon",
        "VEH-02",
    ]
