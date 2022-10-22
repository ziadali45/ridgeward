"""Inspections, contractor insurance, summary/spend/workload reports."""

from __future__ import annotations

from conftest import Cli
from facility_support import (
    add_contractor,
    add_system,
    add_work,
    advance,
    complete,
    contractor_error,
    fac_ans,
    fac_err,
    fac_ok,
    inspection_error,
    record_inspection,
    seed_base,
    service,
)


def test_inspection_record_exact(facility_cli: Cli) -> None:
    inspection = record_inspection(facility_cli, findings_count="2")
    assert inspection["facility_code"] == "LODGE-01"  # type: ignore[index]
    assert inspection["inspector_code"] == "M-01"  # type: ignore[index]
    assert inspection["result"] == "pass"  # type: ignore[index]
    assert inspection["findings_count"] == 2  # type: ignore[index]
    assert inspection["next_due_on"] == "2026-07-05"  # type: ignore[index]
    assert inspection["facility_status"] == "open"  # type: ignore[index]
    listed = fac_ok(
        facility_cli, "inspection-list", "--facility", "LODGE-01", "--as-of", "2026-06-05"
    )
    assert listed[0]["days_until_due"] == 30  # type: ignore[index]


def test_failed_fire_inspection_closes_until_pass(facility_cli: Cli) -> None:
    failed = record_inspection(
        facility_cli, kind="fire", result="fail", findings_count="3", next_due_on="2026-02-05"
    )
    assert failed["facility_status"] == "closed"  # type: ignore[index]
    lodge = fac_ok(facility_cli, "show", "LODGE-01")
    assert lodge["status_reason"] == "failed_fire_inspection"  # type: ignore[index]
    assert fac_err(facility_cli, "status", "LODGE-01", "open") == "facility_fire_hold"
    # A passing general inspection does not lift the fire hold.
    general = record_inspection(facility_cli, "INS-02", on_date="2026-01-20")
    assert general["facility_status"] == "closed"  # type: ignore[index]
    passed = record_inspection(
        facility_cli, "INS-03", kind="fire", on_date="2026-01-25", next_due_on="2027-01-25"
    )
    assert passed["facility_status"] == "open"  # type: ignore[index]
    lodge = fac_ok(facility_cli, "show", "LODGE-01")
    assert lodge["status_reason"] == ""  # type: ignore[index]


def test_failed_non_fire_inspection_keeps_facility_open(facility_cli: Cli) -> None:
    for index, kind in enumerate(("structural", "electrical", "general")):
        result = record_inspection(
            facility_cli, f"INS-0{index + 1}", kind=kind, result="fail", findings_count="1"
        )
        assert result["facility_status"] == "open", kind  # type: ignore[index]


def test_fire_hold_downgrades_to_critical_restriction(facility_cli: Cli) -> None:
    add_system(facility_cli)
    service(facility_cli, "HEAT-01", "2026-01-10", "failed")
    record_inspection(facility_cli, kind="fire", result="fail", findings_count="2")
    lodge = fac_ok(facility_cli, "show", "LODGE-01")
    assert lodge["status"] == "closed"  # type: ignore[index]
    passed = record_inspection(facility_cli, "INS-02", kind="fire", on_date="2026-01-20")
    assert passed["facility_status"] == "restricted"  # type: ignore[index]
    fixed = service(facility_cli, "HEAT-01", "2026-01-22", "passed")
    assert fixed["facility_status"] == "open"  # type: ignore[index]


def test_inspection_validation(facility_cli: Cli) -> None:
    failed = inspection_error(facility_cli, kind="fire", result="fail", next_due_on="2026-02-05")
    assert failed == "findings_required"
    bad_due = inspection_error(facility_cli, kind="fire", next_due_on="2026-01-05")
    assert bad_due == "invalid_next_due"
    record_inspection(facility_cli)
    duplicate = inspection_error(
        facility_cli, exit_code=1, on_date="2026-01-06", next_due_on="2026-07-06"
    )
    assert duplicate == "duplicate_inspection_code"


