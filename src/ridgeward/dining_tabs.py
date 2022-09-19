"""Dining tabs: orders, adjustments, payments, and bill splitting.

A tab opens at an open venue for a stated number of covers, either
walk-in or against a reservation (which opening the tab seats).
Lines snapshot the item code, name, and unit price at order time,
so repricing or 86-ing an item afterwards never rewrites a bill
already being eaten. The money is exact integer cents throughout:
subtotal from lines, comps subtracted before tax, tax at the tab's
basis-point rate rounded half up, tip added after tax.

``paid`` is earned, never declared: a tab becomes paid only when
its payments cover its total, and any overpayment is recorded as
change due back to the guest. Comps and voids always carry a
reason and are audited with the actor, whatever their role; a void
is only possible before any payment lands. Splitting divides the
total into exact-cent shares, remainder cents first, so the shares
always sum to the total.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.dining_bookings import get_reservation
from ridgeward.dining_common import (
    clean_notes,
    create_coded,
    list_params,
    mapped_getter,
    moment,
    num,
    ratio_round,
    tab_money,
)
from ridgeward.dining_menus import get_item
from ridgeward.dining_venues import get_venue
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.vocab_dining import (
    DEFAULT_TAX_BPS,
    MAX_COVERS,
    MAX_LINE_QUANTITY,
    MAX_TAX_BPS,
    TAB_STATUSES,
)

_TAB_SELECT = (
    "SELECT t.*, v.code AS venue_code, r.code AS reservation_code, "
    "(SELECT COALESCE(SUM(l.line_total_cents), 0) FROM dining_tab_lines l "
    "WHERE l.tab_id = t.id) AS subtotal_cents, "
    "(SELECT COALESCE(SUM(a.amount_cents), 0) FROM dining_tab_adjustments a "
    "WHERE a.tab_id = t.id AND a.kind = 'comp') AS comp_cents, "
    "(SELECT COALESCE(SUM(p.amount_cents), 0) FROM dining_tab_payments p "
    "WHERE p.tab_id = t.id) AS paid_cents, "
    "(SELECT COUNT(*) FROM dining_tab_lines l WHERE l.tab_id = t.id) "
    "AS line_count, "
    "(SELECT COALESCE(SUM(l.quantity), 0) FROM dining_tab_lines l "
    "WHERE l.tab_id = t.id) AS item_quantity "
    "FROM dining_tabs t JOIN dining_venues v ON v.id = t.venue_id "
    "LEFT JOIN dining_reservations r ON r.id = t.reservation_id "
)
_TAB_FIELDS_TEXT = (
    "id code venue_code reservation_code guest_name table_label covers "
    "status tax_bps tip_cents opened_at closed_at void_reason "
    "subtotal_cents comp_cents paid_cents line_count item_quantity notes"
)
_TAB_FIELDS: tuple[str, ...] = tuple(_TAB_FIELDS_TEXT.split())
_LINE_FIELDS_TEXT = "id tab_code item_code item_name quantity unit_price_cents line_total_cents"
_LINE_FIELDS: tuple[str, ...] = tuple(_LINE_FIELDS_TEXT.split())
_ADJUSTMENT_FIELDS_TEXT = "id tab_code kind amount_cents reason at"
_ADJUSTMENT_FIELDS: tuple[str, ...] = tuple(_ADJUSTMENT_FIELDS_TEXT.split())
_PAYMENT_FIELDS_TEXT = "id tab_code method amount_cents reference paid_at"
_PAYMENT_FIELDS: tuple[str, ...] = tuple(_PAYMENT_FIELDS_TEXT.split())


def _tab_dict(row: sqlite3.Row) -> dict[str, object]:
    tab = records.row_dict(row, _TAB_FIELDS)
    money = tab_money(
        num(tab, "subtotal_cents"),
        num(tab, "comp_cents"),
        num(tab, "tax_bps"),
        num(tab, "tip_cents"),
        num(tab, "paid_cents"),
    )
    if tab["status"] != "paid":
        # Change is only due once the tab has settled; an open tab
        # with money down shows a balance, never change.
        money["change_cents"] = 0
    tab.update(money)
    tab["per_cover_cents"] = ratio_round(money["total_cents"], num(tab, "covers"))
    return tab


get_tab = mapped_getter(_TAB_SELECT + "WHERE t.code = ?", "dining tab", "tab_not_found", _tab_dict)


def require_open_tab(tab: dict[str, object], action: str) -> None:
    if tab["status"] != "open":
        raise ConflictError(
            f"tab {tab['code']} is {tab['status']} and cannot {action}",
            code="tab_not_open",
        )


def settle_if_covered(
    store: Store, actor: str, tab: dict[str, object], at_text: str
) -> dict[str, object]:
    """Earn ``paid`` when payments cover the total; record change.

    An empty tab never settles: zero payments covering a zero total
    would otherwise close a tab nobody ordered on. A fully comped
    tab with lines does settle, with every cent paid shown as
    change if the guest had already put money down.
    """
    if tab["status"] != "open" or num(tab, "line_count") == 0:
        return tab
    if num(tab, "paid_cents") < num(tab, "total_cents"):
        return tab
    store.conn.execute(
        "UPDATE dining_tabs SET status = 'paid', closed_at = ?, updated_at = ? WHERE id = ?",
        (at_text, timeutil.now_stamp(), tab["id"]),
    )
    store.audit(
        actor,
        "paid",
        "dining_tab",
        records.record_id(tab),
        {
            "code": tab["code"],
            "total_cents": tab["total_cents"],
            "paid_cents": tab["paid_cents"],
            "change_cents": num(tab, "paid_cents") - num(tab, "total_cents"),
        },
    )
    return get_tab(store.conn, str(tab["code"]))


def open_tab(
    store: Store,
    actor: str,
    *,
    code: str,
    venue_code: str,
    covers: int,
    guest_name: str,
    table_label: str = "",
    reservation_code: str | None = None,
    tax_bps: int = DEFAULT_TAX_BPS,
    opened_at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "tab code")
    clean_guest = validation.require_text(guest_name, "guest_name", max_length=160)
    clean_covers = validation.require_int(covers, "covers", minimum=1, maximum=MAX_COVERS)
    clean_tax = validation.require_int(tax_bps, "tax_bps", minimum=0, maximum=MAX_TAX_BPS)
    opened = moment(opened_at, "opened_at")
    with store.write_transaction():
        venue = get_venue(store.conn, venue_code)
        if venue["status"] != "open":
            raise ConflictError(
                f"venue {venue['code']} is {venue['status']} and opens no tabs",
                code="venue_not_open",
            )
        if clean_covers > num(venue, "seats"):
            raise ConflictError(
                f"covers {clean_covers} exceed venue {venue['code']} seats {venue['seats']}",
                code="covers_exceed_seats",
            )
        reservation_pk: int | None = None
        if reservation_code:
            reservation = get_reservation(store.conn, reservation_code)
            if reservation["venue_code"] != venue["code"]:
                raise ConflictError(
                    f"reservation {reservation['code']} is at "
                    f"{reservation['venue_code']}, not {venue['code']}",
                    code="reservation_wrong_venue",
                )
            if reservation["status"] not in ("booked", "seated"):
                raise ConflictError(
                    f"reservation {reservation['code']} is {reservation['status']}",
                    code="reservation_not_live",
                )
            reservation_pk = records.record_id(reservation)
            if reservation["status"] == "booked":
                store.conn.execute(
                    "UPDATE dining_reservations SET status = 'seated', updated_at = ? WHERE id = ?",
                    (timeutil.now_stamp(), reservation_pk),
                )
                store.audit(
                    actor,
                    "status",
                    "dining_reservation",
                    reservation_pk,
                    {"code": reservation["code"], "from": "booked", "to": "seated"},
                )
        create_coded(
            store,
            actor,
            table="dining_tabs",
            entity="dining_tab",
            label="dining tab",
            duplicate_code="duplicate_tab_code",
            code=clean_code,
            sql=(
                "INSERT INTO dining_tabs(code, venue_id, reservation_id, guest_name, "
                "table_label, covers, status, tax_bps, tip_cents, opened_at, "
                "void_reason, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'open', ?, 0, ?, '', ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(venue),
                reservation_pk,
                clean_guest,
                validation.optional_text(table_label, "table_label", max_length=40),
                clean_covers,
                clean_tax,
                timeutil.format_datetime(opened),
                clean_notes(notes),
            ),
        )
    return get_tab(store.conn, clean_code)


def list_tabs(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    venue_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", TAB_STATUSES)
    venue_pk = records.record_id(get_venue(conn, venue_code)) if venue_code else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _TAB_SELECT + "WHERE (? IS NULL OR t.venue_id = ?) AND (? IS NULL OR t.status = ?) "
        "AND (? IS NULL OR date(t.opened_at) >= ?) "
        "AND (? IS NULL OR date(t.opened_at) <= ?) "
        "AND (? IS NULL OR t.code LIKE ? ESCAPE '\\' "
        "OR t.guest_name LIKE ? ESCAPE '\\' OR t.table_label LIKE ? ESCAPE '\\') "
        "ORDER BY t.opened_at, t.code",
        list_params((venue_pk, clean_status), from_on, to_on, pattern, pattern_slots=3),
    ).fetchall()
    return [_tab_dict(row) for row in rows]


# Child rows of a tab, by literal table and field list. The table
# names are identifiers and cannot be bound parameters, so they
# come only from this closed mapping, never from caller input.
_TAB_CHILDREN: dict[str, tuple[str, tuple[str, ...]]] = {
    "lines": ("dining_tab_lines", _LINE_FIELDS),
    "adjustments": ("dining_tab_adjustments", _ADJUSTMENT_FIELDS),
    "payments": ("dining_tab_payments", _PAYMENT_FIELDS),
}


def tab_children(conn: sqlite3.Connection, tab_pk: int, kind: str) -> list[dict[str, object]]:
    """One tab's lines, adjustments, or payments, oldest first."""
    table, fields = _TAB_CHILDREN[kind]
    rows = conn.execute(
        f"SELECT c.*, t.code AS tab_code FROM {table} c "
        "JOIN dining_tabs t ON t.id = c.tab_id WHERE c.tab_id = ? ORDER BY c.id",
        (tab_pk,),
    ).fetchall()
    return [records.row_dict(row, fields) for row in rows]


