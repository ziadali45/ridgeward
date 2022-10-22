"""Work orders: assignment, blocking, completion variance, aging."""

from __future__ import annotations

from conftest import Cli
from facility_support import (
    add_contractor,
    add_work,
    advance,
    advance_error,
    complete,
    fac_ans,
    fac_err,
    fac_ok,
    work_error,
)


def test_work_create_exact(facility_cli: Cli) -> None:
    order = add_work(facility_cli, priority="high", assigned_member="M-02")
    assert order["status"] == "open"  # type: ignore[index]
    assert order["priority"] == "high"  # type: ignore[index]
    assert order["requested_by_code"] == "M-01"  # type: ignore[index]
    assert order["assigned_member_code"] == "M-02"  # type: ignore[index]
    assert order["contractor_code"] is None  # type: ignore[index]
    assert order["estimated_cost_cents"] == 100000  # type: ignore[index]
    assert order["actual_cost_cents"] is None  # type: ignore[index]
    assert order["variance_cents"] is None  # type: ignore[index]
    assert order["variance_basis_points"] is None  # type: ignore[index]
    assert order["age_days"] == 0  # type: ignore[index]
    assert order["days_until_due"] == 19  # type: ignore[index]
    assert order["overdue"] is False  # type: ignore[index]
    shown = fac_ok(facility_cli, "work-show", "WO-01", "--as-of", "2026-01-11")
    assert shown["age_days"] == 10  # type: ignore[index]
    assert shown["days_until_due"] == 9  # type: ignore[index]
    assert shown["blocked_reason"] == ""  # type: ignore[index]
    assert shown["completion_note"] == ""  # type: ignore[index]


def test_work_assignment_rules(facility_cli: Cli) -> None:
    add_contractor(facility_cli)
    both = work_error(facility_cli, exit_code=2, assigned_member="M-02", contractor="CON-01")
    assert both == "conflicting_fields"
    unassigned = add_work(facility_cli, "WO-02")
    assert unassigned["assigned_member_code"] is None  # type: ignore[index]
    by_contractor = add_work(facility_cli, "WO-03", contractor="CON-01")
    assert by_contractor["contractor_code"] == "CON-01"  # type: ignore[index]
    listed = fac_ok(facility_cli, "work-list", "--contractor", "CON-01")
    assert [row["code"] for row in listed] == ["WO-03"]  # type: ignore[union-attr]
    mine = fac_ok(facility_cli, "work-list", "--assigned-member", "M-02")
    assert mine == []


def test_expired_insurance_contractor_refused(facility_cli: Cli) -> None:
    add_contractor(facility_cli, "OLD-01", insurance_expires_on="2025-12-31")
    assert work_error(facility_cli, contractor="OLD-01") == "contractor_insurance_expired"
    # Cover through the expiry date itself is still usable that day.
    add_contractor(facility_cli, "EDGE-01", insurance_expires_on="2026-01-01")
    edge = add_work(facility_cli, "WO-02", contractor="EDGE-01")
    assert edge["contractor_code"] == "EDGE-01"  # type: ignore[index]
    add_contractor(facility_cli, "SUS-01", status="suspended")
    assert work_error(facility_cli, "WO-03", contractor="SUS-01") == "contractor_not_active"
    add_contractor(facility_cli, "INA-01", status="inactive")
    assert work_error(facility_cli, "WO-04", contractor="INA-01") == "contractor_not_active"


def test_work_blocked_requires_reason_and_clears(facility_cli: Cli) -> None:
    add_work(facility_cli)
    assert advance_error(facility_cli, "WO-01", "blocked", exit_code=2) == "blocked_reason_required"
    blocked = advance(facility_cli, "WO-01", "blocked", blocked_reason="Waiting on parts")
    assert blocked["status"] == "blocked"  # type: ignore[index]
    assert blocked["blocked_reason"] == "Waiting on parts"  # type: ignore[index]
    resumed = advance(facility_cli, "WO-01", "in_progress")
    assert resumed["blocked_reason"] == ""  # type: ignore[index]
    advance(facility_cli, "WO-01", "blocked", blocked_reason="Snow")
    jump = advance_error(
        facility_cli, "WO-01", "done", actual_cost_cents="1000", completion_note="Done"
    )
    assert jump == "invalid_state_transition"
    reopened = advance(facility_cli, "WO-01", "open")
    assert reopened["status"] == "open"  # type: ignore[index]
    assert reopened["blocked_reason"] == ""  # type: ignore[index]


