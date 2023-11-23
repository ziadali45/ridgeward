"""Operations analytics: facilities, assets, procurement."""

import ops_support as seed
from conftest import Cli


def _facility(cli: Cli, code: str = "FAC-01") -> int:
    return seed.facility(cli, code, f"Facility {code}", "lodge", "open", 100, "2020-01-01")


def _work(cli: Cli, code: str, facility_id: int, **over: object) -> int:
    fields: dict[str, object] = {
        "code": code,
        "facility_id": facility_id,
        "title": f"Work {code}",
        "category": "repair",
        "priority": "normal",
        "status": "open",
        "requested_by_id": 1,
        "opened_on": "2026-01-01",
        "due_on": "2026-02-01",
        "estimated_cost_cents": 10000,
    }
    fields.update(over)
    return seed.put(cli, "work_orders", **fields)


def test_facility_backlog_value_by_priority(cli: Cli) -> None:
    seed.member(cli)
    facility = _facility(cli)
    _work(
        cli, "WO-01", facility, priority="urgent", due_on="2026-01-20", estimated_cost_cents=50000
    )
    _work(
        cli,
        "WO-02",
        facility,
        priority="urgent",
        status="blocked",
        due_on="2026-02-10",
        estimated_cost_cents=30000,
        assigned_member_id=1,
        blocked_reason="Parts",
    )
    _work(
        cli,
        "WO-03",
        facility,
        priority="normal",
        due_on="2026-01-25",
        estimated_cost_cents=10000,
        assigned_member_id=1,
    )
    _work(
        cli,
        "WO-04",
        facility,
        priority="low",
        status="done",
        estimated_cost_cents=99900,
        actual_cost_cents=99900,
        completed_on="2026-01-15",
        completion_note="Done",
    )
    report = seed.report(
        cli, 1, "ops", "facility-backlog-value", "--as-of", "2026-02-01", attention=2
    )
    assert seed.values(report, "priorities")[0] == [1, 80000, 2, 1, "urgent", 1]
    assert seed.values(report, "priorities")[1] == [0, 0, 0, 0, "high", 0]
    assert seed.values(report, "priorities")[2] == [0, 10000, 1, 1, "normal", 0]
    assert seed.values(report, "priorities")[3] == [0, 0, 0, 0, "low", 0]
    assert report["open_orders"] == 3
    assert report["estimated_cents"] == 90000


def test_facility_cost_variance_categories(cli: Cli) -> None:
    seed.member(cli)
    facility = _facility(cli)
    _work(
        cli,
        "WO-01",
        facility,
        category="repair",
        status="done",
        estimated_cost_cents=10000,
        actual_cost_cents=13000,
        completed_on="2026-01-15",
        completion_note="Done",
    )
    _work(
        cli,
        "WO-02",
        facility,
        category="repair",
        status="done",
        estimated_cost_cents=20000,
        actual_cost_cents=23000,
        completed_on="2026-01-20",
        completion_note="Done",
    )
    _work(
        cli,
        "WO-03",
        facility,
        category="cleaning",
        status="done",
        estimated_cost_cents=5000,
        actual_cost_cents=4500,
        completed_on="2026-01-18",
        completion_note="Done",
    )
    report = seed.report(
        cli,
        0,
        "ops",
        "facility-cost-variance",
        "--from-on",
        "2026-01-01",
        "--to-on",
        "2026-01-31",
        attention=0,
    )
    assert seed.values(report, "categories")[0] == [4500, "cleaning", 5000, False, 1, -500, -1000]
    assert seed.values(report, "categories")[1] == [36000, "repair", 30000, False, 2, 6000, 2000]
    _work(
        cli,
        "WO-04",
        facility,
        category="safety",
        status="done",
        estimated_cost_cents=10000,
        actual_cost_cents=12500,
        completed_on="2026-01-22",
        completion_note="Done",
    )
    seed.report(cli, 1, "ops", "facility-cost-variance", attention=1)


def test_facility_inspection_forecast_states(cli: Cli) -> None:
    inspector = seed.member(cli)
    lodge = _facility(cli, "FAC-01")
    _facility(cli, "FAC-02")
    seed.facility_inspection(
        cli, "INS-01", lodge, inspector, "2025-07-20", "fire", "pass", 2, "2026-01-20"
    )
    seed.facility_inspection(
        cli, "INS-02", lodge, inspector, "2025-12-01", "general", "fail", 5, "2026-03-01"
    )
    report = seed.report(
        cli, 1, "ops", "facility-inspection-forecast", "--as-of", "2026-01-15", attention=2
    )
    assert seed.values(report, "entries")[0] == [
        5,
        "FAC-01",
        2,
        "fire",
        "pass",
        "2026-01-20",
        "due_7",
    ]
    assert seed.values(report, "entries")[1] == [
        45,
        "FAC-01",
        5,
        "general",
        "fail",
        "2026-03-01",
        "due_90",
    ]
    assert seed.values(report, "entries")[2] == [None, "FAC-02", None, "all", None, None, "never"]


def _asset(cli: Cli, code: str, acquired: str, months: int, cost: int) -> int:
    return seed.asset(
        cli,
        code,
        f"Asset {code}",
        "vehicle",
        "Acme",
        "X1",
        f"SN-{code}",
        acquired,
        cost,
        0,
        60,
        "straight_line",
        months,
        "in_service",
    )


def test_asset_warranty_horizon_value(cli: Cli) -> None:
    _asset(cli, "AST-01", "2024-01-31", 24, 100000)
    _asset(cli, "AST-02", "2025-08-15", 6, 50000)
    _asset(cli, "AST-03", "2025-01-01", 36, 90000)
    report = seed.report(
        cli, 1, "ops", "asset-warranty-horizon", "--as-of", "2026-02-01", attention=1
    )
    assert seed.values(report, "assets")[0] == [
        "AST-01",
        -1,
        "Asset AST-01",
        100000,
        "expired",
        "in_service",
        "2026-01-31",
    ]
    assert seed.values(report, "assets")[1] == [
        "AST-02",
        14,
        "Asset AST-02",
        50000,
        "due_30",
        "in_service",
        "2026-02-15",
    ]
    assert report["value_at_risk_cents"] == 150000


def test_procurement_vendor_scorecard_exact(cli: Cli) -> None:
    first = seed.purchase_order(
        cli,
        "PO-01",
        "Alpine Supply",
        "2026-01-01",
        "2026-01-15",
        "partially_received",
        "2026-01-02",
    )
    seed.purchase_order_line(cli, first, "Cable", "equipment", 10, 1000, 6)
    second = seed.purchase_order(
        cli, "PO-02", "Alpine Supply", "2026-01-05", "2026-01-25", "received", "2026-01-06"
    )
    seed.purchase_order_line(cli, second, "Grips", "equipment", 10, 2000, 10)
    third = seed.purchase_order(
        cli, "PO-03", "Nordic Parts", "2026-01-10", "2026-02-09", "sent", "2026-01-11"
    )
    seed.purchase_order_line(cli, third, "Motor", "equipment", 2, 50000, 0)
    report = seed.report(
        cli, 1, "ops", "procurement-vendor-scorecard", "--as-of", "2026-02-01", attention=1
    )
    assert seed.values(report, "vendors")[0] == [
        1700,
        8000,
        17,
        30000,
        20,
        2,
        1,
        16,
        "Alpine Supply",
    ]
    assert seed.values(report, "vendors")[1] == [3000, 0, None, 100000, 2, 1, 0, 0, "Nordic Parts"]
