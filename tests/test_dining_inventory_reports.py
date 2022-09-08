"""Dining inventory, waste, and the summary/revenue/waste reports."""

from __future__ import annotations

import pytest

from conftest import Cli, flags
from dining_support import (
    DAY,
    dining_answer,
    dining_error,
    dining_ok,
    seed_dining_base,
    seed_ingredient,
    seed_reservation,
    seed_tab,
)


@pytest.fixture()
def dining(cli: Cli) -> Cli:
    seed_dining_base(cli)
    return cli


def test_ingredient_par_levels_and_low_stock(dining: Cli) -> None:
    flour = seed_ingredient(dining)
    assert flour["low_stock"] is False
    assert flour["shortfall_units"] == 0
    assert flour["stock_value_cents"] == 10000
    assert flour["par_value_cents"] == 4000
    milk = seed_ingredient(
        dining,
        "MILK",
        name="Milk",
        unit="millilitre",
        stock_units="800",
        par_units="2000",
        cost_cents_per_unit="1",
    )
    assert milk["low_stock"] is True
    assert milk["shortfall_units"] == 1200
    assert milk["shortfall_value_cents"] == 1200
    low = dining_answer(dining, 1, "ingredient-list", "--low-only")
    assert [row["code"] for row in low] == ["MILK"]
    dining_error(
        dining,
        "duplicate_ingredient_code",
        "ingredient-add",
        "FLOUR",
        *flags(venue="SUMMIT", name="Copy", unit="gram"),
    )


def test_stock_movements_signs_and_floor(dining: Cli) -> None:
    seed_ingredient(dining)
    received = dining_ok(
        dining,
        "stock-adjust",
        *flags(ingredient="FLOUR", delta_units="1000", kind="receive", at=f"{DAY}T08:00"),
    )
    assert received["stock_after"] == 6000
    assert received["cost_cents"] == 2000
    used = dining_ok(
        dining,
        "stock-adjust",
        *flags(ingredient="FLOUR", delta_units="-4500", kind="use", at=f"{DAY}T12:00"),
    )
    assert used["stock_after"] == 1500
    assert used["low_stock"] is True
    assert used["shortfall_units"] == 500
    dining_error(
        dining,
        "insufficient_stock",
        "stock-adjust",
        *flags(ingredient="FLOUR", delta_units="-1501", kind="use"),
    )
    dining_error(
        dining,
        "movement_sign_mismatch",
        "stock-adjust",
        *flags(ingredient="FLOUR", delta_units="-10", kind="receive"),
    )
    dining_error(
        dining,
        "movement_sign_mismatch",
        "stock-adjust",
        *flags(ingredient="FLOUR", delta_units="10", kind="use"),
    )
    dining_error(
        dining,
        "no_changes",
        "stock-adjust",
        *flags(ingredient="FLOUR", delta_units="0", kind="count_correction"),
    )
    counted = dining_ok(
        dining,
        "stock-adjust",
        *flags(
            ingredient="FLOUR",
            delta_units="-100",
            kind="count_correction",
            reason="Weekly count",
            at=f"{DAY}T23:00",
        ),
    )
    assert counted["stock_after"] == 1400
    listed = dining_ok(dining, "ingredient-list", "--venue", "SUMMIT")
    assert listed[0]["movements_count"] == 3
    assert listed[0]["stock_units"] == 1400


def test_waste_log_costs_and_reasons(dining: Cli) -> None:
    seed_ingredient(dining)
    dining_error(
        dining,
        "reason_required",
        "waste-add",
        *flags(ingredient="FLOUR", units="100", kind="spoilage"),
        exit_code=2,
    )
    spoiled = dining_ok(
        dining,
        "waste-add",
        *flags(
            ingredient="FLOUR",
            units="250",
            kind="spoilage",
            reason="Damp store room",
            at=f"{DAY}T09:00",
        ),
    )
    assert spoiled["delta_units"] == -250
    assert spoiled["stock_after"] == 4750
    assert spoiled["cost_cents"] == 500
    dining_ok(
        dining,
        "waste-add",
        *flags(
            ingredient="FLOUR",
            units="50",
            kind="breakage",
            reason="Torn sack",
            at=f"{DAY}T10:00",
        ),
    )
    dining_error(
        dining,
        "insufficient_stock",
        "waste-add",
        *flags(ingredient="FLOUR", units="99999", kind="expired", reason="Old stock"),
    )
    listed = dining_ok(dining, "ingredient-list", "--venue", "SUMMIT")
    assert listed[0]["wasted_units_total"] == 300
    assert listed[0]["wasted_cents_total"] == 600
    report = dining_answer(dining, 1, "waste-report", "--from-on", DAY, "--to-on", DAY)
    assert report["events_total"] == 2
    assert report["units_total"] == 300
    assert report["waste_cents_total"] == 600
    assert report["waste_cents_by_kind"] == {
        "waste": 0,
        "spoilage": 500,
        "breakage": 100,
        "expired": 0,
    }
    quiet = dining_answer(
        dining, 0, "waste-report", "--from-on", "2026-02-01", "--to-on", "2026-02-02"
    )
    assert quiet["waste_cents_total"] == 0
    assert quiet["rows"] == []


