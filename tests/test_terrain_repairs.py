"""Boundary repairs, terrain summary, and zone readiness."""

from __future__ import annotations

from conftest import Cli, answer, flags, seed_feature, seed_repair, seed_segment, seed_terrain_base


def _check(cli: Cli, result: str, at: str) -> object:
    return cli.ok(
        "terrain",
        "check-record",
        *flags(segment="SEG-01", member="M-01", result=result, checked_at=at),
    )


def test_repair_lifecycle_requires_passing_recheck(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli)
    _check(cli, "fail", "2026-01-05T08:00")
    repair = seed_repair(
        cli,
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
    started = cli.ok("terrain", "repair-advance", "REP-01", "in_progress")
    assert started["status"] == "in_progress"
    # The latest check is still the failure that raised the repair.
    assert (
        cli.error("terrain", "repair-advance", "REP-01", "done", "--on", "2026-01-07")
        == "repair_recheck_required"
    )
    _check(cli, "pass", "2026-01-07T08:00")
    done = cli.ok("terrain", "repair-advance", "REP-01", "done", "--on", "2026-01-07")
    assert done["status"] == "done"
    assert done["completed_on"] == "2026-01-07"
    assert cli.error("terrain", "repair-advance", "REP-01", "open") == "invalid_state_transition"
    segment = cli.ok("terrain", "segment-show", "SEG-01", "--as-of", "2026-01-08")
    assert segment["status"] == "ok"
    assert segment["open_repairs"] == 0
    assert [row["code"] for row in segment["repairs"]] == ["REP-01"]


def test_recheck_must_postdate_repair_opening(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli)
    _check(cli, "pass", "2026-01-03T08:00")
    seed_repair(cli, opened_on="2026-01-06")
    # A pass from before the repair opened does not verify the repair.
    assert (
        cli.error("terrain", "repair-advance", "REP-01", "done", "--on", "2026-01-07")
        == "repair_recheck_required"
    )
    _check(cli, "pass", "2026-01-06T08:00")
    done = cli.ok("terrain", "repair-advance", "REP-01", "done", "--on", "2026-01-06")
    assert done["status"] == "done"


def test_open_critical_repair_holds_segment_at_needs_repair(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli)
    _check(cli, "fail", "2026-01-05T08:00")
    seed_repair(cli, priority="critical", title="Replace snapped rope")
    held = _check(cli, "pass", "2026-01-07T08:00")
    assert held["segment_status"] == "needs_repair"
    assert held["held_by_critical_repair"] is True
    segment = cli.ok("terrain", "segment-show", "SEG-01", "--as-of", "2026-01-08")
    assert segment["status"] == "needs_repair"
    assert segment["open_critical_repairs"] == 1
    # Completing the repair (recheck already on record) frees the line,
    # but it still takes one more passing check to return to ok.
    cli.ok("terrain", "repair-advance", "REP-01", "done", "--on", "2026-01-07")
    freed = _check(cli, "pass", "2026-01-08T08:00")
    assert freed["segment_status"] == "ok"
    assert freed["held_by_critical_repair"] is False


def test_repair_list_filters_order_and_overdue(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli)
    seed_segment(cli, "SEG-02", kind="fence")
    seed_repair(cli, "REP-01", priority="low", due_on="2026-01-20")
    seed_repair(cli, "REP-02", priority="critical", due_on="2026-01-09")
    seed_repair(cli, "REP-03", segment="SEG-02", priority="high", due_on="2026-01-08")
    rows = cli.ok("terrain", "repair-list", "--as-of", "2026-01-07")
    assert [row["code"] for row in rows] == ["REP-02", "REP-03", "REP-01"]
    assert all(row["overdue"] is False for row in rows)
    overdue = answer(cli, 1, "terrain", "repair-list", "--overdue-only", "--as-of", "2026-01-11")
    assert [(row["code"], row["overdue_days"]) for row in overdue] == [
        ("REP-02", 2),
        ("REP-03", 3),
    ]
    by_segment = cli.ok("terrain", "repair-list", "--segment", "SEG-02")
    assert [row["code"] for row in by_segment] == ["REP-03"]
    cancelled = cli.ok("terrain", "repair-advance", "REP-03", "cancelled")
    assert cancelled["status"] == "cancelled"
    still = answer(cli, 1, "terrain", "repair-list", "--overdue-only", "--as-of", "2026-01-11")
    assert [row["code"] for row in still] == ["REP-02"]


def test_repair_create_refusals(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli)
    seed_repair(cli)
    assert (
        cli.error("terrain", "repair-add", "REP-01", *flags(segment="SEG-01", title="Dupe"))
        == "duplicate_repair_code"
    )
    assert (
        cli.error(
            "terrain",
            "repair-add",
            "REP-09",
            *flags(
                segment="SEG-01",
                title="Backwards",
                opened_on="2026-01-06",
                due_on="2026-01-05",
            ),
            exit_code=2,
        )
        == "due_before_opened"
    )
    cli.ok("terrain", "segment-status", "SEG-01", "closed")
    assert (
        cli.error("terrain", "repair-add", "REP-09", *flags(segment="SEG-01", title="Too late"))
        == "segment_closed"
    )


def test_summary_counts_and_overdue_totals(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli)
    seed_segment(cli, "SEG-02", kind="fence", length_m="100")
    seed_feature(cli)
    seed_feature(cli, "FEA-02", kind="rail", size_m="6")
    _check(cli, "fail", "2026-01-05T08:00")
    seed_repair(cli, priority="critical", due_on="2026-01-09")
    summary = cli.ok("terrain", "summary", "--as-of", "2026-01-11")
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


def test_readiness_reports_blocking_issues_and_exit_code(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli)
    seed_feature(cli)
    _check(cli, "fail", "2026-01-05T08:00")
    seed_repair(cli, priority="critical", due_on="2026-01-09")
    report = answer(cli, 1, "terrain", "readiness", "--as-of", "2026-01-11")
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
    _check(cli, "pass", "2026-01-11T08:00")
    cli.ok("terrain", "repair-advance", "REP-01", "done", "--on", "2026-01-11")
    _check(cli, "pass", "2026-01-11T09:00")
    cli.ok(
        "terrain",
        "inspection-record",
        *flags(
            feature="FEA-01",
            member="M-01",
            result="pass",
            inspected_at="2026-01-11T08:00",
        ),
    )
    report = answer(cli, 0, "terrain", "readiness", "--as-of", "2026-01-11")
    assert report["readiness_failures"] == 0
    assert all(row["blocking_issues"] == [] for row in report["zones"])


def test_readiness_ignores_closed_zones_for_exit_code(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli)
    _check(cli, "fail", "2026-01-05T08:00")
    cli.ok("zone", "status", "T-01", "closed")
    report = answer(cli, 0, "terrain", "readiness", "--as-of", "2026-01-06")
    assert report["readiness_failures"] == 0
    trail = next(row for row in report["zones"] if row["zone_code"] == "T-01")
    assert trail["blocking_issues"] == ["segment SEG-01 needs_repair"]