def test_overdue_inspections_latest_only(facility_cli: Cli) -> None:
    record_inspection(facility_cli, "INS-01", kind="fire", next_due_on="2026-02-01")
    record_inspection(
        facility_cli, "INS-02", kind="fire", on_date="2026-01-20", next_due_on="2027-01-20"
    )
    record_inspection(
        facility_cli, "INS-03", facility="HUT-01", kind="structural", next_due_on="2026-03-01"
    )
    quiet = fac_ans(facility_cli, 0, "inspection-overdue", "--as-of", "2026-03-01")
    assert quiet == []
    overdue = fac_ans(facility_cli, 1, "inspection-overdue", "--as-of", "2026-03-16")
    assert [row["code"] for row in overdue] == ["INS-03"]  # type: ignore[union-attr]
    assert overdue[0]["days_overdue"] == 15  # type: ignore[index]
    assert overdue[0]["facility_code"] == "HUT-01"  # type: ignore[index]


def test_contractor_create_and_contact_validation(facility_cli: Cli) -> None:
    contractor = add_contractor(facility_cli, phone="+1 (555) 010-2030")
    assert contractor["trade"] == "hvac"  # type: ignore[index]
    assert contractor["insurance_expired"] is False  # type: ignore[index]
    assert contractor["usable"] is True  # type: ignore[index]
    assert contractor_error(facility_cli, "BAD-01", email="not-an-email") == "invalid_email"
    assert contractor_error(facility_cli, "BAD-02", email=None, phone="call me") == "invalid_phone"
    assert contractor_error(facility_cli, "BAD-03", email=None) == "missing_contact"
    duplicate = contractor_error(facility_cli, "CON-01", exit_code=1, name="Again")
    assert duplicate == "duplicate_contractor_code"
    listed = fac_ok(facility_cli, "contractor-list", "--trade", "hvac", "--as-of", "2026-01-01")
    assert listed[0]["insurance_days_left"] == 365  # type: ignore[index]


def test_contractor_expiring_report(facility_cli: Cli) -> None:
    add_contractor(facility_cli, "CON-01", insurance_expires_on="2026-01-20")
    add_contractor(facility_cli, "CON-02", insurance_expires_on="2025-12-01")
    add_contractor(facility_cli, "CON-03", insurance_expires_on="2027-06-01")
    add_contractor(facility_cli, "CON-04", insurance_expires_on="2026-01-10", status="inactive")
    quiet = fac_ans(
        facility_cli, 0, "contractor-expiring", "--as-of", "2025-11-01", "--within-days", "10"
    )
    assert quiet == []
    report = fac_ans(
        facility_cli, 1, "contractor-expiring", "--as-of", "2026-01-01", "--within-days", "30"
    )
    assert [row["code"] for row in report] == ["CON-02", "CON-01"]  # type: ignore[union-attr]
    assert report[0]["insurance_expired"] is True  # type: ignore[index]
    assert report[0]["insurance_days_left"] == -31  # type: ignore[index]
    assert report[1]["insurance_days_left"] == 19  # type: ignore[index]
    assert report[1]["usable"] is True  # type: ignore[index]


def _seed_spend(cli: Cli) -> None:
    seed_base(cli)
    add_system(cli)
    service(cli, "HEAT-01", "2026-01-10", "passed", cost_cents="45000")
    add_work(cli, "WO-01", category="repair")
    complete(cli, "WO-01", "125000")
    add_work(cli, "WO-02", facility="HUT-01", category="safety")
    complete(cli, "WO-02", "30000", on="2026-02-01")
    add_work(cli, "WO-03", category="repair", due_on="2026-03-01")


def test_spend_report_exact(cli: Cli) -> None:
    _seed_spend(cli)
    spend = fac_ok(cli, "spend", "--from", "2026-01-01", "--to", "2026-01-31")
    assert spend["work_order_cents"] == 125000  # type: ignore[index]
    assert spend["service_cents"] == 45000  # type: ignore[index]
    assert spend["total_cents"] == 170000  # type: ignore[index]
    assert spend["completed_work_count"] == 1  # type: ignore[index]
    assert spend["estimated_work_cents"] == 100000  # type: ignore[index]
    assert spend["work_variance_cents"] == 25000  # type: ignore[index]
    assert spend["work_variance_basis_points"] == 2500  # type: ignore[index]
    by_category = {row["category"]: row["cents"] for row in spend["by_category"]}  # type: ignore[union-attr]
    assert by_category == {
        "repair": 125000,
        "maintenance": 0,
        "safety": 0,
        "cleaning": 0,
        "upgrade": 0,
        "follow_up": 0,
    }
    by_facility = {row["facility_code"]: row for row in spend["by_facility"]}  # type: ignore[union-attr]
    assert by_facility["LODGE-01"]["total_cents"] == 170000
    assert "HUT-01" not in by_facility
    february = fac_ok(cli, "spend", "--from", "2026-02-01", "--to", "2026-02-28")
    assert february["total_cents"] == 30000  # type: ignore[index]
    assert (
        fac_err(cli, "spend", "--from", "2026-02-01", "--to", "2026-01-01", exit_code=2)
        == "invalid_window"
    )