def add_tab_item(
    store: Store,
    actor: str,
    *,
    tab_code: str,
    item_code: str,
    quantity: int = 1,
) -> dict[str, object]:
    """Order an item onto an open tab at today's menu price.

    Ordering the same item again at the same price grows the
    existing line; ordering it after a reprice starts a second line
    at the new price, so the bill shows both prices honestly.
    """
    clean_quantity = validation.require_int(
        quantity, "quantity", minimum=1, maximum=MAX_LINE_QUANTITY
    )
    with store.write_transaction():
        tab = get_tab(store.conn, tab_code)
        require_open_tab(tab, "take new items")
        item = get_item(store.conn, item_code)
        if item["venue_code"] != tab["venue_code"]:
            raise ConflictError(
                f"item {item['code']} belongs to {item['venue_code']}, "
                f"tab {tab['code']} is at {tab['venue_code']}",
                code="item_wrong_venue",
            )
        if not item["available"]:
            raise ConflictError(
                f"item {item['code']} is 86'd at {item['venue_code']}",
                code="item_unavailable",
            )
        unit_price = num(item, "price_cents")
        existing = store.conn.execute(
            "SELECT id, quantity FROM dining_tab_lines "
            "WHERE tab_id = ? AND item_id = ? AND unit_price_cents = ?",
            (tab["id"], item["id"], unit_price),
        ).fetchone()
        if existing is not None:
            new_quantity = int(existing["quantity"]) + clean_quantity
            if new_quantity > MAX_LINE_QUANTITY:
                raise ValidationError(
                    f"line quantity {new_quantity} exceeds {MAX_LINE_QUANTITY}",
                    code="out_of_range",
                )
            store.conn.execute(
                "UPDATE dining_tab_lines SET quantity = ?, line_total_cents = ?, "
                "updated_at = ? WHERE id = ?",
                (new_quantity, new_quantity * unit_price, timeutil.now_stamp(), existing["id"]),
            )
            line_pk = int(existing["id"])
            store.audit(
                actor,
                "update",
                "dining_tab_line",
                line_pk,
                {"tab": tab["code"], "item": item["code"], "quantity": new_quantity},
            )
        else:
            line_pk = store.insert_audited(
                actor,
                "create",
                "dining_tab_line",
                "INSERT INTO dining_tab_lines(tab_id, item_id, item_code, item_name, "
                "quantity, unit_price_cents, line_total_cents, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    tab["id"],
                    item["id"],
                    item["code"],
                    item["name"],
                    clean_quantity,
                    unit_price,
                    clean_quantity * unit_price,
                    timeutil.now_stamp(),
                    timeutil.now_stamp(),
                ),
                {"tab": tab["code"], "item": item["code"], "quantity": clean_quantity},
            )
        row = store.conn.execute(
            "SELECT l.*, t.code AS tab_code FROM dining_tab_lines l "
            "JOIN dining_tabs t ON t.id = l.tab_id WHERE l.id = ?",
            (line_pk,),
        ).fetchone()
        line = records.row_dict(row, _LINE_FIELDS)
        fresh = get_tab(store.conn, str(tab["code"]))
    line["tab_subtotal_cents"] = fresh["subtotal_cents"]
    line["tab_total_cents"] = fresh["total_cents"]
    line["tab_balance_cents"] = fresh["balance_cents"]
    return line
