"""Operations analytics: facilities, assets, procurement."""

import ops_support as seed
from conftest import Cli, answer


def _facility(cli: Cli, code: str = "FAC-01") -> int:
    return seed.put(
        cli,
        "facilities",
        code=code,
        name=f"Facility {code}",
        kind="lodge",
        status="open",
        capacity=100,
        opened_on="2020-01-01",
    )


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
    report = answer(cli, 1, "ops", "facility-backlog-value", "--as-of", "2026-02-01")
    assert isinstance(report, dict)
    assert report["priorities"] == [
        {
            "priority": "urgent",
            "orders": 2,
            "estimated_cents": 80000,
            "blocked": 1,
            "overdue": 1,
            "unassigned": 1,
        },
        {
            "priority": "high",
            "orders": 0,
            "estimated_cents": 0,
            "blocked": 0,
            "overdue": 0,
            "unassigned": 0,
        },
        {
            "priority": "normal",
            "orders": 1,
            "estimated_cents": 10000,
            "blocked": 0,
            "overdue": 1,
            "unassigned": 0,
        },
        {
            "priority": "low",
            "orders": 0,
            "estimated_cents": 0,
            "blocked": 0,
            "overdue": 0,
            "unassigned": 0,
        },
    ]
    assert report["open_orders"] == 3
    assert report["estimated_cents"] == 90000
    assert report["attention"] == 2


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
    report = answer(
        cli, 0, "ops", "facility-cost-variance", "--from-on", "2026-01-01", "--to-on", "2026-01-31"
    )
    assert isinstance(report, dict)
    assert report["categories"] == [
        {
            "category": "cleaning",
            "orders": 1,
            "estimated_cents": 5000,
            "actual_cents": 4500,
            "variance_cents": -500,
            "variance_pct_x100": -1000,
            "needs_attention": False,
        },
        {
            "category": "repair",
            "orders": 2,
            "estimated_cents": 30000,
            "actual_cents": 36000,
            "variance_cents": 6000,
            "variance_pct_x100": 2000,
            "needs_attention": False,
        },
    ]
    assert report["attention"] == 0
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
    flagged = answer(cli, 1, "ops", "facility-cost-variance")
    assert isinstance(flagged, dict)
    assert flagged["attention"] == 1


def test_facility_inspection_forecast_states(cli: Cli) -> None:
    inspector = seed.member(cli)
    lodge = _facility(cli, "FAC-01")
    _facility(cli, "FAC-02")
    seed.put(
        cli,
        "facility_inspections",
        code="INS-01",
        facility_id=lodge,
        inspector_id=inspector,
        on_date="2025-07-20",
        kind="fire",
        result="pass",
        findings_count=2,
        next_due_on="2026-01-20",
    )
    seed.put(
        cli,
        "facility_inspections",
        code="INS-02",
        facility_id=lodge,
        inspector_id=inspector,
        on_date="2025-12-01",
        kind="general",
        result="fail",
        findings_count=5,
        next_due_on="2026-03-01",
    )
    report = answer(cli, 1, "ops", "facility-inspection-forecast", "--as-of", "2026-01-15")
    assert isinstance(report, dict)
    assert report["entries"] == [
        {
            "facility_code": "FAC-01",
            "kind": "fire",
            "state": "due_7",
            "next_due_on": "2026-01-20",
            "days_until_due": 5,
            "last_result": "pass",
            "findings_count": 2,
        },
        {
            "facility_code": "FAC-01",
            "kind": "general",
            "state": "due_90",
            "next_due_on": "2026-03-01",
            "days_until_due": 45,
            "last_result": "fail",
            "findings_count": 5,
        },
        {
            "facility_code": "FAC-02",
            "kind": "all",
            "state": "never",
            "next_due_on": None,
            "days_until_due": None,
            "last_result": None,
            "findings_count": None,
        },
    ]
    assert report["attention"] == 2