def _paid_tab(cli: Cli, code: str, covers: str, items: tuple[tuple[str, str], ...]) -> None:
    seed_tab(cli, code, covers=covers)
    for item, quantity in items:
        dining_ok(cli, "tab-item-add", *flags(tab=code, item=item, quantity=quantity))
    shown = dining_ok(cli, "tab-show", code)
    dining_ok(
        cli,
        "tab-pay",
        code,
        *flags(amount_cents=str(shown["total_cents"]), paid_at=f"{DAY}T21:00"),
    )


def test_summary_counts_the_day_exactly(dining: Cli) -> None:
    seed_reservation(dining, "RES-01", party_size="4")
    seed_reservation(dining, "RES-02", guest="Ben Ito", party_size="2", starts_at=f"{DAY}T12:00")
    dining_ok(dining, "reservation-status", "RES-02", "no_show")
    _paid_tab(dining, "TAB-01", "4", (("SOUP", "2"), ("STEAK", "1")))
    seed_ingredient(
        dining,
        "MILK",
        name="Milk",
        unit="millilitre",
        stock_units="100",
        par_units="2000",
        cost_cents_per_unit="1",
    )
    dining_ok(
        dining,
        "roster-add",
        *flags(
            venue="SUMMIT",
            member="M-01",
            role="server",
            starts_at=f"{DAY}T17:00",
            ends_at=f"{DAY}T22:00",
        ),
    )
    summary = dining_answer(dining, 1, "summary", "--as-of", DAY)
    assert summary["venues_open"] == 1
    assert summary["open_seats"] == 40
    assert summary["items_available"] == 4
    assert summary["reservations_on_day"] == 2
    assert summary["reserved_covers_on_day"] == 4
    assert summary["no_shows_on_day"] == 1
    assert summary["reservations_by_status_on_day"] == {
        "booked": 1,
        "seated": 0,
        "completed": 0,
        "cancelled": 0,
        "no_show": 1,
    }
    # Tab: subtotal 6600, tax 6600*875/10000 = 577.5 -> 578, total 7178.
    assert summary["tabs_paid_on_day"] == 1
    assert summary["covers_on_day"] == 4
    assert summary["subtotal_cents_on_day"] == 6600
    assert summary["tax_cents_on_day"] == 578
    assert summary["total_cents_on_day"] == 7178
    assert summary["revenue_per_cover_cents_on_day"] == 1795
    assert summary["low_stock_items"] == 1
    assert summary["low_stock_shortfall_units"] == 1900
    assert summary["roster_shifts_on_day"] == 1
    # Attention is low stock plus no-shows: the summary exits 1.
    assert summary["attention"] == 2
    dining_ok(
        dining,
        "stock-adjust",
        *flags(ingredient="MILK", delta_units="1900", kind="receive", at=f"{DAY}T23:30"),
    )
    quiet = dining_answer(dining, 0, "summary", "--as-of", "2026-01-11")
    assert quiet["attention"] == 0
    assert quiet["tabs_paid_on_day"] == 0


def test_revenue_by_venue_and_day_with_covers_and_waste(dining: Cli) -> None:
    _paid_tab(dining, "TAB-01", "4", (("SOUP", "2"), ("STEAK", "1")))
    _paid_tab(dining, "TAB-02", "2", (("SALAD", "2"), ("CAKE", "2")))
    seed_ingredient(dining)
    dining_ok(
        dining,
        "waste-add",
        *flags(
            ingredient="FLOUR",
            units="100",
            kind="waste",
            reason="Prep trim",
            at=f"{DAY}T09:00",
        ),
    )
    by_venue = dining_ok(dining, "revenue", "--by", "venue", "--from-on", DAY, "--to-on", DAY)
    assert by_venue["by"] == "venue"
    row = by_venue["rows"][0]
    assert row["group"] == "SUMMIT"
    assert row["tabs"] == 2
    assert row["covers"] == 6
    # TAB-01 total 7178 (above); TAB-02 subtotal 4800, tax 420, total 5220.
    assert row["subtotal_cents"] == 11400
    assert row["tax_cents"] == 998
    assert row["total_cents"] == 12398
    assert row["paid_cents"] == 12398
    assert row["change_cents"] == 0
    assert row["waste_cents"] == 200
    assert row["revenue_per_cover_cents"] == 2066
    assert by_venue["totals"]["total_cents"] == 12398
    by_day = dining_ok(dining, "revenue", "--by", "day", "--from-on", DAY, "--to-on", DAY)
    assert [entry["group"] for entry in by_day["rows"]] == [DAY]
    assert by_day["rows"][0]["covers"] == 6
    empty = dining_ok(dining, "revenue", "--from-on", "2026-03-01", "--to-on", "2026-03-02")
    assert empty["rows"] == []
    assert empty["totals"]["total_cents"] == 0
