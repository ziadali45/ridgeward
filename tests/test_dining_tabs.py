"""Dining tabs: ordering, exact money, comps, voids, splits, payment."""

from __future__ import annotations

import pytest

from conftest import Cli, flags
from dining_support import (
    DAY,
    dining_error,
    dining_ok,
    seed_dining_base,
    seed_item,
    seed_menu,
    seed_reservation,
    seed_tab,
    seed_venue,
)


@pytest.fixture()
def dining(cli: Cli) -> Cli:
    seed_dining_base(cli)
    return cli


def _order(cli: Cli, tab: str, item: str, quantity: str = "1") -> object:
    return dining_ok(cli, "tab-item-add", *flags(tab=tab, item=item, quantity=quantity))


def test_tab_opens_only_at_open_venue_within_seats(dining: Cli) -> None:
    seed_venue(dining, "BASECAFE", kind="cafe", seats="12", status="seasonal")
    dining_error(
        dining,
        "venue_not_open",
        "tab-open",
        "TAB-CAFE",
        *flags(venue="BASECAFE", guest="Ana Rey", covers="2"),
    )
    dining_error(
        dining,
        "covers_exceed_seats",
        "tab-open",
        "TAB-HUGE",
        *flags(venue="SUMMIT", guest="Ana Rey", covers="41"),
    )
    tab = seed_tab(dining)
    assert tab["status"] == "open"
    assert tab["tax_bps"] == 875
    assert tab["total_cents"] == 0
    assert tab["balance_cents"] == 0
    dining_error(dining, "tab_empty", "tab-pay", "TAB-01", "--amount-cents", "100")


def test_tab_against_reservation_seats_the_party(dining: Cli) -> None:
    seed_reservation(dining, "RES-01", party_size="4")
    tab = seed_tab(dining, reservation="RES-01")
    assert tab["reservation_code"] == "RES-01"
    listed = dining_ok(dining, "reservation-list", "--venue", "SUMMIT")
    assert listed[0]["status"] == "seated"
    assert listed[0]["tabs_opened"] == 1
    seed_venue(dining, "BASECAFE", kind="cafe", seats="12", status="seasonal")
    seed_reservation(dining, "RES-CAFE", venue="BASECAFE", party_size="2")
    dining_error(
        dining,
        "reservation_wrong_venue",
        "tab-open",
        "TAB-WRONG",
        *flags(venue="SUMMIT", guest="Ana Rey", covers="2", reservation="RES-CAFE"),
    )
    dining_ok(dining, "reservation-status", "RES-CAFE", "cancelled", "--reason", "Changed plans")
    dining_error(
        dining,
        "reservation_wrong_venue",
        "tab-open",
        "TAB-WRONG2",
        *flags(venue="SUMMIT", guest="Ana Rey", covers="2", reservation="RES-CAFE"),
    )


def test_ordering_merges_lines_and_snapshots_prices(dining: Cli) -> None:
    seed_tab(dining)
    line = _order(dining, "TAB-01", "SOUP", "2")
    assert line["quantity"] == 2
    assert line["line_total_cents"] == 2400
    merged = _order(dining, "TAB-01", "SOUP")
    assert merged["quantity"] == 3
    assert merged["line_total_cents"] == 3600
    assert merged["tab_subtotal_cents"] == 3600
    # Repricing starts a second line; the first keeps its price.
    dining_ok(dining, "item-update", "SOUP", "--price-cents", "1500")
    repriced = _order(dining, "TAB-01", "SOUP")
    assert repriced["unit_price_cents"] == 1500
    shown = dining_ok(dining, "tab-show", "TAB-01")
    assert [(row["quantity"], row["unit_price_cents"]) for row in shown["lines"]] == [
        (3, 1200),
        (1, 1500),
    ]
    assert shown["subtotal_cents"] == 5100
    assert shown["item_quantity"] == 4
    dining_ok(dining, "item-update", "CAKE", "--unavailable")
    dining_error(dining, "item_unavailable", "tab-item-add", *flags(tab="TAB-01", item="CAKE"))
    seed_venue(dining, "BASECAFE", kind="cafe", seats="12", status="seasonal")
    seed_menu(dining, "CAFE-MENU", venue="BASECAFE", service="all_day")
    seed_item(dining, "ESPRESSO", menu="CAFE-MENU", category="drink", price_cents="450")
    dining_error(dining, "item_wrong_venue", "tab-item-add", *flags(tab="TAB-01", item="ESPRESSO"))


