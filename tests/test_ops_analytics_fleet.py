"""Operations analytics: fleet cost, fuel, and workshop."""

import ops_support as seed
from conftest import Cli, answer


def _vehicle(cli: Cli, code: str = "VEH-01", odometer: int = 10000, hours: int = 500) -> int:
    return seed.put(
        cli,
        "vehicles",
        code=code,
        name=f"Vehicle {code}",
        kind="snowcat",
        status="in_service",
        odometer_km=odometer,
        engine_hours=hours,
        acquired_on="2022-01-01",
    )


def _fuel(cli: Cli, vehicle_id: int, at: str, tenths: int, odo: int, cost: int, hours: int) -> int:
    return seed.put(
        cli,
        "fuel_logs",
        vehicle_id=vehicle_id,
        logged_at=at,
        litres_tenths=tenths,
        odometer_km=odo,
        cost_cents=cost,
        engine_hours=hours,
    )


def test_fleet_cost_per_hour_trend_months(cli: Cli) -> None:
    vehicle = _vehicle(cli)
    _fuel(cli, vehicle, "2026-01-01T08:00:00", 200, 10000, 10000, 100)
    _fuel(cli, vehicle, "2026-01-31T08:00:00", 200, 10500, 10000, 150)
    _fuel(cli, vehicle, "2026-02-01T08:00:00", 100, 10500, 5000, 150)
    _fuel(cli, vehicle, "2026-02-28T08:00:00", 260, 10800, 13000, 180)
    report = answer(cli, 1, "ops", "fleet-cost-per-hour-trend")
    assert isinstance(report, dict)
    assert report["months"] == [
        {
            "month": "2026-01",
            "fuel_cents": 20000,
            "labour_cents": 0,
            "total_cents": 20000,
            "engine_hour_span": 50,
            "cents_per_engine_hour_x100": 40000,
            "change_pct_x100": None,
            "needs_attention": False,
        },
        {
            "month": "2026-02",
            "fuel_cents": 18000,
            "labour_cents": 0,
            "total_cents": 18000,
            "engine_hour_span": 30,
            "cents_per_engine_hour_x100": 60000,
            "change_pct_x100": 5000,
            "needs_attention": True,
        },
    ]
    assert report["attention"] == 1


def test_fleet_fuel_anomalies_median(cli: Cli) -> None:
    vehicle = _vehicle(cli)
    _fuel(cli, vehicle, "2026-01-01T08:00:00", 200, 10000, 10000, 100)
    _fuel(cli, vehicle, "2026-01-08T08:00:00", 200, 10100, 10000, 110)
    _fuel(cli, vehicle, "2026-01-15T08:00:00", 200, 10200, 10000, 120)
    _fuel(cli, vehicle, "2026-01-22T08:00:00", 400, 10300, 20000, 130)
    report = answer(cli, 1, "ops", "fleet-fuel-anomalies")
    assert isinstance(report, dict)
    assert [s["litres_per_100km_x100"] for s in report["segments"]] == [2000, 2000, 4000]
    assert [s["anomaly"] for s in report["segments"]] == [False, False, True]
    assert report["segments"][2]["median_litres_per_100km_x100"] == 2000
    assert report["segments"][2]["distance_km"] == 100
    assert report["attention"] == 1


def test_fleet_work_backlog_ages(cli: Cli) -> None:
    vehicle = _vehicle(cli)
    cases = [
        ("FW-01", "critical", "2026-01-20"),
        ("FW-02", "critical", "2026-01-30"),
        ("FW-03", "normal", "2025-12-15"),
        ("FW-04", "low", "2026-01-25"),
    ]
    for code, priority, opened in cases:
        seed.put(
            cli,
            "fleet_work_orders",
            code=code,
            vehicle_id=vehicle,
            fault=f"Fault {code}",
            priority=priority,
            status="open",
            opened_on=opened,
        )
    seed.put(
        cli,
        "fleet_work_orders",
        code="FW-05",
        vehicle_id=vehicle,
        fault="Done",
        priority="critical",
        status="closed",
        opened_on="2025-11-01",
        closed_on="2025-11-05",
        resolution="Fixed",
    )
    report = answer(cli, 1, "ops", "fleet-work-backlog", "--as-of", "2026-02-01")
    assert isinstance(report, dict)
    assert report["priorities"] == [
        {"priority": "critical", "orders": 2, "oldest_age_days": 12, "over_30_days": 0},
        {"priority": "high", "orders": 0, "oldest_age_days": None, "over_30_days": 0},
        {"priority": "normal", "orders": 1, "oldest_age_days": 48, "over_30_days": 1},
        {"priority": "low", "orders": 1, "oldest_age_days": 7, "over_30_days": 0},
    ]
    assert report["open_orders"] == 4
    assert report["attention"] == 2


