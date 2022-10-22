"""Dashboard, metrics, and briefing surface for the round-10 areas.

Register exports and imports live in test_round10_integration; this
file pins how parking, retail, and tours appear in the shared
operational counts and the morning attention list.
"""

from __future__ import annotations

import pytest

import parking_support
import retail_support
import tour_support
from conftest import Cli, briefing_payload, day_offset, flags, seed_member, seed_zone, seeded_cli

_NEW_COUNTS_TEXT = (
    "lots_open lots_full vehicles_inside parking_incidents_open shops_open "
    "low_stock_products retail_sales_open retail_orders_overdue "
    "tour_departures_today tour_weather_holds_today tour_unsigned_bookings_today"
)
_NEW_COUNTS: tuple[str, ...] = tuple(_NEW_COUNTS_TEXT.split())


def _seed_operational(cli: Cli) -> None:
    """A working hill with exactly one problem of each new kind.

    The two-space Small Lot is full with both cars inside, one
    abandoned car sits open at Lot A, gloves are low by one unit
    at the open Summit Shop with a sale standing at the till and a
    purchase order a day late, and today's Powder Day departures
    hold one unsigned party and one weather hold.
    """
    today = day_offset(0)
    seed_zone(cli, "BASE-01", kind="building")
    seed_member(cli, certs=tour_support.GUIDE_CERTS)
    parking_support.seed_lot(cli, name="Lot A")
    parking_support.seed_lot(
        cli,
        "LOT-S",
        name="Small Lot",
        capacity="2",
        ev_spaces="0",
        accessible_spaces="0",
    )
    parking_support.seed_entry(
        cli, "ENT-S1", lot="LOT-S", plate="AA111", entered_at=f"{today}T08:00"
    )
    parking_support.seed_entry(
        cli, "ENT-S2", lot="LOT-S", plate="BB222", entered_at=f"{today}T08:05"
    )
    parking_support.seed_incident(
        cli, severity="major", occurred_at=f"{today}T07:00"
    )
    retail_support.seed_shop(cli, name="Summit Shop")
    retail_support.seed_product(cli, name="Summit Skis")
    retail_support.seed_gloves(cli)
    cli.ok("retail", "shop-update", "SUMMIT-SHOP", "--status", "open")
    retail_support.seed_sale(cli, opened_at=f"{today}T10:00")
    retail_support.leaf_ok(cli, "supplier-add", "SUP-01", name="Alpine Supply", lead_days="5")
    retail_support.leaf_ok(
        cli,
        "po-add",
        "PO-01",
        supplier="SUP-01",
        shop="SUMMIT-SHOP",
        expected_on=day_offset(-1),
    )
    retail_support.leaf_ok(
        cli,
        "po-line-add",
        order="PO-01",
        product="GLOVE-01",
        quantity="10",
        unit_cost_cents="1500",
    )
    tour_support.seed_product(cli, name="Powder Day")
    tour_support.seed_departure(cli, starts_at=f"{today}T09:00")
    tour_support.seed_booking(
        cli, guest="Bo Lind", party_size="3", waiver_signed=False
    )
    tour_support.seed_departure(cli, "DEP-02", starts_at=f"{today}T13:00")
    tour_support.seed_booking(cli, "BK-02", departure="DEP-02", party_size="2")
    cli.ok("tour", "departure-status", "DEP-02", "weather_hold", "--reason", "wind 90 km/h")


@pytest.fixture()
def hill(cli: Cli) -> Cli:
    """The round-10 operational hill every count/briefing test starts from."""
    return seeded_cli(cli, _seed_operational)


def test_dashboard_counts_parking_retail_tour(hill: Cli) -> None:
    board = hill.ok("dashboard")
    expected = {
        "lots_open": 2,
        "lots_full": 1,
        "vehicles_inside": 2,
        "parking_incidents_open": 1,
        "shops_open": 1,
        "low_stock_products": 1,
        "retail_sales_open": 1,
        "retail_orders_overdue": 1,
        "tour_departures_today": 2,
        "tour_weather_holds_today": 1,
        "tour_unsigned_bookings_today": 1,
    }
    assert {key: board[key] for key in expected} == expected


def test_metrics_gauges_parking_retail_tour(hill: Cli) -> None:
    gauges = hill.ok("metrics")["gauges"]
    assert gauges["parking_incidents_open"] == 1
    assert gauges["low_stock_products"] == 1
    assert gauges["tour_weather_holds_today"] == 1
    code, out, err = hill.run("metrics", "--format", "prometheus")
    assert code == 0, err
    assert "ridgeward_parking_incidents_open 1" in out
    assert "ridgeward_low_stock_products 1" in out
    assert "ridgeward_tour_weather_holds_today 1" in out
    assert "# TYPE ridgeward_low_stock_products gauge" in out


