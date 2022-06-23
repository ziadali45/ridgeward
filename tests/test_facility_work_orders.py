"""Work orders: assignment, blocking, completion variance, aging."""

from __future__ import annotations

from conftest import Cli
from facility_support import add_contractor, add_work, fac_ans, fac_err, fac_ok, seed_base


def test_work_create_exact(cli: Cli) -> None:
    seed_base(cli)
    order = add_work(cli, priority="high", assigned_member="M-02")
    assert order["status"] == "open"  # type: ignore[index]
    assert order["priority"] == "high"  # type: ignore[index]
    assert order["requested_by_code"] == "M-01"  # type: ignore[index]
    assert order["assigned_member_code"] == "M-02"  # type: ignore[index]
    assert order["contractor_code"] is None  # type: ignore[index]
    assert order["estimated_cost_cents"] == 100000  # type: ignore[index]
    assert order["actual_cost_cents"] is None  # type: ignore[index]
    assert order["variance_cents"] is None  # type: ignore[index]
    assert order["age_days"] == 0  # type: ignore[index]
    assert order["days_until_due"] == 19  # type: ignore[index]
    assert order["overdue"] is False  # type: ignore[index]
    shown = fac_ok(cli, "work-show", "WO-01", "--as-of", "2026-01-11")
    assert shown["age_days"] == 10  # type: ignore[index]
    assert shown["days_until_due"] == 9  # type: ignore[index]


def test_work_assignment_rules(cli: Cli) -> None:
    seed_base(cli)
    add_contractor(cli)
    both = fac_err(
        cli,
        "work-add",
        "WO-01",
        "--facility",
        "LODGE-01",
        "--title",
        "Fix",
        "--category",
        "repair",
        "--requested-by",
        "M-01",
        "--assigned-member",
        "M-02",
        "--contractor",
        "CON-01",
        "--opened-on",
        "2026-01-01",
        "--due-on",
        "2026-01-20",
        exit_code=2,
    )
    assert both == "conflicting_fields"
    unassigned = add_work(cli, "WO-02")
    assert unassigned["assigned_member_code"] is None  # type: ignore[index]
    by_contractor = add_work(cli, "WO-03", contractor="CON-01")
    assert by_contractor["contractor_code"] == "CON-01"  # type: ignore[index]
    listed = fac_ok(cli, "work-list", "--contractor", "CON-01")
    assert [row["code"] for row in listed] == ["WO-03"]  # type: ignore[union-attr]


def test_expired_insurance_contractor_refused(cli: Cli) -> None:
    seed_base(cli)
    add_contractor(cli, "OLD-01", insurance_expires_on="2025-12-31")
    refused = fac_err(
        cli,
        "work-add",
        "WO-01",
        "--facility",
        "LODGE-01",
        "--title",
        "Fix",
        "--category",
        "repair",
        "--requested-by",
        "M-01",
        "--contractor",
        "OLD-01",
        "--opened-on",
        "2026-01-01",
        "--due-on",
        "2026-01-20",
    )
    assert refused == "contractor_insurance_expired"
    # Cover through the expiry date itself is still usable that day.
    add_contractor(cli, "EDGE-01", insurance_expires_on="2026-01-01")
    edge = add_work(cli, "WO-02", contractor="EDGE-01")
    assert edge["contractor_code"] == "EDGE-01"  # type: ignore[index]
    add_contractor(cli, "SUS-01", status="suspended")
    suspended = fac_err(
        cli,
        "work-add",
        "WO-03",
        "--facility",
        "LODGE-01",
        "--title",
        "Fix",
        "--category",
        "repair",
        "--requested-by",
        "M-01",
        "--contractor",
        "SUS-01",
        "--opened-on",
        "2026-01-01",
        "--due-on",
        "2026-01-20",
    )
    assert suspended == "contractor_not_active"


