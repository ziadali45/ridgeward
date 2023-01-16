"""Boundary repairs, terrain summary, and zone readiness."""

from __future__ import annotations

from conftest import (
    Cli,
    answer,
    flags,
    inspect_feature,
    seed_feature,
    seed_repair,
    seed_segment,
    seed_terrain_base,
    terrain_error,
    terrain_validation_error,
)
from conftest import check_segment as check


def _done_refused(cli: Cli) -> None:
    """Closing REP-01 on 2026-01-07 without a verifying recheck refuses."""
    terrain_error(
        cli, "repair_recheck_required", "repair-advance", "REP-01", "done", "--on", "2026-01-07"
    )


def test_repair_lifecycle_requires_passing_recheck(boundary_cli: Cli) -> None:
    check(boundary_cli, "fail", "2026-01-05T08:00")
    repair = seed_repair(
        boundary_cli,
        title="Re-tension north rope",
        assigned="M-01",
        priority="high",
        due_on="2026-01-10",
    )
    assert repair["status"] == "open"
    assert repair["segment_code"] == "SEG-01"
    assert repair["zone_code"] == "T-01"
    assert repair["assigned_member_code"] == "M-01"
    assert repair["completed_on"] is None
    started = boundary_cli.ok("terrain", "repair-advance", "REP-01", "in_progress")
    assert started["status"] == "in_progress"
    # The latest check is still the failure that raised the repair.
    _done_refused(boundary_cli)
    check(boundary_cli, "pass", "2026-01-07T08:00")
    done = boundary_cli.ok("terrain", "repair-advance", "REP-01", "done", "--on", "2026-01-07")
    assert done["status"] == "done"
    assert done["completed_on"] == "2026-01-07"
    terrain_error(boundary_cli, "invalid_state_transition", "repair-advance", "REP-01", "open")
    segment = boundary_cli.ok("terrain", "segment-show", "SEG-01", "--as-of", "2026-01-08")
    assert segment["status"] == "ok"
    assert segment["open_repairs"] == 0
    assert [row["code"] for row in segment["repairs"]] == ["REP-01"]


def test_recheck_must_postdate_repair_opening(boundary_cli: Cli) -> None:
    check(boundary_cli, "pass", "2026-01-03T08:00")
    seed_repair(boundary_cli, opened_on="2026-01-06")
    # A pass from before the repair opened does not verify the repair.
    _done_refused(boundary_cli)
    check(boundary_cli, "pass", "2026-01-06T08:00")
    done = boundary_cli.ok("terrain", "repair-advance", "REP-01", "done", "--on", "2026-01-06")
    assert done["status"] == "done"


def test_open_critical_repair_holds_segment_at_needs_repair(boundary_cli: Cli) -> None:
    check(boundary_cli, "fail", "2026-01-05T08:00")
    seed_repair(boundary_cli, priority="critical", title="Replace snapped rope")
    held = check(boundary_cli, "pass", "2026-01-07T08:00")
    assert held["segment_status"] == "needs_repair"
    assert held["held_by_critical_repair"] is True
    segment = boundary_cli.ok("terrain", "segment-show", "SEG-01", "--as-of", "2026-01-08")
    assert segment["status"] == "needs_repair"
    assert segment["open_critical_repairs"] == 1
    # Completing the repair (recheck already on record) frees the line,
    # but it still takes one more passing check to return to ok.
    boundary_cli.ok("terrain", "repair-advance", "REP-01", "done", "--on", "2026-01-07")
    freed = check(boundary_cli, "pass", "2026-01-08T08:00")
    assert freed["segment_status"] == "ok"
    assert freed["held_by_critical_repair"] is False


def test_repair_list_filters_order_and_overdue(boundary_cli: Cli) -> None:
    seed_segment(boundary_cli, "SEG-02", kind="fence")
    seed_repair(boundary_cli, "REP-01", priority="low", due_on="2026-01-20")
    seed_repair(boundary_cli, "REP-02", priority="critical", due_on="2026-01-09")
    seed_repair(boundary_cli, "REP-03", segment="SEG-02", priority="high", due_on="2026-01-08")
    rows = boundary_cli.ok("terrain", "repair-list", "--as-of", "2026-01-07")
    assert [row["code"] for row in rows] == ["REP-02", "REP-03", "REP-01"]
    assert all(row["overdue"] is False for row in rows)
    overdue = answer(
        boundary_cli, 1, "terrain", "repair-list", "--overdue-only", "--as-of", "2026-01-11"
    )
    assert [(row["code"], row["overdue_days"]) for row in overdue] == [
        ("REP-02", 2),
        ("REP-03", 3),
    ]
    by_segment = boundary_cli.ok("terrain", "repair-list", "--segment", "SEG-02")
    assert [row["code"] for row in by_segment] == ["REP-03"]
    cancelled = boundary_cli.ok("terrain", "repair-advance", "REP-03", "cancelled")
    assert cancelled["status"] == "cancelled"
    still = answer(
        boundary_cli, 1, "terrain", "repair-list", "--overdue-only", "--as-of", "2026-01-11"
    )
    assert [row["code"] for row in still] == ["REP-02"]


