"""Argument definitions for the dining group.

Each leaf is one data row in the spec language shared with the
terrain parser: ``--flag!`` required, ``--flag:int`` typed,
``--flag:default:CHOICES`` a default plus a vocab_dining choice
tuple, ``--flag:flag`` a boolean switch, bare tokens positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_dining as h
from ridgeward import vocab_dining
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "venue-add",
        "register a dining venue in a zone; opening is earned later",
        h.cmd_venue_add,
        "code --name! --kind!:VENUE_KINDS --zone! --seats!:int "
        "--status:closed:VENUE_STATUSES --notes",
    ),
    (
        "venue-list",
        "dining venues with menu, tab, and low-stock counts",
        h.cmd_venue_list,
        "--status:VENUE_STATUSES --kind:VENUE_KINDS --zone --search",
    ),
    (
        "venue-show",
        "one venue with menus, items, roster, and low stock",
        h.cmd_venue_show,
        "code",
    ),
    (
        "venue-update",
        "correct a venue, resize seats, or open/close it",
        h.cmd_venue_update,
        "code --name --kind:VENUE_KINDS --seats:int --status:VENUE_STATUSES --notes",
    ),
    (
        "menu-add",
        "add a service menu to a venue with its window in minutes",
        h.cmd_menu_add,
        "code --venue! --name! --service!:MENU_SERVICES "
        "--starts-minute:int --ends-minute:int --notes",
    ),
    (
        "menu-list",
        "menus with item counts and price range in cents",
        h.cmd_menu_list,
        "--venue --service:MENU_SERVICES --search",
    ),
    (
        "item-add",
        "add a menu item: exact-cent price, allergens, dietary flags",
        h.cmd_item_add,
        "code --menu! --name! --category!:ITEM_CATEGORIES --price-cents!:int "
        "--allergens --dietary --prep-minutes:int=0 --unavailable:flag --notes",
    ),
    (
        "item-list",
        "menu items by venue, menu, category, dietary, allergen-free",
        h.cmd_item_list,
        "--venue --menu --category:ITEM_CATEGORIES --dietary:DIETARY_FLAGS "
        "--exclude-allergen:ALLERGENS --available-only:flag --search",
    ),
    (
        "item-update",
        "reprice an item, restate its sets, or 86 / un-86 it",
        h.cmd_item_update,
        "code --name --category:ITEM_CATEGORIES --price-cents:int "
        "--prep-minutes:int --allergens --dietary --available:flag "
        "--unavailable:flag --notes",
    ),
    (
        "reservation-add",
        "book a party; overlapping parties share the venue seats",
        h.cmd_reservation_add,
        "code --venue! --guest! --party-size!:int --starts-at! "
        "--duration-minutes:int=90 --contact --notes",
    ),
    (
        "reservation-list",
        "reservations with overlapping party size and guest no-shows",
        h.cmd_reservation_list,
        "--venue --status:RESERVATION_STATUSES --from-on --to-on --search",
    ),
    (
        "reservation-status",
        "seat, complete, cancel with reason, or no-show a party",
        h.cmd_reservation_status,
        "code status:RESERVATION_STATUSES --reason",
    ),
    (
        "tab-open",
        "open a tab at an open venue, walk-in or by reservation",
        h.cmd_tab_open,
        "code --venue! --guest! --covers!:int --table --reservation "
        "--tax-bps:int=875 --opened-at --notes",
    ),
    (
        "tab-list",
        "tabs with exact subtotal, tax, total, paid, and balance",
        h.cmd_tab_list,
        "--venue --status:TAB_STATUSES --from-on --to-on --search",
    ),
    (
        "tab-show",
        "one tab with its lines, adjustments, and payments",
        h.cmd_tab_show,
        "code",
    ),
    (
        "tab-item-add",
        "order an available item onto an open tab at menu price",
        h.cmd_tab_item_add,
        "--tab! --item! --quantity:int=1",
    ),
    (
        "tab-adjust",
        "comp, tip, or void an open tab; comps and voids need a reason",
        h.cmd_tab_adjust,
        "code --kind!:ADJUSTMENT_KINDS --amount-cents:int=0 --reason --at",
    ),
    (
        "tab-split",
        "split a tab total into exact-cent shares, remainder first",
        h.cmd_tab_split,
        "code --ways!:int",
    ),
    (
        "tab-pay",
        "pay toward a tab; paid is earned when payments cover it",
        h.cmd_tab_pay,
        "code --amount-cents!:int --method:card:PAYMENT_METHODS --reference --paid-at",
    ),
    (
        "ingredient-add",
        "register an ingredient with stock, par level, unit cost",
        h.cmd_ingredient_add,
        "code --venue! --name! --unit!:INGREDIENT_UNITS --stock-units:int=0 "
        "--par-units:int=0 --cost-cents-per-unit:int=0 --notes",
    ),
    (
        "ingredient-list",
        "ingredients with low-stock shortfalls; low-only exits 1",
        h.cmd_ingredient_list,
        "--venue --unit:INGREDIENT_UNITS --low-only:flag --search",
    ),
    (
        "stock-adjust",
        "receive, use, recount, or transfer stock by signed units",
        h.cmd_stock_adjust,
        "--ingredient! --delta-units!:int --kind:receive:ADJUSTMENT_MOVEMENT_KINDS --reason --at",
    ),
    (
        "waste-add",
        "log waste, spoilage, breakage, or expiry with a reason",
        h.cmd_waste_add,
        "--ingredient! --units!:int --kind:waste:WASTE_KINDS --reason --at",
    ),
    (
        "roster-add",
        "roster an active member at a venue; overlaps refused",
        h.cmd_roster_add,
        "--venue! --member! --role!:ROSTER_ROLES --starts-at! --ends-at! --notes",
    ),
    (
        "roster-list",
        "venue roster shifts with exact minutes",
        h.cmd_roster_list,
        "--venue --member --role:ROSTER_ROLES --from-on --to-on",
    ),
    (
        "summary",
        "dining day counts, covers, revenue, waste; exits 1 on problems",
        h.cmd_summary,
        "--as-of",
    ),
    (
        "revenue",
        "paid-tab revenue and covers by venue or day, waste alongside",
        h.cmd_revenue,
        "--by:venue:REVENUE_GROUPINGS --from-on --to-on",
    ),
    (
        "waste-report",
        "waste by venue and kind in units and cents; exits 1 on any",
        h.cmd_waste_report,
        "--venue --from-on --to-on",
    ),
)


def add_dining_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    add_spec_group(
        sub,
        name="dining",
        help_text="venues, menus, reservations, tabs, inventory, and dining reports",
        dest="dining_command",
        leaves=_LEAVES,
        vocab=vocab_dining,
    )