def _asset(cli: Cli, code: str, acquired: str, months: int, cost: int) -> int:
    return seed.put(
        cli,
        "assets",
        code=code,
        name=f"Asset {code}",
        kind="vehicle",
        manufacturer="Acme",
        model="X1",
        serial_number=f"SN-{code}",
        acquired_on=acquired,
        purchase_cost_cents=cost,
        salvage_cents=0,
        useful_life_months=60,
        depreciation_method="straight_line",
        warranty_months=months,
        status="in_service",
    )


def test_asset_warranty_horizon_value(cli: Cli) -> None:
    _asset(cli, "AST-01", "2024-01-31", 24, 100000)
    _asset(cli, "AST-02", "2025-08-15", 6, 50000)
    _asset(cli, "AST-03", "2025-01-01", 36, 90000)
    report = answer(cli, 1, "ops", "asset-warranty-horizon", "--as-of", "2026-02-01")
    assert isinstance(report, dict)
    assert report["assets"] == [
        {
            "asset_code": "AST-01",
            "name": "Asset AST-01",
            "status": "in_service",
            "warranty_ends_on": "2026-01-31",
            "days_until_expiry": -1,
            "state": "expired",
            "purchase_cost_cents": 100000,
        },
        {
            "asset_code": "AST-02",
            "name": "Asset AST-02",
            "status": "in_service",
            "warranty_ends_on": "2026-02-15",
            "days_until_expiry": 14,
            "state": "due_30",
            "purchase_cost_cents": 50000,
        },
    ]
    assert report["value_at_risk_cents"] == 150000
    assert report["attention"] == 1


def test_procurement_vendor_scorecard_exact(cli: Cli) -> None:
    first = seed.put(
        cli,
        "purchase_orders",
        code="PO-01",
        vendor="Alpine Supply",
        ordered_on="2026-01-01",
        expected_on="2026-01-15",
        status="partially_received",
        sent_on="2026-01-02",
    )
    seed.put(
        cli,
        "purchase_order_lines",
        order_id=first,
        description="Cable",
        kind="equipment",
        quantity=10,
        unit_cost_cents=1000,
        received_quantity=6,
    )
    second = seed.put(
        cli,
        "purchase_orders",
        code="PO-02",
        vendor="Alpine Supply",
        ordered_on="2026-01-05",
        expected_on="2026-01-25",
        status="received",
        sent_on="2026-01-06",
    )
    seed.put(
        cli,
        "purchase_order_lines",
        order_id=second,
        description="Grips",
        kind="equipment",
        quantity=10,
        unit_cost_cents=2000,
        received_quantity=10,
    )
    third = seed.put(
        cli,
        "purchase_orders",
        code="PO-03",
        vendor="Nordic Parts",
        ordered_on="2026-01-10",
        expected_on="2026-02-09",
        status="sent",
        sent_on="2026-01-11",
    )
    seed.put(
        cli,
        "purchase_order_lines",
        order_id=third,
        description="Motor",
        kind="equipment",
        quantity=2,
        unit_cost_cents=50000,
        received_quantity=0,
    )
    report = answer(cli, 1, "ops", "procurement-vendor-scorecard", "--as-of", "2026-02-01")
    assert isinstance(report, dict)
    assert report["vendors"] == [
        {
            "vendor": "Alpine Supply",
            "orders": 2,
            "avg_promised_lead_days_x100": 1700,
            "ordered_units": 20,
            "received_units": 16,
            "fill_rate_pct_x100": 8000,
            "ordered_cents": 30000,
            "overdue_orders": 1,
            "max_days_late": 17,
        },
        {
            "vendor": "Nordic Parts",
            "orders": 1,
            "avg_promised_lead_days_x100": 3000,
            "ordered_units": 2,
            "received_units": 0,
            "fill_rate_pct_x100": 0,
            "ordered_cents": 100000,
            "overdue_orders": 0,
            "max_days_late": None,
        },
    ]
    assert report["attention"] == 1
