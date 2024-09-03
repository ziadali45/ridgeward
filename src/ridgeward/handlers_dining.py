"""Handlers for on-mountain dining commands.

Declared as data through the shared handler factories; only the
composed venue and tab detail views stay explicit. Problem reports
answer negative: a summary with low stock or no-shows, a waste
report with any waste in its window, and a low-only ingredient
list that found something below par.
"""

from __future__ import annotations

from ridgeward import (
    dining_booking_status,
    dining_bookings,
    dining_inventory,
    dining_menu_items,
    dining_menus,
    dining_reports,
    dining_revenue,
    dining_roster,
    dining_stock,
    dining_tab_items,
    dining_tab_money,
    dining_tab_open,
    dining_tab_settlement,
    dining_tabs,
    dining_venues,
    dining_waste,
)
from ridgeward import handlers_common as hc

cmd_venue_add = hc.write(
    dining_venues.create_venue, fields=("code name kind", hc.ZONE, "seats status", hc.NOTES)
)
cmd_venue_list = hc.read(dining_venues.list_venues, fields=("status kind", hc.ZONE, "search"))
cmd_venue_update = hc.write(
    dining_venues.update_venue, positional="code", fields=("name kind seats status notes",)
)
cmd_menu_add = hc.write(
    dining_menus.create_menu,
    fields=("code", ("venue_code", "venue"), "name service starts_minute ends_minute", hc.NOTES),
)
cmd_menu_list = hc.read(dining_menus.list_menus, fields=(("venue_code", "venue"), "service search"))
cmd_item_add = hc.write(
    dining_menu_items.create_item,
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
    dining_menu_items.list_items,
    fields=(
        ("venue_code", "venue"),
        ("menu_code", "menu"),
        "category dietary exclude_allergen available_only search",
    ),
)
cmd_item_update = hc.write(
    dining_menu_items.update_item,
    positional="code",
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
    dining_booking_status.set_reservation_status, positional="code status", fields=("reason",)
)
cmd_tab_open = hc.write(
    dining_tab_open.open_tab,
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
    dining_tabs.list_tabs, fields=(("venue_code", "venue"), "status from_on to_on search")
)
cmd_tab_item_add = hc.write(
    dining_tab_items.add_tab_item, fields=(("tab_code", "tab"), ("item_code", "item"), "quantity")
)
cmd_tab_adjust = hc.write(
    dining_tab_money.adjust_tab, positional="code", fields=("kind amount_cents reason at",)
)
cmd_tab_split = hc.read(dining_tab_settlement.split_tab, positional="code", fields=("ways",))
cmd_tab_pay = hc.write(
    dining_tab_settlement.pay_tab,
    positional="code",
    fields=("amount_cents method", hc.blank("reference"), "paid_at"),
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
    dining_stock.adjust_stock,
    fields=(("ingredient_code", "ingredient"), "delta_units kind reason at"),
)
cmd_waste_add = hc.write(
    dining_stock.record_waste,
    fields=(("ingredient_code", "ingredient"), "units kind reason at"),
)
cmd_roster_add = hc.write(
    dining_roster.create_roster_shift,
    fields=(
        ("venue_code", "venue"),
        ("member_code", "member"),
        "role starts_at ends_at",
        hc.NOTES,
    ),
)
cmd_roster_list = hc.read(
    dining_roster.list_roster_shifts,
    fields=(
        ("venue_code", "venue"),
        ("member_code", "member"),
        "role from_on to_on",
    ),
)
cmd_summary = hc.attention_read(dining_reports.summary, "as_of")
cmd_revenue = hc.read(dining_revenue.revenue, fields=("by from_on to_on",))
cmd_waste_report = hc.read(
    dining_waste.waste_report,
    fields=(("venue_code", "venue"), "from_on to_on"),
    negative=hc.key_negative("waste_cents_total"),
)


cmd_venue_show = hc.detail(
    dining_venues.get_venue,
    ("menus", dining_menus.list_menus, "venue_code"),
    ("items", dining_menu_items.list_items, "venue_code"),
    ("roster", dining_roster.list_roster_shifts, "venue_code"),
    ("low_stock", dining_inventory.list_ingredients, ("venue_code", {"low_only": True})),
)


cmd_tab_show = hc.detail(
    dining_tabs.get_tab,
    ("lines", dining_tab_items.tab_children, ("@id", "lines")),
    ("adjustments", dining_tab_items.tab_children, ("@id", "adjustments")),
    ("payments", dining_tab_items.tab_children, ("@id", "payments")),
)
