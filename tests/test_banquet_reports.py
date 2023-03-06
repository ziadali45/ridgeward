"""Banquet reports: summary, revenue, pipeline exact figures."""

from __future__ import annotations

from banquet_support import (
    DAY,
    as_dict,
    as_list,
    banquet_answer,
    banquet_ok,
    cancel_booking,
    confirm_booking,
    ready_booking,
    seed_booking,
    seed_deposit,
    seed_milestone,
)
from conftest import Cli


def test_summary_quiet_then_attention(banquet_cli: Cli) -> None:
    quiet = as_dict(banquet_ok(banquet_cli, "summary", "--as-of", DAY))
    assert quiet["spaces_open"] == 1
    assert quiet["packages_active"] == 1
    assert quiet["coordinators_active"] == 1
    assert quiet["bookings_on_day"] == 0
    assert quiet["attention"] == 0
    seed_booking(banquet_cli, coordinator=None)
    seed_milestone(banquet_cli, due_on="2026-08-01")
    report = as_dict(banquet_answer(banquet_cli, 1, "summary", "--as-of", "2026-08-15"))
    assert report["enquiries"] == 1
    assert report["enquiries_without_coordinator"] == 1
    assert report["milestones_overdue"] == 1
    assert report["pipeline_cents"] == 1743745
    assert report["attention"] == 2
    on_day = as_dict(banquet_answer(banquet_cli, 1, "summary", "--as-of", DAY))
    assert on_day["bookings_on_day"] == 1
    assert on_day["live_guests_on_day"] == 121
    assert on_day["booked_cents_on_day"] == 1743745


def test_revenue_by_space_and_month_with_refund(banquet_cli: Cli) -> None:
    ready_booking(banquet_cli)
    confirm_booking(banquet_cli)
    seed_booking(
        banquet_cli,
        "BK-02",
        client="Bo Lind",
        starts_at="2026-10-03T16:00",
        ends_at="2026-10-03T23:00",
        guests="80",
    )
    seed_deposit(banquet_cli, booking="BK-02", amount_cents="1237600", kind="final")
    # BK-02 total: 250,000 + 80 x 12,345 = 1,237,600. Cancel far
    # out: 10 percent fee 123,760, refund 1,113,840.
    cancelled = as_dict(cancel_booking(banquet_cli, "BK-02", "2026-01-20T09:00"))
    assert cancelled["cancellation_fee_cents"] == 123760
    assert cancelled["refund_cents"] == 1113840
    report = as_dict(banquet_answer(banquet_cli, 1, "revenue", "--by", "space"))
    rows = as_list(report["rows"])
    assert len(rows) == 1
    row = as_dict(rows[0])
    assert row["group"] == "HALL-01"
    assert row["bookings"] == 2
    assert row["guests"] == 201
    assert row["total_cents"] == 2981345
    assert row["paid_cents"] == 1673536
    assert row["refund_cents"] == 1113840
    assert row["fee_cents"] == 123760
    assert row["net_cents"] == 1867505
    assert report["refunds_total"] == 1113840
    by_month = as_dict(banquet_answer(banquet_cli, 1, "revenue", "--by", "month"))
    months = [as_dict(item)["group"] for item in as_list(by_month["rows"])]
    assert months == ["2026-09", "2026-10"]
    september = as_dict(
        banquet_ok(banquet_cli, "revenue", "--from-on", "2026-09-01", "--to-on", "2026-09-30")
    )
    assert as_dict(september["totals"])["bookings"] == 1
    assert september["refunds_total"] == 0


def test_pipeline_prices_every_gap(banquet_cli: Cli) -> None:
    seed_booking(banquet_cli, coordinator=None)
    seed_milestone(banquet_cli, due_on="2026-08-01")
    report = as_dict(banquet_answer(banquet_cli, 1, "pipeline", "--as-of", "2026-08-15"))
    rows = {as_dict(row)["status"]: as_dict(row) for row in as_list(report["rows"])}
    enquiry = rows["enquiry"]
    assert enquiry["bookings"] == 1
    assert enquiry["guests"] == 121
    assert enquiry["total_cents"] == 1743745
    assert enquiry["paid_cents"] == 0
    assert enquiry["balance_cents"] == 1743745
    assert enquiry["deposit_shortfalls"] == 1
    assert enquiry["without_coordinator"] == 1
    assert enquiry["understaffed"] == 1
    assert enquiry["milestones_overdue"] == 1
    assert rows["confirmed"]["bookings"] == 0
    assert report["attention"] == 4


def test_pipeline_quiet_when_ready(banquet_cli: Cli) -> None:
    ready_booking(banquet_cli)
    confirm_booking(banquet_cli)
    report = as_dict(banquet_ok(banquet_cli, "pipeline", "--as-of", "2026-08-15"))
    assert report["attention"] == 0
    totals = as_dict(report["totals"])
    assert totals["bookings"] == 1
    assert totals["paid_cents"] == 435936
    assert totals["balance_cents"] == 1307809
    windowed = as_dict(
        banquet_ok(banquet_cli, "pipeline", "--from-on", "2026-10-01", "--to-on", "2026-10-31")
    )
    assert as_dict(windowed["totals"])["bookings"] == 0
