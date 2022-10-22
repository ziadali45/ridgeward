"""Boundary segments and checks: lifecycle, due dates, refusals."""

from __future__ import annotations

from conftest import (
    Cli,
    answer,
    check_segment,
    flags,
    seed_segment,
    seed_terrain_base,
    terrain_error,
)


def test_segment_create_derives_due_date_and_lists(cli: Cli) -> None:
    seed_terrain_base(cli)
    segment = seed_segment(cli)
    assert segment["code"] == "SEG-01"
    assert segment["zone_code"] == "T-01"
    assert segment["status"] == "ok"
    assert segment["length_m"] == 450
    assert segment["last_checked_on"] is None
    assert segment["next_due_on"] == "2026-01-08"
    assert segment["open_repairs"] == 0
    seed_segment(cli, "SEG-02", kind="gate", name="Summit gate", length_m="6")
    seed_segment(cli, "SEG-03", zone="TP-01", kind="netting", name="Park netting")
    rows = cli.ok("terrain", "segment-list", "--as-of", "2026-01-05")
    assert [row["code"] for row in rows] == ["SEG-01", "SEG-02", "SEG-03"]
    assert all(row["check_overdue"] is False for row in rows)
    gates = cli.ok("terrain", "segment-list", "--kind", "gate")
    assert [row["code"] for row in gates] == ["SEG-02"]
    park = cli.ok("terrain", "segment-list", "--zone", "TP-01")
    assert [row["code"] for row in park] == ["SEG-03"]
    found = cli.ok("terrain", "segment-list", "--search", "summit")
    assert [row["code"] for row in found] == ["SEG-02"]
    shown = cli.ok("terrain", "segment-show", "SEG-01", "--as-of", "2026-01-05")
    assert shown["checks"] == []
    assert shown["repairs"] == []


def test_segment_create_refusals(boundary_cli: Cli) -> None:
    dupe = flags(zone="T-01", name="Dupe", kind="fence", length_m="10")
    terrain_error(boundary_cli, "duplicate_segment_code", "segment-add", "SEG-01", *dupe)
    lost = flags(zone="NOPE", name="Lost", kind="fence", length_m="10")
    terrain_error(boundary_cli, "zone_not_found", "segment-add", "SEG-09", *lost)
    zero = flags(zone="T-01", name="Zero", kind="fence", length_m="0")
    terrain_error(boundary_cli, "out_of_range", "segment-add", "SEG-09", *zero, exit_code=2)
    future = flags(
        zone="T-01", name="Future", kind="fence", length_m="10", installed_on="2999-01-01"
    )
    terrain_error(boundary_cli, "date_in_future", "segment-add", "SEG-09", *future, exit_code=2)
    terrain_error(boundary_cli, "segment_not_found", "segment-show", "SEG-99")


def test_check_fail_then_pass_moves_status_and_due_date(boundary_cli: Cli) -> None:
    failed = check_segment(boundary_cli, "fail", "2026-01-05T08:00", condition_notes="rope down")
    assert failed["result"] == "fail"
    assert failed["segment_status"] == "needs_repair"
    assert failed["held_by_critical_repair"] is False
    segment = boundary_cli.ok("terrain", "segment-show", "SEG-01", "--as-of", "2026-01-06")
    assert segment["status"] == "needs_repair"
    assert segment["last_checked_on"] == "2026-01-05"
    assert segment["next_due_on"] == "2026-01-12"
    passed = check_segment(boundary_cli, "pass", "2026-01-07T09:30")
    assert passed["segment_status"] == "ok"
    segment = boundary_cli.ok("terrain", "segment-show", "SEG-01", "--as-of", "2026-01-08")
    assert segment["status"] == "ok"
    assert segment["next_due_on"] == "2026-01-14"
    history = boundary_cli.ok("terrain", "check-list", "SEG-01")
    assert [(row["result"], row["member_code"]) for row in history] == [
        ("fail", "M-01"),
        ("pass", "M-01"),
    ]
    assert history[0]["condition_notes"] == "rope down"
    assert len(segment["checks"]) == 2


def test_overdue_checks_report_exit_codes(boundary_cli: Cli) -> None:
    seed_segment(boundary_cli, "SEG-02", check_interval_days="30")
    assert answer(boundary_cli, 0, "terrain", "checks-overdue", "--as-of", "2026-01-08") == []
    rows = answer(boundary_cli, 1, "terrain", "checks-overdue", "--as-of", "2026-01-11")
    assert [(row["code"], row["overdue_days"]) for row in rows] == [("SEG-01", 3)]
    listed = answer(
        boundary_cli, 1, "terrain", "segment-list", "--overdue-only", "--as-of", "2026-01-11"
    )
    assert [row["code"] for row in listed] == ["SEG-01"]
    check_segment(boundary_cli, "pass", "2026-01-11T08:00")
    assert answer(boundary_cli, 0, "terrain", "checks-overdue", "--as-of", "2026-01-11") == []


