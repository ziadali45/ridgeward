"""Handlers for on-mountain dining commands.

Declared as data through the shared handler factories; only the
composed venue and tab detail views stay explicit. Problem reports
answer negative: a summary with low stock or no-shows, a waste
report with any waste in its window, and a low-only ingredient
list that found something below par.
"""

from __future__ import annotations

import argparse

from ridgeward import (
    dining_bookings,
    dining_inventory,
    dining_menus,
    dining_reports,
    dining_tab_money,
    dining_tabs,
    dining_venues,
)
from ridgeward import handlers_common as hc
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_venue_add = hc.write(
    dining_venues.create_venue,
    fields=("code name kind", hc.ZONE, "seats status", hc.NOTES),
)
cmd_venue_list = hc.read(dining_venues.list_venues, fields=("status kind", hc.ZONE, "search"))
cmd_venue_update = hc.write(
    dining_venues.update_venue,
    positional=("code",),
    fields=("name kind seats status notes",),
)
cmd_menu_add = hc.write(
    dining_menus.create_menu,
    fields=("code", ("venue_code", "venue"), "name service starts_minute ends_minute", hc.NOTES),
)
cmd_menu_list = hc.read(dining_menus.list_menus, fields=(("venue_code", "venue"), "service search"))
cmd_item_add = hc.write(
    dining_menus.create_item,
    fields=(
        "code",
        ("menu_code", "menu"),
        "name category price_cents",
        ("allergens", "allergens", hc.split_csv),
        ("dietary", "dietary", hc.split_csv),
        "prep_minutes unavailable",
        hc.NOTES,
    ),
)
cmd_item_list = hc.read(
    dining_menus.list_items,
    fields=(
        ("venue_code", "venue"),
        ("menu_code", "menu"),
        "category dietary exclude_allergen available_only search",
    ),
)
cmd_item_update = hc.write(
    dining_menus.update_item,
    positional=("code",),
    fields=(
        "name category price_cents prep_minutes",
        ("allergens", "allergens", hc.split_csv),
        ("dietary", "dietary", hc.split_csv),
        "available unavailable notes",
    ),
)
cmd_reservation_add = hc.write(
    dining_bookings.create_reservation,
    fields=(
        "code",
        ("venue_code", "venue"),
        ("guest_name", "guest"),
        "party_size starts_at duration_minutes contact",
        hc.NOTES,
    ),
)
cmd_reservation_list = hc.read(
    dining_bookings.list_reservations,
    fields=(("venue_code", "venue"), "status from_on to_on search"),
)
cmd_reservation_status = hc.write(
    dining_bookings.set_reservation_status,
    positional=("code", "status"),
    fields=("reason",),
)
cmd_tab_open = hc.write(
    dining_tabs.open_tab,
    fields=(
        "code",
        ("venue_code", "venue"),
        ("guest_name", "guest"),
        "covers",
        ("table_label", "table"),
        ("reservation_code", "reservation"),
        "tax_bps opened_at",
        hc.NOTES,
    ),
)
cmd_tab_list = hc.read(
    dining_tabs.list_tabs,
    fields=(("venue_code", "venue"), "status from_on to_on search"),
)
cmd_tab_item_add = hc.write(
    dining_tabs.add_tab_item,
    fields=(("tab_code", "tab"), ("item_code", "item"), "quantity"),
)
cmd_tab_adjust = hc.write(
    dining_tab_money.adjust_tab,
    positional=("code",),
    fields=("kind amount_cents reason at",),
)
cmd_tab_split = hc.read(dining_tab_money.split_tab, positional=("code",), fields=("ways",))
cmd_tab_pay = hc.write(
    dining_tab_money.pay_tab,
    positional=("code",),
    fields=("amount_cents method", ("reference", "reference", hc.text_or_blank), "paid_at"),
)
cmd_ingredient_add = hc.write(
    dining_inventory.create_ingredient,
    fields=(
        "code",
        ("venue_code", "venue"),
        "name unit stock_units par_units cost_cents_per_unit",
        hc.NOTES,
    ),
)
cmd_ingredient_list = hc.read(
    dining_inventory.list_ingredients,
    fields=(("venue_code", "venue"), "unit low_only search"),
    negative=hc.flag_rows_negative("low_only"),
)
cmd_stock_adjust = hc.write(
    dining_inventory.adjust_stock,
    fields=(("ingredient_code", "ingredient"), "delta_units kind reason at"),
)
cmd_waste_add = hc.write(
    dining_inventory.record_waste,
    fields=(("ingredient_code", "ingredient"), "units kind reason at"),
)
cmd_roster_add = hc.write(
    dining_bookings.create_roster_shift,
    fields=(
        ("venue_code", "venue"),
        ("member_code", "member"),
        "role starts_at ends_at",
        hc.NOTES,
    ),
)
cmd_roster_list = hc.read(
    dining_bookings.list_roster_shifts,
    fields=(
        ("venue_code", "venue"),
        ("member_code", "member"),
        "role from_on to_on",
    ),
)
cmd_summary = hc.read(
    dining_reports.summary, fields=("as_of",), negative=hc.key_negative("attention")
)
cmd_revenue = hc.read(dining_reports.revenue, fields=("by from_on to_on",))
cmd_waste_report = hc.read(
    dining_reports.waste_report,
    fields=(("venue_code", "venue"), "from_on to_on"),
    negative=hc.key_negative("waste_cents_total"),
)


def cmd_venue_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    venue = dining_venues.get_venue(store.conn, args.code)
    venue["menus"] = dining_menus.list_menus(store.conn, venue_code=args.code)
    venue["items"] = dining_menus.list_items(store.conn, venue_code=args.code)
    venue["roster"] = dining_bookings.list_roster_shifts(store.conn, venue_code=args.code)
    venue["low_stock"] = dining_inventory.list_ingredients(
        store.conn, venue_code=args.code, low_only=True
    )
    return venue, 0


def cmd_tab_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    tab = dining_tabs.get_tab(store.conn, args.code)
    tab_pk = int(str(tab["id"]))
    tab["lines"] = dining_tabs.tab_lines(store.conn, tab_pk)
    tab["adjustments"] = dining_tabs.tab_adjustments(store.conn, tab_pk)
    tab["payments"] = dining_tabs.tab_payments(store.conn, tab_pk)
    return tab, 0