def test_work_blocked_requires_reason_and_clears(cli: Cli) -> None:
    seed_base(cli)
    add_work(cli)
    assert fac_err(cli, "work-advance", "WO-01", "--status", "blocked", exit_code=2) == (
        "blocked_reason_required"
    )
    blocked = fac_ok(
        cli, "work-advance", "WO-01", "--status", "blocked", "--blocked-reason", "Waiting on parts"
    )
    assert blocked["status"] == "blocked"  # type: ignore[index]
    assert blocked["blocked_reason"] == "Waiting on parts"  # type: ignore[index]
    resumed = fac_ok(cli, "work-advance", "WO-01", "--status", "in_progress")
    assert resumed["blocked_reason"] == ""  # type: ignore[index]
    # Blocked cannot jump straight to done.
    fac_ok(cli, "work-advance", "WO-01", "--status", "blocked", "--blocked-reason", "Snow")
    jump = fac_err(
        cli,
        "work-advance",
        "WO-01",
        "--status",
        "done",
        "--actual-cost-cents",
        "1000",
        "--completion-note",
        "Done",
    )
    assert jump == "invalid_state_transition"


def test_work_completion_gates_and_variance(cli: Cli) -> None:
    seed_base(cli)
    add_work(cli)
    fac_ok(cli, "work-advance", "WO-01", "--status", "in_progress")
    assert (
        fac_err(cli, "work-advance", "WO-01", "--status", "done", exit_code=2)
        == "actual_cost_required"
    )
    no_note = fac_err(
        cli,
        "work-advance",
        "WO-01",
        "--status",
        "done",
        "--actual-cost-cents",
        "125000",
        exit_code=2,
    )
    assert no_note == "completion_note_required"
    done = fac_ok(
        cli,
        "work-advance",
        "WO-01",
        "--status",
        "done",
        "--actual-cost-cents",
        "125000",
        "--completion-note",
        "Boiler valve replaced",
        "--completed-on",
        "2026-01-15",
    )
    assert done["status"] == "done"  # type: ignore[index]
    assert done["variance_cents"] == 25000  # type: ignore[index]
    assert done["variance_basis_points"] == 2500  # type: ignore[index]
    assert done["completed_on"] == "2026-01-15"  # type: ignore[index]
    terminal = fac_err(cli, "work-advance", "WO-01", "--status", "open")
    assert terminal == "invalid_state_transition"


def test_variance_basis_points_rounding(cli: Cli) -> None:
    seed_base(cli)
    cases = [
        ("WO-A", "30000", "20000", -10000, -3333),
        ("WO-B", "30000", "40000", 10000, 3333),
        ("WO-C", "16000", "16001", 1, 1),
        ("WO-D", "0", "5000", 5000, None),
        ("WO-E", "80000", "60000", -20000, -2500),
    ]
    for code, estimated, actual, variance, basis_points in cases:
        add_work(cli, code, estimated_cost_cents=estimated)
        done = fac_ok(
            cli,
            "work-advance",
            code,
            "--status",
            "done",
            "--actual-cost-cents",
            actual,
            "--completion-note",
            "Finished",
            "--completed-on",
            "2026-01-10",
        )
        assert done["variance_cents"] == variance, code  # type: ignore[index]
        assert done["variance_basis_points"] == basis_points, code  # type: ignore[index]


def test_completion_fields_refused_on_other_transitions(cli: Cli) -> None:
    seed_base(cli)
    add_work(cli)
    refused = fac_err(
        cli,
        "work-advance",
        "WO-01",
        "--status",
        "in_progress",
        "--actual-cost-cents",
        "1000",
        exit_code=2,
    )
    assert refused == "conflicting_fields"
    cancelled = fac_ok(cli, "work-advance", "WO-01", "--status", "cancelled")
    assert cancelled["status"] == "cancelled"  # type: ignore[index]
    assert fac_err(cli, "work-advance", "WO-01", "--status", "open") == "invalid_state_transition"


def test_work_validation(cli: Cli) -> None:
    seed_base(cli)
    due_early = fac_err(
        cli,
        "work-add",
        "WO-01",
        "--facility",
        "LODGE-01",
        "--title",
        "Fix",
        "--category",
        "repair",
        "--requested-by",
        "M-01",
        "--opened-on",
        "2026-01-10",
        "--due-on",
        "2026-01-09",
        exit_code=2,
    )
    assert due_early == "due_before_opened"
    add_work(cli)
    duplicate = fac_err(
        cli,
        "work-add",
        "WO-01",
        "--facility",
        "LODGE-01",
        "--title",
        "Fix",
        "--category",
        "repair",
        "--requested-by",
        "M-01",
        "--opened-on",
        "2026-01-01",
        "--due-on",
        "2026-01-20",
    )
    assert duplicate == "duplicate_work_order_code"
    assert fac_err(cli, "work-show", "NOPE-01") == "work_order_not_found"
    early_done = fac_err(
        cli,
        "work-advance",
        "WO-01",
        "--status",
        "done",
        "--actual-cost-cents",
        "1000",
        "--completion-note",
        "Done",
        "--completed-on",
        "2025-12-31",
        exit_code=2,
    )
    assert early_done == "completed_before_opened"


