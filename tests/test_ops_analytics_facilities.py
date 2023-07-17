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