def test_closed_segment_refuses_checks_and_reopens_needing_repair(boundary_cli: Cli) -> None:
    closed = boundary_cli.ok("terrain", "segment-status", "SEG-01", "closed")
    assert closed["status"] == "closed"
    attempt = flags(segment="SEG-01", member="M-01", result="pass", checked_at="2026-01-05T08:00")
    terrain_error(boundary_cli, "segment_closed", "check-record", *attempt)
    # A closed segment is never overdue, however old its due date is.
    assert answer(boundary_cli, 0, "terrain", "checks-overdue", "--as-of", "2026-03-01") == []
    # Manual flips cannot declare a segment ok; only a passing check can.
    terrain_error(boundary_cli, "invalid_state_transition", "segment-status", "SEG-01", "ok")
    reopened = boundary_cli.ok("terrain", "segment-status", "SEG-01", "needs_repair")
    assert reopened["status"] == "needs_repair"
    passed = check_segment(boundary_cli, "pass", "2026-01-06T08:00")
    assert passed["segment_status"] == "ok"


def test_check_refusals_inactive_member_order_and_install(boundary_cli: Cli) -> None:
    boundary_cli.ok(
        "member",
        "add",
        "M-02",
        *flags(name="Away Member", role="patroller", joined_on="2024-11-01", status="leave"),
    )

    def attempt(member: str, at: str) -> tuple[str, ...]:
        return flags(segment="SEG-01", member=member, result="pass", checked_at=at)

    terrain_error(
        boundary_cli, "member_not_active", "check-record", *attempt("M-02", "2026-01-05T08:00")
    )
    terrain_error(
        boundary_cli, "member_not_found", "check-record", *attempt("M-99", "2026-01-05T08:00")
    )
    terrain_error(
        boundary_cli,
        "check_before_install",
        "check-record",
        *attempt("M-01", "2025-12-31T08:00"),
        exit_code=2,
    )
    check_segment(boundary_cli, "pass", "2026-01-05T08:00")
    terrain_error(
        boundary_cli, "check_out_of_order", "check-record", *attempt("M-01", "2026-01-04T08:00")
    )
    terrain_error(
        boundary_cli,
        "date_in_future",
        "check-record",
        *attempt("M-01", "2999-01-05T08:00"),
        exit_code=2,
    )


def test_segment_text_output(boundary_cli: Cli) -> None:
    code, out, _ = boundary_cli.run("terrain", "segment-list", "--as-of", "2026-01-05")
    assert code == 0
    assert "SEG-01" in out
    assert "rope_line" in out


def test_segment_update_pulls_due_date_with_interval(boundary_cli: Cli) -> None:
    check_segment(boundary_cli, "pass", "2026-01-05T08:00")
    updated = boundary_cli.ok(
        "terrain",
        "segment-update",
        "SEG-01",
        "--name",
        "North rope v2",
        "--length-m",
        "460",
        "--check-interval-days",
        "3",
    )
    assert updated["name"] == "North rope v2"
    assert updated["length_m"] == 460
    assert updated["check_interval_days"] == 3
    assert updated["next_due_on"] == "2026-01-08"
    assert updated["checks_total"] == 1
    assert updated["checks_failed"] == 0
    assert updated["last_check_result"] == "pass"
    terrain_error(boundary_cli, "no_changes", "segment-update", "SEG-01", exit_code=2)
    terrain_error(
        boundary_cli, "no_changes", "segment-update", "SEG-01", "--length-m", "460", exit_code=2
    )
    terrain_error(
        boundary_cli, "out_of_range", "segment-update", "SEG-01", "--length-m", "0", exit_code=2
    )


def test_segment_show_history_stats(boundary_cli: Cli) -> None:
    check_segment(boundary_cli, "pass", "2026-01-03T08:00")
    check_segment(boundary_cli, "fail", "2026-01-05T08:00")
    check_segment(boundary_cli, "fail", "2026-01-06T08:00")
    shown = boundary_cli.ok("terrain", "segment-show", "SEG-01", "--as-of", "2026-01-07")
    assert shown["pass_rate_pct"] == 33.3
    assert shown["consecutive_failures"] == 2
    assert shown["checks_failed"] == 2
    assert shown["last_check_result"] == "fail"
