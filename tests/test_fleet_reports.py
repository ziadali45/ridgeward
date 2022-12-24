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
