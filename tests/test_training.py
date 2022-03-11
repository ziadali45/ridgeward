"""Training, competency eligibility, availability, and payroll."""

from __future__ import annotations

from conftest import Cli, seed_member, seed_zone


def test_training_to_certification_eligibility(cli: Cli) -> None:
    seed_member(cli, "M-01")
    seed_member(cli, "M-02", role="lead", certs=("patrol", "first_aid", "rope_rescue"))
    cli.ok(
        "training",
        "course-add",
        "CRS-01",
        "--title",
        "Rope Rescue Fundamentals",
        "--certification-kind",
        "rope_rescue",
        "--duration-minutes",
        "480",
    )
    cli.ok(
        "training",
        "session-add",
        "SES-01",
        "--course",
        "CRS-01",
        "--starts-at",
        "2026-12-20T08:00:00",
        "--ends-at",
        "2026-12-20T16:00:00",
        "--instructor",
        "M-02",
        "--capacity",
        "1",
    )
    cli.ok("training", "attendance", "SES-01", "M-01", "--status", "attended", "--score", "92")
    # The single place is taken.
    seed_member(cli, "M-03", role="patroller", certs=("patrol",))
    assert cli.error("training", "attendance", "SES-01", "M-03") == "session_full"
    # Scores belong to attended members only.
    assert (
        cli.error(
            "training",
            "attendance",
            "SES-01",
            "M-01",
            "--status",
            "absent",
            "--score",
            "50",
            exit_code=2,
        )
        == "score_without_attendance"
    )
    cli.ok("training", "attendance", "SES-01", "M-01", "--status", "attended", "--score", "92")

    # No eligibility before the sign-off, and no self sign-off.
    assert cli.ok("training", "eligibility", "--as-of", "2026-12-24") == []
    assert (
        cli.error(
            "training",
            "signoff",
            "M-01",
            "--certification-kind",
            "rope_rescue",
            "--assessor",
            "M-01",
            "--result",
            "pass",
            exit_code=2,
        )
        == "self_signoff"
    )
    signoff = cli.ok(
        "training",
        "signoff",
        "M-01",
        "--certification-kind",
        "rope_rescue",
        "--assessor",
        "M-02",
        "--result",
        "pass",
        "--signed-off-on",
        "2026-12-21",
    )
    assert signoff["result"] == "pass"
    eligible = cli.ok(
        "training",
        "eligibility",
        "--certification-kind",
        "rope_rescue",
        "--as-of",
        "2026-12-24",
    )
    assert len(eligible) == 1
    assert eligible[0]["member_code"] == "M-01"
    assert eligible[0]["last_attended_on"] == "2026-12-20"
    assert eligible[0]["last_pass_on"] == "2026-12-21"
    assert eligible[0]["already_certified"] is False


def test_availability_blocks_shift_assignment(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01")
    block = cli.ok(
        "availability",
        "add",
        "M-01",
        "--kind",
        "time_off",
        "--starts-at",
        "2026-12-26T00:00:00",
        "--ends-at",
        "2026-12-28T00:00:00",
        "--reason",
        "family trip",
    )
    assert block["kind"] == "time_off"
    assert (
        cli.error(
            "availability",
            "add",
            "M-01",
            "--kind",
            "unavailable",
            "--starts-at",
            "2026-12-27T00:00:00",
            "--ends-at",
            "2026-12-29T00:00:00",
        )
        == "availability_overlap"
    )
    cli.ok(
        "shift",
        "add",
        "SH-01",
        "--zone",
        "T-01",
        "--starts-at",
        "2026-12-27T08:00:00",
        "--ends-at",
        "2026-12-27T16:00:00",
    )
    assert (
        cli.error("shift", "assign", "SH-01", "M-01", "--role", "patroller") == "member_unavailable"
    )
    removed = cli.ok("availability", "remove", str(block["id"]))
    assert removed["removed"] is True
    assigned = cli.ok("shift", "assign", "SH-01", "M-01", "--role", "patroller")
    assert assigned["status"] == "assigned"


def test_payroll_overtime_arithmetic(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01")
    seed_member(cli, "M-02", role="patroller", certs=("patrol",))
    cli.ok(
        "payroll",
        "rate-set",
        "M-01",
        "--hourly-rate-cents",
        "2000",
        "--effective-from",
        "2026-12-01",
    )
    # Five 9-hour shifts in one ISO week: 45h = 40 regular + 5 overtime.
    for index, day in enumerate((21, 22, 23, 24, 25), start=1):
        code = f"SH-{index:02d}"
        cli.ok(
            "shift",
            "add",
            code,
            "--zone",
            "T-01",
            "--starts-at",
            f"2026-12-{day}T08:00:00",
            "--ends-at",
            f"2026-12-{day}T17:00:00",
        )
        cli.ok("shift", "assign", code, "M-01", "--role", "patroller")
    # M-02 works one shift but has no rate: reported, never silently zero.
    cli.ok(
        "shift",
        "add",
        "SH-06",
        "--zone",
        "T-01",
        "--starts-at",
        "2026-12-26T08:00:00",
        "--ends-at",
        "2026-12-26T16:00:00",
    )
    cli.ok("shift", "assign", "SH-06", "M-02", "--role", "patroller")

    code, rows, _ = cli.json(
        "payroll",
        "report",
        "--from",
        "2026-12-21T00:00:00",
        "--to",
        "2026-12-28T00:00:00",
    )
    assert code == 1  # partial: one member has no rate
    by_member = {row["member_code"]: row for row in rows}
    assert by_member["M-01"]["total_minutes"] == 2700
    assert by_member["M-01"]["regular_minutes"] == 2400
    assert by_member["M-01"]["overtime_minutes"] == 300
    # 40h at $20.00 + 5h at $30.00 = $950.00.
    assert by_member["M-01"]["gross_cents"] == 95000
    assert by_member["M-02"]["hourly_rate_cents"] is None
    assert by_member["M-02"]["gross_cents"] is None
    assert by_member["M-02"]["total_minutes"] == 480