def test_work_overdue_report(cli: Cli) -> None:
    seed_base(cli)
    add_work(cli, "WO-01", due_on="2026-01-10", priority="urgent")
    add_work(cli, "WO-02", facility="HUT-01", due_on="2026-01-05")
    add_work(cli, "WO-03", due_on="2026-02-01")
    fac_ok(
        cli,
        "work-advance",
        "WO-02",
        "--status",
        "done",
        "--actual-cost-cents",
        "1000",
        "--completion-note",
        "Done late but done",
        "--completed-on",
        "2026-01-06",
    )
    quiet = fac_ans(cli, 0, "work-overdue", "--as-of", "2026-01-10")
    assert quiet == []
    overdue = fac_ans(cli, 1, "work-overdue", "--as-of", "2026-01-25")
    assert [row["code"] for row in overdue] == ["WO-01"]  # type: ignore[union-attr]
    assert overdue[0]["days_overdue"] == 15  # type: ignore[index]
    scoped = fac_ans(cli, 0, "work-overdue", "--facility", "HUT-01", "--as-of", "2026-01-25")
    assert scoped == []


def test_work_aging_buckets_exact(cli: Cli) -> None:
    seed_base(cli)
    add_work(
        cli, "WO-NEW", opened_on="2026-03-25", due_on="2026-04-10", estimated_cost_cents="10000"
    )
    add_work(
        cli, "WO-MID", opened_on="2026-03-10", due_on="2026-04-10", estimated_cost_cents="20000"
    )
    add_work(
        cli, "WO-OLD", opened_on="2026-01-15", due_on="2026-02-01", estimated_cost_cents="30000"
    )
    add_work(
        cli, "WO-ANCIENT", opened_on="2025-10-01", due_on="2025-11-01", estimated_cost_cents="40000"
    )
    add_work(cli, "WO-DONE", opened_on="2025-10-01", due_on="2025-11-01")
    fac_ok(
        cli,
        "work-advance",
        "WO-DONE",
        "--status",
        "done",
        "--actual-cost-cents",
        "1000",
        "--completion-note",
        "Done",
        "--completed-on",
        "2025-10-20",
    )
    report = fac_ans(cli, 1, "work-aging", "--as-of", "2026-04-01")
    assert report["open_count"] == 4  # type: ignore[index]
    assert report["overdue_count"] == 2  # type: ignore[index]
    buckets = {row["bucket"]: row for row in report["buckets"]}  # type: ignore[union-attr]
    assert buckets["0_7"]["codes"] == ["WO-NEW"]
    assert buckets["0_7"]["estimated_cost_cents"] == 10000
    assert buckets["8_30"]["codes"] == ["WO-MID"]
    assert buckets["8_30"]["estimated_cost_cents"] == 20000
    assert buckets["31_90"]["codes"] == ["WO-OLD"]
    assert buckets["91_plus"]["codes"] == ["WO-ANCIENT"]
    assert buckets["91_plus"]["count"] == 1


def test_work_list_filters(cli: Cli) -> None:
    seed_base(cli)
    add_work(cli, "WO-01", priority="urgent", category="safety")
    add_work(cli, "WO-02", facility="HUT-01", priority="low", category="cleaning")
    fac_ok(cli, "work-advance", "WO-02", "--status", "in_progress")
    by_priority = fac_ok(cli, "work-list", "--priority", "urgent")
    assert [row["code"] for row in by_priority] == ["WO-01"]  # type: ignore[union-attr]
    by_status = fac_ok(cli, "work-list", "--status", "in_progress")
    assert [row["code"] for row in by_status] == ["WO-02"]  # type: ignore[union-attr]
    by_category = fac_ok(cli, "work-list", "--category", "cleaning")
    assert [row["code"] for row in by_category] == ["WO-02"]  # type: ignore[union-attr]
    by_facility = fac_ok(cli, "work-list", "--facility", "HUT-01")
    assert [row["code"] for row in by_facility] == ["WO-02"]  # type: ignore[union-attr]
