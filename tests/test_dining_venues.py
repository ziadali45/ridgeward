"""Dining venues, menus, items, reservations, and roster shifts."""

from __future__ import annotations

import pytest

from conftest import Cli, flags, seed_member, seed_zone
from dining_support import (
    DAY,
    dining_error,
    dining_ok,
    seed_dining_base,
    seed_item,
    seed_menu,
    seed_reservation,
    seed_venue,
)


@pytest.fixture()
def dining(cli: Cli) -> Cli:
    seed_dining_base(cli)
    return cli


def test_venue_open_is_earned_by_an_available_item(cli: Cli) -> None:
    seed_zone(cli, "BASE-01", kind="building")
    dining_error(
        cli,
        "venue_no_available_items",
        "venue-add",
        "SUMMIT",
        *flags(name="Summit House", kind="restaurant", zone="BASE-01", seats="40", status="open"),
    )
    venue = seed_venue(cli, name="Summit House")
    assert venue["status"] == "closed"
    assert venue["available_items"] == 0
    dining_error(cli, "venue_no_available_items", "venue-update", "SUMMIT", "--status", "open")
    seed_menu(cli)
    seed_item(cli, unavailable=None)
    # An 86'd-only menu still cannot open the venue.
    dining_ok(cli, "item-update", "SOUP", "--unavailable")
    dining_error(cli, "venue_no_available_items", "venue-update", "SUMMIT", "--status", "open")
    dining_ok(cli, "item-update", "SOUP", "--available")
    opened = dining_ok(cli, "venue-update", "SUMMIT", "--status", "open")
    assert opened["status"] == "open"
    assert opened["available_items"] == 1
    # 86-ing the last available item of an open venue is refused.
    dining_error(cli, "venue_last_available_item", "item-update", "SOUP", "--unavailable")
    dining_ok(cli, "venue-update", "SUMMIT", "--status", "closed")
    assert dining_ok(cli, "item-update", "SOUP", "--unavailable")["available"] is False


def test_venue_registration_and_listing(dining: Cli) -> None:
    dining_error(
        dining,
        "duplicate_venue_code",
        "venue-add",
        "SUMMIT",
        *flags(name="Copy", kind="cafe", zone="BASE-01", seats="10"),
    )
    dining_error(
        dining,
        "zone_not_found",
        "venue-add",
        "NOWHERE",
        *flags(name="Nowhere", kind="bar", zone="NOPE-01", seats="10"),
    )
    seed_venue(dining, "BASECAFE", kind="cafe", seats="12", status="seasonal")
    seed_venue(dining, "TRUCK-01", kind="food_truck", seats="6", status="closed")
    restaurants = dining_ok(dining, "venue-list", "--kind", "restaurant")
    assert [row["code"] for row in restaurants] == ["SUMMIT"]
    seasonal = dining_ok(dining, "venue-list", "--status", "seasonal")
    assert [row["code"] for row in seasonal] == ["BASECAFE"]
    shown = dining_ok(dining, "venue-show", "SUMMIT")
    assert shown["menus_count"] == 1
    assert shown["items_count"] == 4
    assert [menu["code"] for menu in shown["menus"]] == ["SUMMIT-DINNER"]
    assert len(shown["items"]) == 4
    dining_error(dining, "venue_not_found", "venue-show", "NOPE-01")


