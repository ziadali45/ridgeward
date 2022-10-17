"""Tour reports: summary, revenue, occupancy, and guide load."""

from __future__ import annotations

from conftest import Cli
from tour_support import (
    DAY,
    as_dict,
    as_list,
    seed_booking,
    seed_departure,
    seed_snowcat,
    seed_tour_base,
    tour_answer,
    tour_ok,
)


def _busy_day(cli: Cli) -> None:
    """Powder tour full with one unsigned party; cat tour checked in."""
    seed_tour_base(cli)
    seed_snowcat(cli)
    seed_booking(cli, party_size="6")
    seed_booking(cli, "BK-02", guest="Unsigned Party", waiver_signed=False)
    seed_booking(
        cli,
        "BK-CAT",
        departure="DEP-CAT",
        guest="Cat Family",
        party_size="5",
        ability_level="first_time",
        youngest_age="8",
    )
    tour_ok(cli, "departure-status", "DEP-CAT", "confirmed")
    tour_ok(cli, "booking-check-in", "BK-CAT", "--at", f"{DAY}T12:45")
    tour_ok(cli, "equipment-issue", "--booking", "BK-CAT", "--beacon", "2")


def test_summary_exact_day_and_attention(cli: Cli) -> None:
    _busy_day(cli)
    summary = as_dict(tour_answer(cli, 1, "summary", "--as-of", DAY))
    assert summary["products_active"] == 2
    assert summary["departures_on_day"] == 2
    assert summary["capacity_on_day"] == 20
    assert summary["bookings_on_day"] == 3
    assert summary["live_guests_on_day"] == 13
    assert summary["checked_in_guests_on_day"] == 5
    assert summary["unsigned_bookings_on_day"] == 1
    # 142500 + 50000 + 85500 net; discounts 7500 + 4500.
    assert summary["net_revenue_cents_on_day"] == 278000
    assert summary["discount_cents_on_day"] == 12000
    assert summary["refund_cents_on_day"] == 0
    assert summary["occupancy_pct_x10_on_day"] == 650
    assert summary["equipment_outstanding"] == 2
    # One unsigned booking plus two beacons still out.
    assert summary["attention"] == 3
    assert summary["departures_by_status_on_day"]["scheduled"] == 1
    assert summary["departures_by_status_on_day"]["confirmed"] == 1
    assert summary["bookings_by_status_on_day"]["checked_in"] == 1


def test_summary_quiet_day_exits_zero(cli: Cli) -> None:
    seed_tour_base(cli)
    summary = as_dict(tour_answer(cli, 0, "summary", "--as-of", "2026-02-01"))
    assert summary["departures_on_day"] == 0
    assert summary["attention"] == 0
    assert summary["occupancy_pct_x10_on_day"] == 0


def test_revenue_by_product_and_kind(cli: Cli) -> None:
    _busy_day(cli)
    report = as_dict(tour_answer(cli, 0, "revenue", "--by", "product"))
    rows = {row["group"]: row for row in as_list(report["rows"])}
    powder = rows["POWDER"]
    assert (powder["bookings"], powder["guests"]) == (2, 8)
    assert (powder["gross_cents"], powder["discount_cents"]) == (200000, 7500)
    assert (powder["total_cents"], powder["net_cents"]) == (192500, 192500)
    cat = rows["CAT-TOUR"]
    assert (cat["gross_cents"], cat["discount_cents"], cat["net_cents"]) == (
        90000,
        4500,
        85500,
    )
    totals = as_dict(report["totals"])
    assert totals["net_cents"] == 278000
    assert totals["guests"] == 13
    by_kind = as_dict(tour_ok(cli, "revenue", "--by", "kind"))
    kinds = {row["group"]: row["net_cents"] for row in as_list(by_kind["rows"])}
    assert kinds == {"guided_ski": 192500, "snowcat": 85500}


def test_revenue_shows_refunds_and_exits_one(cli: Cli) -> None:
    seed_tour_base(cli)
    seed_booking(cli)
    tour_ok(cli, "booking-cancel", "BK-01", "--reason", "sick", "--at", "2026-01-08T09:00")
    report = as_dict(tour_answer(cli, 1, "revenue", "--by", "day"))
    row = as_list(report["rows"])[0]
    assert row["group"] == DAY
    assert (row["total_cents"], row["fee_cents"], row["refund_cents"]) == (
        50000,
        12500,
        37500,
    )
    assert row["net_cents"] == 12500
    assert report["refunds_total"] == 37500


def test_occupancy_rows_and_attention(cli: Cli) -> None:
    _busy_day(cli)
    report = as_dict(tour_answer(cli, 1, "occupancy", "--from-on", DAY, "--to-on", DAY))
    rows = {row["departure_code"]: row for row in as_list(report["rows"])}
    powder = rows["DEP-01"]
    assert (powder["live_guests"], powder["seats_left"], powder["is_full"]) == (8, 0, True)
    assert powder["occupancy_pct_x10"] == 1000
    assert powder["unsigned_bookings"] == 1
    cat = rows["DEP-CAT"]
    assert (cat["live_guests"], cat["capacity"], cat["occupancy_pct_x10"]) == (5, 12, 417)
    assert report["full_departures"] == 1
    assert report["capacity_total"] == 20
    assert report["live_guests_total"] == 13
    assert report["occupancy_pct_x10"] == 650
    assert report["attention"] == 1


def test_guide_load_and_overload(cli: Cli) -> None:
    _busy_day(cli)
    report = as_dict(tour_answer(cli, 0, "guide-load", "--from-on", DAY, "--to-on", DAY))
    row = as_list(report["rows"])[0]
    assert row["guide_code"] == "M-01"
    assert (row["departures"], row["tour_minutes"], row["guests"]) == (2, 360, 13)
    assert row["overloaded"] is False
    assert report["overloaded"] == 0
    # Three four-hour tours the next day overload the same guide.
    for code, start in (
        ("DEP-A", "2026-01-11T06:00"),
        ("DEP-B", "2026-01-11T10:00"),
        ("DEP-C", "2026-01-11T14:00"),
    ):
        seed_departure(cli, code, starts_at=start)
    loaded = as_dict(
        tour_answer(cli, 1, "guide-load", "--from-on", "2026-01-11", "--to-on", "2026-01-11")
    )
    heavy = as_list(loaded["rows"])[0]
    assert (heavy["departures"], heavy["tour_minutes"], heavy["minutes_over"]) == (
        3,
        720,
        120,
    )
    assert heavy["overloaded"] is True
    assert loaded["overloaded"] == 1
    assert loaded["max_minutes_per_day"] == 600