def test_repair_create_refusals(boundary_cli: Cli) -> None:
    seed_repair(boundary_cli)
    dupe = flags(segment="SEG-01", title="Dupe")
    terrain_error(boundary_cli, "duplicate_repair_code", "repair-add", "REP-01", *dupe)
    backwards = flags(
        segment="SEG-01", title="Backwards", opened_on="2026-01-06", due_on="2026-01-05"
    )
    terrain_validation_error(boundary_cli, "due_before_opened", "repair-add", "REP-09", *backwards)
    boundary_cli.ok("terrain", "segment-status", "SEG-01", "closed")
    late = flags(segment="SEG-01", title="Too late")
    terrain_error(boundary_cli, "segment_closed", "repair-add", "REP-09", *late)


def test_summary_counts_and_overdue_totals(boundary_cli: Cli) -> None:
    seed_segment(boundary_cli, "SEG-02", kind="fence", length_m="100")
    seed_feature(boundary_cli)
    seed_feature(boundary_cli, "FEA-02", kind="rail", size_m="6")
    check(boundary_cli, "fail", "2026-01-05T08:00")
    seed_repair(boundary_cli, priority="critical", due_on="2026-01-09")
    summary = boundary_cli.ok("terrain", "summary", "--as-of", "2026-01-11")
    assert summary["as_of"] == "2026-01-11"
    assert summary["segments_by_status"] == {"needs_repair": 1, "ok": 1}
    assert summary["segments_by_kind"] == {"fence": 1, "rope_line": 1}
    assert summary["boundary_length_m"] == 550
    assert summary["features_by_status"] == {"open": 2}
    assert summary["features_by_kind"] == {"jump": 1, "rail": 1}
    assert summary["open_repairs_by_priority"] == {"critical": 1}
    assert summary["closures_by_status"] == {}
    # SEG-02 due 2026-01-08; SEG-01 rechecked 01-05 due 01-12.
    assert summary["overdue_checks"] == 1
    # Jump interval 1d from 01-01, rail 7d from 01-01: both due by 01-11.
    assert summary["overdue_inspections"] == 2
    assert summary["overdue_repairs"] == 1


def test_readiness_reports_blocking_issues_and_exit_code(boundary_cli: Cli) -> None:
    seed_feature(boundary_cli)
    check(boundary_cli, "fail", "2026-01-05T08:00")
    seed_repair(boundary_cli, priority="critical", due_on="2026-01-09")
    report = answer(boundary_cli, 1, "terrain", "readiness", "--as-of", "2026-01-11")
    assert report["readiness_failures"] == 1
    zones = {row["zone_code"]: row for row in report["zones"]}
    trail = zones["T-01"]
    assert trail["segments_ok"] == 0
    assert trail["segments_total"] == 1
    assert trail["blocking_issues"] == [
        "segment SEG-01 needs_repair",
        "repair REP-01 critical open",
        "repair REP-01 overdue by 2d",
    ]
    park = zones["TP-01"]
    assert park["features_open"] == 1
    assert park["features_total"] == 1
    assert park["blocking_issues"] == ["feature FEA-01 inspection overdue by 9d"]
    # Fix the line and the park; readiness goes green.
    check(boundary_cli, "pass", "2026-01-11T08:00")
    boundary_cli.ok("terrain", "repair-advance", "REP-01", "done", "--on", "2026-01-11")
    check(boundary_cli, "pass", "2026-01-11T09:00")
    inspect_feature(boundary_cli, "pass", "2026-01-11T08:00")
    report = answer(boundary_cli, 0, "terrain", "readiness", "--as-of", "2026-01-11")
    assert report["readiness_failures"] == 0
    assert all(row["blocking_issues"] == [] for row in report["zones"])


def test_readiness_ignores_closed_zones_for_exit_code(boundary_cli: Cli) -> None:
    check(boundary_cli, "fail", "2026-01-05T08:00")
    boundary_cli.ok("zone", "status", "T-01", "closed")
    report = answer(boundary_cli, 0, "terrain", "readiness", "--as-of", "2026-01-06")
    assert report["readiness_failures"] == 0
    trail = next(row for row in report["zones"] if row["zone_code"] == "T-01")
    assert trail["blocking_issues"] == ["segment SEG-01 needs_repair"]


