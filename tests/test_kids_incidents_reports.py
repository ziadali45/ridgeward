"""Kids incidents and reports: notification, summary, ratio, revenue."""

from __future__ import annotations

from conftest import Cli
from kids_support import (
    DAY,
    as_dict,
    as_list,
    check_in,
    kids_answer,
    kids_error,
    kids_ok,
    open_room,
    seed_enrolment,
    seed_incident,
)


def _busy_day(cli: Cli) -> None:
    """Three siblings enrolled, two in, one late out, one illness."""
    seed_enrolment(cli, "ENR-01")
    seed_enrolment(cli, "ENR-02", child="Leo Rey")
    seed_enrolment(cli, "ENR-03", child="Ivy Rey")
    open_room(cli)
    check_in(cli, "ENR-01")
    check_in(cli, "ENR-02")
    kids_ok(cli, "check-out", "ENR-01", pickup="Ana Rey", at=f"{DAY}T17:16")
    seed_incident(cli)


def test_incident_notification_lifecycle(kids_cli: Cli) -> None:
    seed_enrolment(kids_cli)
    incident = as_dict(seed_incident(kids_cli))
    assert incident["parent_notified"] is False
    assert incident["kind"] == "illness"
    # Unnotified entries make the list answer negative.
    rows = as_list(kids_answer(kids_cli, 1, "incident-list", unnotified_only=True))
    assert [row["code"] for row in rows] == ["KINC-01"]
    notified = as_dict(kids_ok(kids_cli, "incident-notify", "KINC-01", at=f"{DAY}T12:30"))
    assert notified["parent_notified"] is True
    assert notified["notified_at"] == f"{DAY}T12:30:00"
    kids_error(kids_cli, "parent_already_notified", "incident-notify", "KINC-01", at=f"{DAY}T13:00")
    rows = as_list(kids_ok(kids_cli, "incident-list"))
    assert len(rows) == 1
    # An incident cannot attach to a different session day.
    kids_error(
        kids_cli,
        "session_date_mismatch",
        "incident-add",
        "KINC-02",
        enrolment="ENR-01",
        kind="injury",
        severity="serious",
        description="Fall",
        occurred_at="2026-01-11T10:00",
    )


def test_summary_exact_day_and_attention(kids_cli: Cli) -> None:
    _busy_day(kids_cli)
    summary = as_dict(kids_answer(kids_cli, 1, "summary", as_of=DAY))
    assert summary["rooms_open"] == 1
    assert summary["enrolments_on_day"] == 3
    assert summary["enrolled_on_day"] == 3
    assert summary["present_on_day"] == 1
    assert summary["checked_out_on_day"] == 1
    assert summary["not_arrived_on_day"] == 1
    assert summary["carers_present_on_day"] == 1
    assert summary["leads_present_on_day"] == 1
    assert summary["open_rooms_without_lead"] == 0
    # 10,000 + 9,000 + 8,500 after sibling discounts.
    assert summary["gross_cents_on_day"] == 30000
    assert summary["discount_cents_on_day"] == 2500
    assert summary["net_revenue_cents_on_day"] == 27500
    assert summary["late_fee_cents_on_day"] == 1000
    assert summary["incidents_on_day"] == 1
    assert summary["unnotified_incidents_on_day"] == 1
    assert summary["arrival_pct_x10_on_day"] == 667
    assert summary["attention"] == 1
    assert summary["enrolments_by_status_on_day"]["enrolled"] == 3
    kids_ok(kids_cli, "incident-notify", "KINC-01", at=f"{DAY}T12:30")
    quiet = as_dict(kids_answer(kids_cli, 0, "summary", as_of=DAY))
    assert quiet["attention"] == 0


def test_attendance_report_exact(kids_cli: Cli) -> None:
    _busy_day(kids_cli)
    report = as_dict(kids_answer(kids_cli, 1, "attendance-report", from_on=DAY, to_on=DAY))
    row = as_list(report["rows"])[0]
    assert row["day"] == DAY
    assert (row["enrolments"], row["checked_in"], row["present"]) == (3, 2, 1)
    assert (row["checked_out"], row["absent"]) == (1, 1)
    assert row["minutes_present"] == 491
    assert row["mean_minutes_present"] == 491
    assert (row["late_pickups"], row["late_minutes"], row["late_blocks"]) == (1, 16, 2)
    assert row["late_fee_cents"] == 1000
    # One late pickup plus one child still present.
    assert report["attention"] == 2
    totals = as_dict(report["totals"])
    assert totals["late_fee_cents"] == 1000


def test_ratio_report_cover_and_breach(kids_cli: Cli) -> None:
    _busy_day(kids_cli)
    report = as_dict(kids_answer(kids_cli, 0, "ratio-report", as_of=DAY))
    row = as_list(report["rows"])[0]
    assert row["room_code"] == "CUBS"
    assert (row["enrolled"], row["present"], row["capacity"]) == (3, 1, 16)
    assert (row["carers_present"], row["leads_present"]) == (1, 1)
    assert (row["required_for_present"], row["required_for_enrolled"]) == (1, 1)
    assert row["seats_left"] == 13
    assert row["breach"] is False
    assert report["breaches"] == 0
    # The room is still open the next day with nobody signed in.
    breached = as_dict(kids_answer(kids_cli, 1, "ratio-report", as_of="2026-01-11"))
    assert breached["breaches"] == 1
    assert as_list(breached["rows"])[0]["breach"] is True


def test_revenue_exact_and_refunds_exit_one(kids_cli: Cli) -> None:
    _busy_day(kids_cli)
    report = as_dict(kids_answer(kids_cli, 0, "revenue", by="programme"))
    row = as_list(report["rows"])[0]
    assert row["group"] == "FULL"
    assert row["enrolments"] == 3
    assert (row["gross_cents"], row["discount_cents"], row["total_cents"]) == (
        30000,
        2500,
        27500,
    )
    assert row["late_fee_cents"] == 1000
    assert row["net_cents"] == 28500
    by_kind = as_dict(kids_ok(kids_cli, "revenue", by="kind"))
    assert as_list(by_kind["rows"])[0]["group"] == "full_day"
    # Cancelling the absent sibling on the day refunds half of 8,500.
    kids_ok(kids_cli, "enrolment-cancel", "ENR-03", reason="sick", at=f"{DAY}T08:00")
    refunded = as_dict(kids_answer(kids_cli, 1, "revenue", by="day"))
    day_row = as_list(refunded["rows"])[0]
    assert day_row["group"] == DAY
    assert (day_row["fee_cents"], day_row["refund_cents"]) == (4250, 4250)
    assert day_row["net_cents"] == 24250
    assert refunded["refunds_total"] == 4250