def test_menu_windows_and_item_sets(dining: Cli) -> None:
    dinner = dining_ok(dining, "menu-list", "--venue", "SUMMIT")
    assert dinner[0]["starts_minute"] == 1020
    assert dinner[0]["ends_minute"] == 1320
    assert dinner[0]["window_minutes"] == 300
    assert dinner[0]["cheapest_cents"] == 900
    assert dinner[0]["priciest_cents"] == 4200
    lunch = seed_menu(dining, "SUMMIT-LUNCH", service="lunch")
    assert (lunch["starts_minute"], lunch["ends_minute"]) == (660, 930)
    dining_error(
        dining,
        "invalid_menu_window",
        "menu-add",
        "BAD-WINDOW",
        *flags(venue="SUMMIT", name="Bad", service="bar", starts_minute="900", ends_minute="900"),
        exit_code=2,
    )
    cake = next(
        row for row in dining_ok(dining, "item-list", "--venue", "SUMMIT") if row["code"] == "CAKE"
    )
    # Allergen sets are stored in vocabulary order, not caller order.
    assert cake["allergens"] == ["gluten", "dairy", "egg"]
    assert cake["dietary"] == ["vegetarian"]
    vegan = dining_ok(dining, "item-list", "--dietary", "vegan")
    assert [row["code"] for row in vegan] == ["SALAD"]
    dairy_free = dining_ok(dining, "item-list", "--exclude-allergen", "dairy")
    assert [row["code"] for row in dairy_free] == ["SALAD"]
    dining_error(
        dining,
        "invalid_choice",
        "item-add",
        "MYSTERY",
        *flags(
            menu="SUMMIT-DINNER",
            name="Mystery",
            category="main",
            price_cents="100",
            allergens="dust",
        ),
        exit_code=2,
    )
    dining_error(
        dining,
        "duplicate_choice",
        "item-add",
        "TWICE",
        *flags(
            menu="SUMMIT-DINNER",
            name="Twice",
            category="main",
            price_cents="100",
            allergens="egg,egg",
        ),
        exit_code=2,
    )


def test_item_reprice_and_availability_filters(dining: Cli) -> None:
    dining_ok(dining, "item-update", "SOUP", "--price-cents", "1350")
    dining_ok(dining, "item-update", "CAKE", "--unavailable")
    available = dining_ok(dining, "item-list", "--venue", "SUMMIT", "--available-only")
    assert [row["code"] for row in available] == ["STEAK", "SALAD", "SOUP"]
    soup = next(row for row in available if row["code"] == "SOUP")
    assert soup["price_cents"] == 1350
    dining_error(
        dining,
        "conflicting_flags",
        "item-update",
        "SOUP",
        "--available",
        "--unavailable",
        exit_code=2,
    )
    dining_error(dining, "no_changes", "item-update", "SOUP", "--price-cents", "1350", exit_code=2)


def test_reservation_capacity_is_shared_across_overlaps(dining: Cli) -> None:
    seed_reservation(dining, "RES-BIG", party_size="25")
    seed_reservation(dining, "RES-FIT", guest="Ben Ito", party_size="15")
    # 25 + 15 fills all 40 seats across 19:00-20:30.
    dining_error(
        dining,
        "reservation_capacity_exceeded",
        "reservation-add",
        "RES-OVER",
        *flags(venue="SUMMIT", guest="Cid Fox", party_size="1", starts_at=f"{DAY}T19:30"),
    )
    # A party starting exactly as the others end does not overlap.
    adjacent = seed_reservation(
        dining, "RES-LATE", guest="Dee Ray", party_size="40", starts_at=f"{DAY}T20:30"
    )
    assert adjacent["ends_at"] == f"{DAY}T22:00:00"
    assert adjacent["overlapping_party_size"] == 40
    dining_error(
        dining,
        "party_exceeds_seats",
        "reservation-add",
        "RES-HUGE",
        *flags(venue="SUMMIT", guest="Eli May", party_size="41", starts_at=f"{DAY}T12:00"),
    )
    # Cancelling frees the seats for the same window.
    dining_ok(dining, "reservation-status", "RES-FIT", "cancelled", "--reason", "Flight delayed")
    freed = seed_reservation(
        dining,
        "RES-NEW",
        guest="Cid Fox",
        party_size="15",
        starts_at=f"{DAY}T19:30",
        duration_minutes="60",
    )
    assert freed["overlapping_party_size"] == 40