def test_briefing_attention_exact(hill: Cli) -> None:
    today = day_offset(0)
    payload = briefing_payload(hill, 1)
    assert payload["quiet"] is False
    assert payload["attention"] == [
        {
            "area": "parking",
            "item": "LOT-S",
            "detail": "Small Lot is full at 2 of 2 spaces in zone BASE-01",
        },
        {
            "area": "parking",
            "item": "INC-P1",
            "detail": f"abandoned (major) at LOT-A since {today}T07:00:00: Car left overnight",
        },
        {
            "area": "retail",
            "item": "GLOVE-01",
            "detail": (
                "Summit Gloves at SUMMIT-SHOP holds 5 units, "
                "1 short of its reorder point 5"
            ),
        },
        {
            "area": "retail",
            "item": "PO-01",
            "detail": (
                f"purchase order for SUMMIT-SHOP from SUP-01 "
                f"expected {day_offset(-1)} with 10 units outstanding"
            ),
        },
        {
            "area": "tour",
            "item": "DEP-02",
            "detail": (
                f"Powder Day departing {today}T13:00:00 is on "
                "weather hold with 2 guests booked"
            ),
        },
        {
            "area": "tour",
            "item": "BK-01",
            "detail": "Bo Lind party of 3 on DEP-01 has no signed waiver",
        },
    ]
    assert payload["attention_count"] == 6
    header = payload["header"]
    for key in _NEW_COUNTS:
        if key in ("lots_open", "retail_sales_open"):
            continue  # dashboard-only counts stay off the header
        assert key in header, key
    assert header["lots_full"] == 1
    assert header["vehicles_inside"] == 2
    assert header["shops_open"] == 1
    assert header["tour_departures_today"] == 2
    board = hill.ok("dashboard")
    assert all(board[key] == value for key, value in header.items())


def test_round10_counts_start_at_zero_and_briefing_is_quiet(cli: Cli) -> None:
    board = cli.ok("dashboard")
    assert {key: board[key] for key in _NEW_COUNTS} == dict.fromkeys(_NEW_COUNTS, 0)
    gauges = cli.ok("metrics")["gauges"]
    assert gauges["parking_incidents_open"] == 0
    assert gauges["low_stock_products"] == 0
    assert gauges["tour_weather_holds_today"] == 0
    payload = briefing_payload(cli, 0)
    assert payload["quiet"] is True
    assert payload["attention"] == []
    assert payload["header"]["lots_full"] == 0
    assert payload["header"]["tour_unsigned_bookings_today"] == 0


def test_dashboard_counts_exclude_settled_work(hill: Cli) -> None:
    """Exited, resolved, restocked, received, and signed clear counts."""
    today = day_offset(0)
    # One car leaves the Small Lot: no longer full, one still inside.
    parking_support.exit_at(hill, "ENT-S1", f"{today}T12:00")
    board = hill.ok("dashboard")
    assert board["lots_full"] == 0
    assert board["vehicles_inside"] == 1
    # Resolving the incident clears the parking gauge.
    hill.ok(
        "parking",
        "incident-resolve",
        "INC-P1",
        *flags(outcome="resolved", resolution="Owner moved it", resolved_at=f"{today}T12:30"),
    )
    assert hill.ok("dashboard")["parking_incidents_open"] == 0
    assert hill.ok("metrics")["gauges"]["parking_incidents_open"] == 0
    # Receiving the whole order restocks gloves past the point and
    # clears both the low-stock and overdue counts together.
    hill.ok(
        "retail",
        "po-receive",
        "PO-01",
        *flags(product="GLOVE-01", quantity="10", at=f"{today}T13:00"),
    )
    board = hill.ok("dashboard")
    assert board["retail_orders_overdue"] == 0
    assert board["low_stock_products"] == 0
    # Signing the waiver clears the unsigned count; the hold stands.
    hill.ok("tour", "booking-waiver", "BK-01", "--at", f"{today}T08:30")
    board = hill.ok("dashboard")
    assert board["tour_unsigned_bookings_today"] == 0
    assert board["tour_weather_holds_today"] == 1
    payload = briefing_payload(hill, 1)
    items = [(row["area"], row["item"]) for row in payload["attention"]]
    assert items == [("tour", "DEP-02")]


def test_briefing_for_a_past_date_judges_that_day(hill: Cli) -> None:
    """Yesterday's briefing sees the late order, not today's tours."""
    payload = briefing_payload(hill, 1, "--on-date", day_offset(-1))
    items = [(row["area"], row["item"]) for row in payload["attention"]]
    # The order was expected yesterday, so it was not yet overdue
    # that morning; today's departures and incident are absent,
    # while the full lot and low gloves are standing states.
    assert ("retail", "PO-01") not in items
    assert ("tour", "DEP-02") not in items
    assert ("tour", "BK-01") not in items
    assert ("parking", "LOT-S") in items
    assert ("retail", "GLOVE-01") in items
    # Two days back the order is still ahead of its expected date.
    earlier = briefing_payload(hill, 1, "--on-date", day_offset(-2))
    earlier_items = [(row["area"], row["item"]) for row in earlier["attention"]]
    assert ("retail", "PO-01") not in earlier_items
    # Tomorrow it is a day late and named.
    tomorrow = briefing_payload(hill, 1, "--on-date", day_offset(1))
    tomorrow_items = [(row["area"], row["item"]) for row in tomorrow["attention"]]
    assert ("retail", "PO-01") in tomorrow_items
    assert ("tour", "DEP-02") not in tomorrow_items