def test_repair_assign_and_show(boundary_cli: Cli) -> None:
    seed_repair(boundary_cli, priority="critical", due_on="2026-01-09")
    shown = boundary_cli.ok("terrain", "repair-show", "REP-01")
    assert shown["assigned_member_code"] is None
    assigned = boundary_cli.ok("terrain", "repair-assign", "REP-01", "--assigned", "M-01")
    assert assigned["assigned_member_code"] == "M-01"
    terrain_validation_error(
        boundary_cli, "no_changes", "repair-assign", "REP-01", "--assigned", "M-01"
    )
    terrain_error(boundary_cli, "member_not_found", "repair-assign", "REP-01", "--assigned", "M-99")
    boundary_cli.ok("terrain", "repair-advance", "REP-01", "cancelled")
    terrain_error(boundary_cli, "repair_not_open", "repair-assign", "REP-01", "--assigned", "M-01")


def test_sweep_orders_morning_work_list(boundary_cli: Cli) -> None:
    seed_feature(boundary_cli)
    check(boundary_cli, "fail", "2026-01-05T08:00")
    seed_repair(boundary_cli, priority="critical", due_on="2026-01-09")
    seed_repair(boundary_cli, "REP-02", priority="low", due_on="2026-01-08")
    items = answer(boundary_cli, 1, "terrain", "sweep", "--as-of", "2026-01-11")
    assert [(item["kind"], item["code"], item["overdue_days"]) for item in items] == [
        ("repair", "REP-01", 2),
        ("feature_inspection", "FEA-01", 9),
        ("repair", "REP-02", 3),
    ]
    assert items[0]["detail"] == "critical repair on SEG-01"
    assert items[1]["zone_code"] == "TP-01"
    early = answer(boundary_cli, 1, "terrain", "sweep", "--as-of", "2026-01-02")
    assert [(item["kind"], item["code"]) for item in early] == [("repair", "REP-01")]


def test_summary_activity_and_readiness_percentages(boundary_cli: Cli) -> None:
    seed_feature(boundary_cli)
    check(boundary_cli, "pass", "2026-01-10T08:00")
    inspect_feature(boundary_cli, "pass", "2026-01-10T09:00")
    seed_repair(boundary_cli, priority="high")
    summary = boundary_cli.ok("terrain", "summary", "--as-of", "2026-01-11")
    assert summary["segments_ok_length_m"] == 450
    assert summary["features_open"] == 1
    assert summary["unassigned_open_repairs"] == 1
    assert summary["checks_last_7d"] == 1
    assert summary["inspections_last_7d"] == 1
    report = answer(boundary_cli, 0, "terrain", "readiness", "--as-of", "2026-01-11")
    zones = {row["zone_code"]: row for row in report["zones"]}
    assert zones["T-01"]["segments_ok_pct"] == 100.0
    assert zones["T-01"]["features_open_pct"] is None
    assert zones["T-01"]["boundary_length_m"] == 450
    assert zones["TP-01"]["features_open_pct"] == 100.0
    assert zones["TP-01"]["segments_ok_pct"] is None


def test_workload_counts_recent_terrain_work(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli, installed_on="2025-10-01")
    seed_feature(cli)
    cli.ok(
        "member",
        "add",
        "M-02",
        *flags(name="Second Member", role="patroller", joined_on="2024-11-01"),
    )
    check(cli, "pass", "2025-11-01T08:00", member="M-02")
    check(cli, "pass", "2026-01-10T08:00")
    inspect_feature(cli, "pass", "2026-01-10T09:00")
    seed_repair(cli, assigned="M-02")
    rows = cli.ok("terrain", "workload", "--as-of", "2026-01-11")
    assert [
        (row["member_code"], row["checks"], row["inspections"], row["open_repairs"], row["total"])
        for row in rows
    ] == [
        ("M-01", 1, 1, 0, 2),
        ("M-02", 0, 0, 1, 1),
    ]
    wide = cli.ok("terrain", "workload", "--as-of", "2026-01-11", "--days", "90")
    assert wide[1]["checks"] == 1
    summary = cli.ok("terrain", "summary", "--as-of", "2026-01-11")
    assert summary["boundary_length_by_kind_m"] == {"rope_line": 450}
    assert summary["zones_without_segments"] == ["TP-01"]
    assert summary["park_zones_without_features"] == []