def test_reservation_statuses_and_no_show_history(dining: Cli) -> None:
    seed_reservation(dining, "RES-01")
    dining_error(
        dining, "reason_required", "reservation-status", "RES-01", "cancelled", exit_code=2
    )
    dining_error(dining, "invalid_state_transition", "reservation-status", "RES-01", "completed")
    seated = dining_ok(dining, "reservation-status", "RES-01", "seated")
    assert seated["status"] == "seated"
    completed = dining_ok(dining, "reservation-status", "RES-01", "completed")
    assert completed["status"] == "completed"
    dining_error(dining, "invalid_state_transition", "reservation-status", "RES-01", "booked")
    seed_reservation(dining, "RES-02", starts_at=f"{DAY}T12:00")
    no_show = dining_ok(dining, "reservation-status", "RES-02", "no_show")
    assert no_show["guest_no_shows"] == 1
    again = seed_reservation(dining, "RES-03", starts_at="2026-01-11T19:00")
    # Ana Rey's no-show follows her name onto the next booking.
    assert again["guest_no_shows"] == 1
    listed = dining_ok(dining, "reservation-list", "--status", "no_show")
    assert [row["code"] for row in listed] == ["RES-02"]


def test_closed_venue_refuses_reservations_seasonal_books(dining: Cli) -> None:
    seed_venue(dining, "BASECAFE", kind="cafe", seats="12", status="seasonal")
    booked = seed_reservation(dining, "RES-CAFE", venue="BASECAFE", party_size="2")
    assert booked["venue_code"] == "BASECAFE"
    seed_venue(dining, "SHUTBAR", kind="bar", seats="20", status="closed")
    dining_error(
        dining,
        "venue_closed",
        "reservation-add",
        "RES-SHUT",
        *flags(venue="SHUTBAR", guest="Ana Rey", party_size="2", starts_at=f"{DAY}T20:00"),
    )


def test_venue_seats_cannot_shrink_below_promised(dining: Cli) -> None:
    seed_reservation(dining, "RES-BIG", party_size="30")
    dining_error(dining, "seats_below_bookings", "venue-update", "SUMMIT", "--seats", "29")
    shrunk = dining_ok(dining, "venue-update", "SUMMIT", "--seats", "30")
    assert shrunk["seats"] == 30


def test_roster_shifts_link_members_without_overlap(dining: Cli) -> None:
    shift = dining_ok(
        dining,
        "roster-add",
        *flags(
            venue="SUMMIT",
            member="M-01",
            role="server",
            starts_at=f"{DAY}T17:00",
            ends_at=f"{DAY}T22:30",
        ),
    )
    assert shift["minutes"] == 330
    assert shift["member_code"] == "M-01"
    seed_venue(dining, "BASECAFE", kind="cafe", seats="12", status="seasonal")
    dining_error(
        dining,
        "roster_overlap",
        "roster-add",
        *flags(
            venue="BASECAFE",
            member="M-01",
            role="barista",
            starts_at=f"{DAY}T22:00",
            ends_at=f"{DAY}T23:00",
        ),
    )
    # Back-to-back at another venue is fine.
    dining_ok(
        dining,
        "roster-add",
        *flags(
            venue="BASECAFE",
            member="M-01",
            role="barista",
            starts_at=f"{DAY}T22:30",
            ends_at=f"{DAY}T23:30",
        ),
    )
    roster = dining_ok(dining, "roster-list", "--member", "M-01", "--from-on", DAY, "--to-on", DAY)
    assert [row["venue_code"] for row in roster] == ["SUMMIT", "BASECAFE"]
    assert [row["minutes"] for row in roster] == [330, 60]
    seed_member(dining, "M-02", certs=())
    dining.ok("member", "update", "M-02", "--status", "leave")
    dining_error(
        dining,
        "member_not_active",
        "roster-add",
        *flags(
            venue="SUMMIT",
            member="M-02",
            role="cook",
            starts_at=f"{DAY}T09:00",
            ends_at=f"{DAY}T12:00",
        ),
    )
    dining_error(
        dining,
        "member_not_found",
        "roster-add",
        *flags(
            venue="SUMMIT",
            member="M-99",
            role="cook",
            starts_at=f"{DAY}T09:00",
            ends_at=f"{DAY}T12:00",
        ),
    )