def test_summary_attention_and_totals(cli: Cli) -> None:
    _seed_spend(cli)
    add_work(cli, "WO-04", priority="urgent", due_on="2026-01-10")
    add_work(cli, "WO-05", priority="low", due_on="2026-03-01")
    advance(cli, "WO-05", "blocked", blocked_reason="Parts")
    record_inspection(cli, "INS-01", kind="fire", next_due_on="2026-01-20")
    summary = fac_ans(
        cli, 1, "summary", "--as-of", "2026-02-01", "--from", "2026-01-01", "--to", "2026-01-31"
    )
    totals = summary["totals"]  # type: ignore[index]
    assert totals["facilities"] == 2
    assert totals["open"] == 2
    assert totals["open_work_count"] == 3
    assert totals["overdue_work_count"] == 1
    assert totals["overdue_inspection_count"] == 1
    assert totals["overdue_service_count"] == 0
    assert totals["spend_cents"] == 170000
    assert totals["attention_count"] == 2
    assert totals["critical_systems_out"] == 0
    assert totals["contractors_insurance_expired"] == 0
    assert totals["contractors_insurance_expiring_30d"] == 0
    lodge = next(row for row in summary["facilities"] if row["facility_code"] == "LODGE-01")  # type: ignore[union-attr]
    assert lodge["open_work_by_priority"] == {
        "low": 1,
        "normal": 1,
        "high": 0,
        "urgent": 1,
    }
    assert lodge["blocked_work_count"] == 1
    assert lodge["spend_cents"] == 170000
    hut = next(row for row in summary["facilities"] if row["facility_code"] == "HUT-01")  # type: ignore[union-attr]
    assert hut["attention_count"] == 0


def test_summary_quiet_exit_zero(facility_cli: Cli) -> None:
    summary = fac_ans(facility_cli, 0, "summary", "--as-of", "2026-01-01")
    assert summary["totals"]["attention_count"] == 0  # type: ignore[index]
    assert summary["totals"]["facilities"] == 2  # type: ignore[index]


def test_contractor_workload_report(facility_cli: Cli) -> None:
    add_contractor(facility_cli, "CON-01")
    add_contractor(facility_cli, "CON-02", trade="plumbing")
    add_work(
        facility_cli,
        "WO-01",
        contractor="CON-01",
        due_on="2026-01-10",
        estimated_cost_cents="50000",
    )
    add_work(facility_cli, "WO-02", contractor="CON-01", estimated_cost_cents="70000")
    advance(facility_cli, "WO-02", "blocked", blocked_reason="Access")
    add_work(facility_cli, "WO-03", contractor="CON-01", estimated_cost_cents="90000")
    complete(facility_cli, "WO-03", "95000", on="2026-01-18")
    workload = fac_ans(
        facility_cli,
        1,
        "contractor-workload",
        "--as-of",
        "2026-01-20",
        "--from",
        "2026-01-01",
        "--to",
        "2026-01-31",
    )
    rows = {row["contractor_code"]: row for row in workload}  # type: ignore[union-attr]
    assert rows["CON-01"]["open_count"] == 2
    assert rows["CON-01"]["blocked_count"] == 1
    assert rows["CON-01"]["overdue_count"] == 1
    assert rows["CON-01"]["open_estimated_cents"] == 120000
    assert rows["CON-01"]["completed_count"] == 1
    assert rows["CON-01"]["completed_cents"] == 95000
    assert rows["CON-02"]["open_count"] == 0
    assert rows["CON-02"]["completed_cents"] == 0
    quiet = fac_ans(facility_cli, 0, "contractor-workload", "--as-of", "2026-01-05")
    assert len(quiet) == 2  # type: ignore[arg-type]