def test_fleet_parts_labour_mix_shares(cli: Cli) -> None:
    member_id = seed.member(cli, role="patroller")
    first = _vehicle(cli, "VEH-01")
    second = _vehicle(cli, "VEH-02")
    work_one = seed.put(
        cli,
        "fleet_work_orders",
        code="FW-01",
        vehicle_id=first,
        fault="Track",
        priority="normal",
        status="closed",
        opened_on="2026-01-10",
        closed_on="2026-01-12",
        resolution="Fixed",
    )
    seed.put(
        cli,
        "fleet_work_parts",
        work_id=work_one,
        name="Track pad",
        quantity=2,
        unit_cents=5000,
        total_cents=10000,
    )
    seed.put(
        cli,
        "fleet_work_labour",
        work_id=work_one,
        member_id=member_id,
        mechanic="M-01",
        minutes=120,
        rate_cents_per_hour=6000,
        total_cents=12000,
        worked_on="2026-01-11",
    )
    work_two = seed.put(
        cli,
        "fleet_work_orders",
        code="FW-02",
        vehicle_id=second,
        fault="Electrics",
        priority="high",
        status="closed",
        opened_on="2026-01-10",
        closed_on="2026-01-12",
        resolution="Fixed",
    )
    seed.put(
        cli,
        "fleet_work_parts",
        work_id=work_two,
        name="Fuse",
        quantity=1,
        unit_cents=1000,
        total_cents=1000,
    )
    seed.put(
        cli,
        "fleet_work_labour",
        work_id=work_two,
        member_id=member_id,
        mechanic="M-01",
        minutes=180,
        rate_cents_per_hour=6000,
        total_cents=18000,
        worked_on="2026-01-11",
    )
    report = answer(cli, 1, "ops", "fleet-parts-labour-mix")
    assert isinstance(report, dict)
    assert report["vehicles"] == [
        {
            "vehicle_code": "VEH-01",
            "parts_cents": 10000,
            "labour_cents": 12000,
            "total_cents": 22000,
            "labour_minutes": 120,
            "labour_share_pct_x100": 5455,
            "implied_labour_cents_per_hour_x100": 600000,
            "needs_attention": False,
        },
        {
            "vehicle_code": "VEH-02",
            "parts_cents": 1000,
            "labour_cents": 18000,
            "total_cents": 19000,
            "labour_minutes": 180,
            "labour_share_pct_x100": 9474,
            "implied_labour_cents_per_hour_x100": 600000,
            "needs_attention": True,
        },
    ]
    assert report["attention"] == 1


def test_fleet_maintenance_forecast_states(cli: Cli) -> None:
    first = _vehicle(cli, "VEH-01", odometer=10400)
    second = _vehicle(cli, "VEH-02", odometer=8000)
    seed.put(
        cli,
        "maintenance_records",
        vehicle_id=first,
        kind="service",
        status="scheduled",
        due_on="2026-03-01",
        due_odometer_km=10400,
    )
    seed.put(
        cli,
        "maintenance_records",
        vehicle_id=second,
        kind="inspection",
        status="scheduled",
        due_on="2026-02-10",
        due_odometer_km=9000,
    )
    seed.put(
        cli,
        "maintenance_records",
        vehicle_id=second,
        kind="track",
        status="scheduled",
        due_on="2026-06-01",
        due_odometer_km=12000,
    )
    report = answer(cli, 1, "ops", "fleet-maintenance-forecast", "--as-of", "2026-02-01")
    assert isinstance(report, dict)
    assert report["entries"] == [
        {
            "vehicle_code": "VEH-01",
            "kind": "service",
            "due_on": "2026-03-01",
            "days_until_due": 28,
            "due_odometer_km": 10400,
            "km_remaining": 0,
            "state": "overdue",
        },
        {
            "vehicle_code": "VEH-02",
            "kind": "inspection",
            "due_on": "2026-02-10",
            "days_until_due": 9,
            "due_odometer_km": 9000,
            "km_remaining": 1000,
            "state": "due_soon",
        },
    ]
    assert report["attention"] == 1
