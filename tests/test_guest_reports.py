"""Guest reports: summary attention, SLA breaches, retention, scores."""

from __future__ import annotations

from conftest import Cli, flags
from guest_support import (
    guest_answer,
    guest_ok,
    seed_access,
    seed_feedback,
    seed_group,
    seed_guest_base,
    seed_lost,
)


def _close_scored(cli: Cli, code: str, score: str, **overrides: str | None) -> None:
    seed_feedback(cli, code, severity="normal", **overrides)
    guest_ok(
        cli,
        "feedback-respond",
        code,
        *flags(response="We called the guest", at="2026-01-10T12:00"),
    )
    guest_ok(
        cli,
        "feedback-close",
        code,
        *flags(at="2026-01-12T09:00", satisfaction_score=score),
    )


def test_summary_counts_and_attention_exit(cli: Cli) -> None:
    seed_guest_base(cli)
    quiet = guest_answer(cli, 0, "summary", "--as-of", "2026-01-10T09:00")
    assert quiet["attention"] == 0
    assert quiet["lost_stored"] == 0
    assert quiet["feedback_open"] == 0
    seed_lost(cli)
    seed_lost(
        cli,
        "LF-02",
        kind="glove",
        description="Single red glove",
        detail="Torn thumb seam",
        storage="Bin 3",
    )
    seed_feedback(cli)
    seed_access(cli)
    seed_group(cli, chaperone_count="3")
    summary = guest_answer(cli, 1, "summary", "--as-of", "2026-02-15T09:00")
    assert summary["lost_stored"] == 2
    assert summary["lost_valuable_stored"] == 1
    assert summary["retention_eligible"] == 1
    assert summary["feedback_open"] == 1
    assert summary["feedback_overdue"] == 1
    assert summary["access_live"] == 1
    assert summary["access_unassigned"] == 1
    assert summary["groups_upcoming"] == 1
    assert summary["groups_upcoming_guests"] == 21
    assert summary["groups_upcoming_total_cents"] == 42000
    assert summary["attention"] == 3


def test_sla_report_breaches_exact_spans(cli: Cli) -> None:
    seed_guest_base(cli)
    seed_feedback(cli)
    seed_feedback(cli, "FB-02", severity="high", category="staff")
    guest_ok(
        cli,
        "feedback-respond",
        "FB-02",
        *flags(response="Called", at="2026-01-10T10:00"),
    )
    seed_feedback(cli, "FB-03", severity="low", category="food")
    rows = guest_answer(cli, 1, "sla-report", "--as-of", "2026-01-14T09:00")
    assert [row["code"] for row in rows] == ["FB-01", "FB-02", "FB-03"]
    critical, high, low = rows
    assert critical["breach"] == "both"
    # Response due 10 Jan 11:00, resolution due 11 Jan 09:00.
    assert critical["response_overdue_minutes"] == 5640
    assert critical["response_overdue_hours"] == 94
    assert critical["resolution_overdue_minutes"] == 4320
    assert critical["resolution_overdue_hours"] == 72
    assert high["breach"] == "resolution"
    assert high["response_overdue_minutes"] == 0
    assert high["resolution_overdue_minutes"] == 1440
    assert high["resolution_overdue_hours"] == 24
    assert low["breach"] == "response"
    assert low["response_overdue_minutes"] == 1440
    assert low["response_overdue_hours"] == 24
    assert low["resolution_overdue_minutes"] == 0
    guest_ok(
        cli,
        "feedback-respond",
        "FB-01",
        *flags(response="Called", at="2026-01-14T10:00"),
    )
    guest_ok(
        cli,
        "feedback-close",
        "FB-01",
        *flags(at="2026-01-14T11:00", satisfaction_score="2"),
    )
    guest_ok(
        cli,
        "feedback-close",
        "FB-02",
        *flags(at="2026-01-14T11:00", satisfaction_score="3"),
    )
    guest_ok(
        cli,
        "feedback-respond",
        "FB-03",
        *flags(response="Called", at="2026-01-14T11:30"),
    )
    clear = guest_answer(cli, 0, "sla-report", "--as-of", "2026-01-14T12:00")
    assert clear == []


def test_retention_report_exact_days_and_claimed_excluded(cli: Cli) -> None:
    seed_guest_base(cli)
    seed_lost(
        cli,
        "LF-02",
        kind="glove",
        description="Single red glove",
        detail="Torn thumb seam",
        storage="Bin 3",
    )
    seed_lost(
        cli,
        "LF-03",
        kind="helmet",
        description="Blue helmet",
        detail="Sticker of a fox",
        storage="Bin 3",
    )
    seed_lost(cli)
    guest_ok(
        cli,
        "lost-claim",
        "LF-03",
        *flags(claimant="Ana Rey", proof="Sticker of a fox", at="2026-01-05T09:00"),
    )
    rows = guest_answer(cli, 1, "retention-report", "--as-of", "2026-02-15")
    assert [row["code"] for row in rows] == ["LF-02"]
    assert rows[0]["retention_until"] == "2026-01-31"
    assert rows[0]["days_past_retention"] == 15
    assert rows[0]["valuable"] is False
    assert rows[0]["zone_code"] == "LODGE-01"
    later = guest_answer(cli, 1, "retention-report", "--as-of", "2026-04-02")
    assert [row["code"] for row in later] == ["LF-02", "LF-01"]
    assert later[1]["days_past_retention"] == 1
    assert later[1]["valuable"] is True
    early = guest_answer(cli, 0, "retention-report", "--as-of", "2026-01-15")
    assert early == []


def test_satisfaction_report_distribution_and_exact_averages(cli: Cli) -> None:
    seed_guest_base(cli)
    _close_scored(cli, "FB-11", "5")
    _close_scored(cli, "FB-12", "4")
    _close_scored(cli, "FB-13", "4", category="food", channel="phone")
    seed_feedback(
        cli,
        "FB-14",
        kind="praise",
        category="staff",
        severity="low",
        summary="Great patrol help",
    )
    guest_ok(cli, "feedback-close", "FB-14", *flags(at="2026-01-10T15:00"))
    report = guest_ok(cli, "satisfaction-report")
    assert report["closed"] == 4
    assert report["scored"] == 3
    assert report["unscored"] == 1
    # (5 + 4 + 4) / 3 = 4.333..., exact hundredths rounded half up.
    assert report["average_score_x100"] == 433
    assert report["distribution"] == {"1": 0, "2": 0, "3": 0, "4": 2, "5": 1}
    by_category = {row["category"]: row for row in report["by_category"]}
    assert by_category["lifts"]["closed"] == 2
    assert by_category["lifts"]["average_score_x100"] == 450
    assert by_category["food"]["average_score_x100"] == 400
    assert by_category["staff"]["scored"] == 0
    assert by_category["staff"]["average_score_x100"] is None
    lifts = guest_ok(cli, "satisfaction-report", "--category", "lifts")
    assert lifts["closed"] == 2
    assert lifts["average_score_x100"] == 450
    window = guest_ok(
        cli, "satisfaction-report", "--from-on", "2026-01-11", "--to-on", "2026-01-12"
    )
    assert window["closed"] == 3
    empty = guest_ok(cli, "satisfaction-report", "--from-on", "2026-02-01")
    assert empty["closed"] == 0
    assert empty["average_score_x100"] is None
