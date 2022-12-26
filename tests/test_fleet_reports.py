"""Availability and workshop cost reports."""

from __future__ import annotations

from conftest import Cli
from fleet_support import (
    leaf_answer,
    leaf_ok,
    reading,
    record_items,
    seed_fleet_base,
    seed_inspection,
    seed_schedule,
    seed_work,
)


def _pass_inspection(cli: Cli, code: str, vehicle: str) -> None:
    seed_inspection(cli, code, vehicle=vehicle)
    record_items(cli, code)
    leaf_ok(cli, "inspection-complete", code)


def test_availability_names_every_hold(cli: Cli) -> None:
    seed_fleet_base(cli)
    report = leaf_answer(cli, 1, "availability")
    assert (report["available_count"], report["held_count"]) == (0, 2)
    cat = report["vehicles"][0]
    assert cat["vehicle_code"] == "CAT-01"
    assert cat["holds"] == ["inspection_no_inspection"]
    _pass_inspection(cli, "INSP-CAT", "CAT-01")
    _pass_inspection(cli, "INSP-SM", "SM-01")
    clear = leaf_answer(cli, 0, "availability")
    assert (clear["available_count"], clear["attention"]) == (2, False)


def test_availability_flags_overdue_service_and_critical_work(cli: Cli) -> None:
    seed_fleet_base(cli)
    _pass_inspection(cli, "INSP-CAT", "CAT-01")
    _pass_inspection(cli, "INSP-SM", "SM-01")
    seed_schedule(cli, interval_hours="100")
    seed_work(cli, "WO-CRIT", priority="critical", fault="Track pin cracked")
    reading(cli, engine_hours="2100")
    report = leaf_answer(cli, 1, "availability", kind="snowcat")
    cat = report["vehicles"][0]
    assert cat["holds"] == ["service_overdue", "critical_work_open"]
    assert cat["overdue_services"] == ["SVC-OIL"]
    assert cat["critical_work_orders"] == ["WO-CRIT"]


def test_cost_report_settles_exactly(cli: Cli) -> None:
    from fleet_support import TODAY

    seed_fleet_base(cli)
    seed_schedule(cli)
    leaf_ok(cli, "service-complete", "SVC-OIL", cost_cents="45000", done_on=TODAY)
    seed_work(cli, opened_on=TODAY)
    leaf_ok(cli, "work-part-add", "WO-01", name="Hose", quantity="2", unit_cents="18750")
    leaf_ok(
        cli,
        "work-labour-add",
        "WO-01",
        minutes="90",
        rate_cents_per_hour="12000",
        member="M-01",
        worked_on=TODAY,
    )
    open_report = leaf_ok(cli, "cost-report", vehicle="CAT-01")
    assert open_report["vehicles"][0]["open_committed_cents"] == 55500
    assert open_report["settled_cents"] == 45000
    leaf_ok(cli, "work-close", "WO-01", resolution="Hose replaced", closed_on=TODAY)
    cli.ok(
        "fleet",
        "fuel-log",
        "--vehicle",
        "CAT-01",
        "--litres-tenths",
        "800",
        "--odometer-km",
        "12000",
        "--engine-hours",
        "2000",
        "--cost-cents",
        "14400",
        "--at",
        f"{TODAY}T08:00",
    )
    report = leaf_ok(cli, "cost-report", vehicle="CAT-01", from_on=TODAY, to_on=TODAY)
    row = report["vehicles"][0]
    assert (row["service_cents"], row["parts_cents"], row["labour_cents"]) == (45000, 37500, 18000)
    assert (row["fuel_cents"], row["settled_cents"], row["open_committed_cents"]) == (
        14400,
        114900,
        0,
    )
    assert report["settled_cents"] == 114900