def test_work_completion_gates_and_variance(facility_cli: Cli) -> None:
    add_work(facility_cli)
    advance(facility_cli, "WO-01", "in_progress")
    assert advance_error(facility_cli, "WO-01", "done", exit_code=2) == "actual_cost_required"
    no_note = advance_error(facility_cli, "WO-01", "done", exit_code=2, actual_cost_cents="125000")
    assert no_note == "completion_note_required"
    done = complete(facility_cli, "WO-01", "125000")
    assert done["status"] == "done"  # type: ignore[index]
    assert done["variance_cents"] == 25000  # type: ignore[index]
    assert done["variance_basis_points"] == 2500  # type: ignore[index]
    assert done["completed_on"] == "2026-01-15"  # type: ignore[index]
    assert done["completion_note"] == "Finished"  # type: ignore[index]
    assert advance_error(facility_cli, "WO-01", "open") == "invalid_state_transition"
    assert advance_error(facility_cli, "WO-01", "cancelled") == "invalid_state_transition"


def test_variance_basis_points_rounding(facility_cli: Cli) -> None:
    cases = [
        ("WO-A", "30000", "20000", -10000, -3333),
        ("WO-B", "30000", "40000", 10000, 3333),
        ("WO-C", "16000", "16001", 1, 1),
        ("WO-D", "0", "5000", 5000, None),
        ("WO-E", "80000", "60000", -20000, -2500),
        ("WO-F", "16000", "15999", -1, -1),
        ("WO-G", "50000", "50000", 0, 0),
    ]
    for code, estimated, actual, variance, basis_points in cases:
        add_work(facility_cli, code, estimated_cost_cents=estimated)
        done = complete(facility_cli, code, actual, on="2026-01-10")
        assert done["variance_cents"] == variance, code  # type: ignore[index]
        assert done["variance_basis_points"] == basis_points, code  # type: ignore[index]


def test_completion_fields_refused_on_other_transitions(facility_cli: Cli) -> None:
    add_work(facility_cli)
    refused = advance_error(
        facility_cli, "WO-01", "in_progress", exit_code=2, actual_cost_cents="1000"
    )
    assert refused == "conflicting_fields"
    cancelled = advance(facility_cli, "WO-01", "cancelled")
    assert cancelled["status"] == "cancelled"  # type: ignore[index]
    assert advance_error(facility_cli, "WO-01", "open") == "invalid_state_transition"
    assert (
        advance_error(facility_cli, "WO-01", "done", actual_cost_cents="1", completion_note="x")
        == "invalid_state_transition"
    )


def test_work_validation(facility_cli: Cli) -> None:
    early = work_error(facility_cli, exit_code=2, opened_on="2026-01-10", due_on="2026-01-09")
    assert early == "due_before_opened"
    add_work(facility_cli)
    assert work_error(facility_cli) == "duplicate_work_order_code"
    assert fac_err(facility_cli, "work-show", "NOPE-01") == "work_order_not_found"
    done_early = advance_error(
        facility_cli,
        "WO-01",
        "done",
        exit_code=2,
        actual_cost_cents="1000",
        completion_note="Done",
        completed_on="2025-12-31",
    )
    assert done_early == "completed_before_opened"
    negative = work_error(facility_cli, "WO-02", exit_code=2, estimated_cost_cents="-5")
    assert negative == "out_of_range"


