"""Boundary segments and checks: lifecycle, due dates, refusals."""

from __future__ import annotations

from conftest import Cli, answer, flags, seed_segment, seed_terrain_base


def _check(cli: Cli, result: str, at: str, **extra: str) -> object:
    values: dict[str, str | bool | None] = {
        "segment": "SEG-01",
        "member": "M-01",
        "result": result,
        "checked_at": at,
    }
    values.update(extra)
    return cli.ok("terrain", "check-record", *flags(**values))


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


def test_segment_create_refusals(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli)
    assert (
        cli.error(
            "terrain",
            "segment-add",
            "SEG-01",
            *flags(zone="T-01", name="Dupe", kind="fence", length_m="10"),
        )
        == "duplicate_segment_code"
    )
    assert (
        cli.error(
            "terrain",
            "segment-add",
            "SEG-09",
            *flags(zone="NOPE", name="Lost", kind="fence", length_m="10"),
            exit_code=1,
        )
        == "zone_not_found"
    )
    assert (
        cli.error(
            "terrain",
            "segment-add",
            "SEG-09",
            *flags(zone="T-01", name="Zero", kind="fence", length_m="0"),
            exit_code=2,
        )
        == "out_of_range"
    )
    assert (
        cli.error(
            "terrain",
            "segment-add",
            "SEG-09",
            *flags(
                zone="T-01",
                name="Future",
                kind="fence",
                length_m="10",
                installed_on="2999-01-01",
            ),
            exit_code=2,
        )
        == "date_in_future"
    )
    assert cli.error("terrain", "segment-show", "SEG-99") == "segment_not_found"


def test_check_fail_then_pass_moves_status_and_due_date(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli)
    failed = _check(cli, "fail", "2026-01-05T08:00", condition_notes="rope down")
    assert failed["result"] == "fail"
    assert failed["segment_status"] == "needs_repair"
    assert failed["held_by_critical_repair"] is False
    segment = cli.ok("terrain", "segment-show", "SEG-01", "--as-of", "2026-01-06")
    assert segment["status"] == "needs_repair"
    assert segment["last_checked_on"] == "2026-01-05"
    assert segment["next_due_on"] == "2026-01-12"
    passed = _check(cli, "pass", "2026-01-07T09:30")
    assert passed["segment_status"] == "ok"
    segment = cli.ok("terrain", "segment-show", "SEG-01", "--as-of", "2026-01-08")
    assert segment["status"] == "ok"
    assert segment["next_due_on"] == "2026-01-14"
    history = cli.ok("terrain", "check-list", "SEG-01")
    assert [(row["result"], row["member_code"]) for row in history] == [
        ("fail", "M-01"),
        ("pass", "M-01"),
    ]
    assert history[0]["condition_notes"] == "rope down"
    assert len(segment["checks"]) == 2


def test_overdue_checks_report_exit_codes(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli)
    seed_segment(cli, "SEG-02", check_interval_days="30")
    assert answer(cli, 0, "terrain", "checks-overdue", "--as-of", "2026-01-08") == []
    rows = answer(cli, 1, "terrain", "checks-overdue", "--as-of", "2026-01-11")
    assert [(row["code"], row["overdue_days"]) for row in rows] == [("SEG-01", 3)]
    listed = answer(cli, 1, "terrain", "segment-list", "--overdue-only", "--as-of", "2026-01-11")
    assert [row["code"] for row in listed] == ["SEG-01"]
    _check(cli, "pass", "2026-01-11T08:00")
    assert answer(cli, 0, "terrain", "checks-overdue", "--as-of", "2026-01-11") == []


def test_closed_segment_refuses_checks_and_reopens_needing_repair(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli)
    closed = cli.ok("terrain", "segment-status", "SEG-01", "closed")
    assert closed["status"] == "closed"
    assert (
        cli.error(
            "terrain",
            "check-record",
            *flags(
                segment="SEG-01",
                member="M-01",
                result="pass",
                checked_at="2026-01-05T08:00",
            ),
        )
        == "segment_closed"
    )
    # A closed segment is never overdue, however old its due date is.
    assert answer(cli, 0, "terrain", "checks-overdue", "--as-of", "2026-03-01") == []
    # Manual flips cannot declare a segment ok; only a passing check can.
    assert cli.error("terrain", "segment-status", "SEG-01", "ok") == "invalid_state_transition"
    reopened = cli.ok("terrain", "segment-status", "SEG-01", "needs_repair")
    assert reopened["status"] == "needs_repair"
    passed = _check(cli, "pass", "2026-01-06T08:00")
    assert passed["segment_status"] == "ok"


def test_check_refusals_inactive_member_order_and_install(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli)
    cli.ok(
        "member",
        "add",
        "M-02",
        *flags(name="Away Member", role="patroller", joined_on="2024-11-01", status="leave"),
    )
    assert (
        cli.error(
            "terrain",
            "check-record",
            *flags(
                segment="SEG-01",
                member="M-02",
                result="pass",
                checked_at="2026-01-05T08:00",
            ),
        )
        == "member_not_active"
    )
    assert (
        cli.error(
            "terrain",
            "check-record",
            *flags(
                segment="SEG-01",
                member="M-99",
                result="pass",
                checked_at="2026-01-05T08:00",
            ),
        )
        == "member_not_found"
    )
    assert (
        cli.error(
            "terrain",
            "check-record",
            *flags(
                segment="SEG-01",
                member="M-01",
                result="pass",
                checked_at="2025-12-31T08:00",
            ),
            exit_code=2,
        )
        == "check_before_install"
    )
    _check(cli, "pass", "2026-01-05T08:00")
    assert (
        cli.error(
            "terrain",
            "check-record",
            *flags(
                segment="SEG-01",
                member="M-01",
                result="fail",
                checked_at="2026-01-04T08:00",
            ),
        )
        == "check_out_of_order"
    )
    assert (
        cli.error(
            "terrain",
            "check-record",
            *flags(
                segment="SEG-01",
                member="M-01",
                result="pass",
                checked_at="2999-01-05T08:00",
            ),
            exit_code=2,
        )
        == "date_in_future"
    )


def test_segment_text_output(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_segment(cli)
    code, out, _ = cli.run("terrain", "segment-list", "--as-of", "2026-01-05")
    assert code == 0
    assert "SEG-01" in out
    assert "rope_line" in out