def test_exact_money_comp_tax_tip_split_and_change(dining: Cli) -> None:
    seed_tab(dining)
    _order(dining, "TAB-01", "SOUP", "2")
    _order(dining, "TAB-01", "STEAK")
    # Subtotal 2400 + 4200 = 6600; comp 600 leaves taxable 6000;
    # tax at 875 bps is exactly 525; tip 900; total 7425.
    comped = dining_ok(
        dining,
        "tab-adjust",
        "TAB-01",
        *flags(kind="comp", amount_cents="600", reason="Cold soup", at=f"{DAY}T20:00"),
    )
    assert comped["subtotal_cents"] == 6600
    assert comped["comp_cents"] == 600
    assert comped["taxable_cents"] == 6000
    assert comped["tax_cents"] == 525
    tipped = dining_ok(
        dining, "tab-adjust", "TAB-01", *flags(kind="tip", amount_cents="900", at=f"{DAY}T20:05")
    )
    assert tipped["tip_cents"] == 900
    assert tipped["total_cents"] == 7425
    assert tipped["per_cover_cents"] == 1856
    split = dining_ok(dining, "tab-split", "TAB-01", "--ways", "4")
    assert split["shares_cents"] == [1857, 1856, 1856, 1856]
    assert split["shares_total_cents"] == 7425
    partial = dining_ok(
        dining,
        "tab-pay",
        "TAB-01",
        *flags(amount_cents="7000", method="card", paid_at=f"{DAY}T20:10"),
    )
    assert partial["status"] == "open"
    assert partial["paid_cents"] == 7000
    assert partial["balance_cents"] == 425
    assert partial["change_cents"] == 0
    settled = dining_ok(
        dining,
        "tab-pay",
        "TAB-01",
        *flags(amount_cents="500", method="cash", paid_at=f"{DAY}T20:12"),
    )
    assert settled["status"] == "paid"
    assert settled["paid_cents"] == 7500
    assert settled["balance_cents"] == 0
    assert settled["change_cents"] == 75
    assert settled["closed_at"] == f"{DAY}T20:12:00"
    dining_error(dining, "tab_not_open", "tab-pay", "TAB-01", "--amount-cents", "1")
    dining_error(dining, "tab_not_open", "tab-item-add", *flags(tab="TAB-01", item="CAKE"))
    shown = dining_ok(dining, "tab-show", "TAB-01")
    assert [row["kind"] for row in shown["adjustments"]] == ["comp", "tip"]
    assert [row["amount_cents"] for row in shown["payments"]] == [7000, 500]


def test_tax_rounds_half_up_per_tab(dining: Cli) -> None:
    seed_item(dining, "SPECIAL", category="main", price_cents="3333")
    seed_tab(dining, "TAB-TAX", covers="2")
    _order(dining, "TAB-TAX", "SPECIAL")
    shown = dining_ok(dining, "tab-show", "TAB-TAX")
    # 3333 * 875 / 10000 = 291.6375, charged as 292 whole cents.
    assert shown["tax_cents"] == 292
    assert shown["total_cents"] == 3625
    split = dining_ok(dining, "tab-split", "TAB-TAX", "--ways", "3")
    assert split["shares_cents"] == [1209, 1208, 1208]


def test_comp_and_void_rules(dining: Cli) -> None:
    seed_tab(dining)
    _order(dining, "TAB-01", "SALAD")
    dining_error(
        dining,
        "reason_required",
        "tab-adjust",
        "TAB-01",
        *flags(kind="comp", amount_cents="100"),
        exit_code=2,
    )
    dining_error(
        dining,
        "comp_exceeds_subtotal",
        "tab-adjust",
        "TAB-01",
        *flags(kind="comp", amount_cents="1501", reason="Too generous"),
    )
    dining_error(
        dining,
        "tip_below_zero",
        "tab-adjust",
        "TAB-01",
        *flags(kind="tip", amount_cents="-100"),
    )
    # A full comp settles the tab: payments (none) cover a zero total.
    comped = dining_ok(
        dining,
        "tab-adjust",
        "TAB-01",
        *flags(kind="comp", amount_cents="1500", reason="Kitchen fire drill", at=f"{DAY}T20:00"),
    )
    assert comped["status"] == "paid"
    assert comped["total_cents"] == 0
    seed_tab(dining, "TAB-02", guest="Ben Ito", covers="2")
    _order(dining, "TAB-02", "CAKE")
    dining_ok(dining, "tab-pay", "TAB-02", "--amount-cents", "100")
    dining_error(
        dining,
        "tab_has_payments",
        "tab-adjust",
        "TAB-02",
        *flags(kind="void", reason="Walkout"),
    )
    seed_tab(dining, "TAB-03", guest="Cid Fox", covers="2")
    _order(dining, "TAB-03", "CAKE")
    dining_error(
        dining,
        "void_amount_not_allowed",
        "tab-adjust",
        "TAB-03",
        *flags(kind="void", amount_cents="900", reason="Wrong table"),
        exit_code=2,
    )
    voided = dining_ok(
        dining,
        "tab-adjust",
        "TAB-03",
        *flags(kind="void", reason="Wrong table", at=f"{DAY}T20:20"),
    )
    assert voided["status"] == "voided"
    assert voided["void_reason"] == "Wrong table"
    dining_error(dining, "tab_voided", "tab-split", "TAB-03", "--ways", "2")
    listed = dining_ok(dining, "tab-list", "--status", "voided")
    assert [row["code"] for row in listed] == ["TAB-03"]


def test_tip_correction_and_audit_trail(dining: Cli) -> None:
    seed_tab(dining)
    _order(dining, "TAB-01", "STEAK")
    dining_ok(dining, "tab-adjust", "TAB-01", *flags(kind="tip", amount_cents="1000"))
    corrected = dining_ok(dining, "tab-adjust", "TAB-01", *flags(kind="tip", amount_cents="-250"))
    assert corrected["tip_cents"] == 750
    entries = dining.ok("audit", "list", "--entity", "dining_tab_adjustment")
    assert [(row["action"], row["actor"]) for row in entries] == [
        ("tip", "dispatch"),
        ("tip", "dispatch"),
    ]
    assert entries[0]["detail"]["amount_cents"] == -250