def test_work_overdue_report(facility_cli: Cli) -> None:
    add_work(facility_cli, "WO-01", due_on="2026-01-10", priority="urgent")
    add_work(facility_cli, "WO-02", facility="HUT-01", due_on="2026-01-05")
    add_work(facility_cli, "WO-03", due_on="2026-02-01")
    complete(facility_cli, "WO-02", "1000", on="2026-01-06")
    assert fac_ans(facility_cli, 0, "work-overdue", "--as-of", "2026-01-10") == []
    overdue = fac_ans(facility_cli, 1, "work-overdue", "--as-of", "2026-01-25")
    assert [row["code"] for row in overdue] == ["WO-01"]  # type: ignore[union-attr]
    assert overdue[0]["days_overdue"] == 15  # type: ignore[index]
    assert overdue[0]["priority"] == "urgent"  # type: ignore[index]
    scoped = fac_ans(
        facility_cli, 0, "work-overdue", "--facility", "HUT-01", "--as-of", "2026-01-25"
    )
    assert scoped == []


def test_work_aging_buckets_exact(facility_cli: Cli) -> None:
    add_work(
        facility_cli,
        "WO-NEW",
        opened_on="2026-03-25",
        due_on="2026-04-10",
        estimated_cost_cents="10000",
    )
    add_work(
        facility_cli,
        "WO-MID",
        opened_on="2026-03-10",
        due_on="2026-04-10",
        estimated_cost_cents="20000",
    )
    add_work(
        facility_cli,
        "WO-OLD",
        opened_on="2026-01-15",
        due_on="2026-02-01",
        estimated_cost_cents="30000",
    )
    add_work(
        facility_cli,
        "WO-ANCIENT",
        opened_on="2025-10-01",
        due_on="2025-11-01",
        estimated_cost_cents="40000",
    )
    add_work(facility_cli, "WO-DONE", opened_on="2025-10-01", due_on="2025-11-01")
    complete(facility_cli, "WO-DONE", "1000", on="2025-10-20")
    report = fac_ans(facility_cli, 1, "work-aging", "--as-of", "2026-04-01")
    assert report["as_of"] == "2026-04-01"  # type: ignore[index]
    assert report["open_count"] == 4  # type: ignore[index]
    assert report["overdue_count"] == 2  # type: ignore[index]
    buckets = {row["bucket"]: row for row in report["buckets"]}  # type: ignore[union-attr]
    assert buckets["0_7"]["codes"] == ["WO-NEW"]
    assert buckets["0_7"]["estimated_cost_cents"] == 10000
    assert buckets["8_30"]["codes"] == ["WO-MID"]
    assert buckets["8_30"]["estimated_cost_cents"] == 20000
    assert buckets["31_90"]["codes"] == ["WO-OLD"]
    assert buckets["31_90"]["count"] == 1
    assert buckets["91_plus"]["codes"] == ["WO-ANCIENT"]
    assert buckets["91_plus"]["estimated_cost_cents"] == 40000
    quiet = fac_ans(facility_cli, 0, "work-aging", "--as-of", "2025-10-05")
    assert quiet["overdue_count"] == 0  # type: ignore[index]


def test_work_list_filters(facility_cli: Cli) -> None:
    add_work(facility_cli, "WO-01", priority="urgent", category="safety")
    add_work(facility_cli, "WO-02", facility="HUT-01", priority="low", category="cleaning")
    advance(facility_cli, "WO-02", "in_progress")
    by_priority = fac_ok(facility_cli, "work-list", "--priority", "urgent")
    assert [row["code"] for row in by_priority] == ["WO-01"]  # type: ignore[union-attr]
    by_status = fac_ok(facility_cli, "work-list", "--status", "in_progress")
    assert [row["code"] for row in by_status] == ["WO-02"]  # type: ignore[union-attr]
    by_category = fac_ok(facility_cli, "work-list", "--category", "cleaning")
    assert [row["code"] for row in by_category] == ["WO-02"]  # type: ignore[union-attr]
    by_facility = fac_ok(facility_cli, "work-list", "--facility", "HUT-01")
    assert [row["code"] for row in by_facility] == ["WO-02"]  # type: ignore[union-attr]
    ordered = fac_ok(facility_cli, "work-list", "--as-of", "2026-01-02")
    assert [row["code"] for row in ordered] == ["WO-01", "WO-02"]  # type: ignore[union-attr]
