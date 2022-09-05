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

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward import vocab_dining as vocab
from ridgeward.dining_bookings import get_reservation
from ridgeward.dining_menus import get_item
from ridgeward.dining_venues import get_venue
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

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
    subtotal = dc.num(tab, "subtotal_cents")
    comp = dc.num(tab, "comp_cents")
    taxable = subtotal - comp
    tax = dc.tax_cents(taxable, dc.num(tab, "tax_bps"))
    total = taxable + tax + dc.num(tab, "tip_cents")
    paid = dc.num(tab, "paid_cents")
    tab["taxable_cents"] = taxable
    tab["tax_cents"] = tax
    tab["total_cents"] = total
    tab["balance_cents"] = max(0, total - paid)
    tab["change_cents"] = max(0, paid - total) if tab["status"] == "paid" else 0
    tab["per_cover_cents"] = dc.ratio_round(total, dc.num(tab, "covers"))
    return tab


def get_tab(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _TAB_SELECT + "WHERE t.code = ?", code, "dining tab", "tab_not_found"
    )
    return _tab_dict(row)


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
    if tab["status"] != "open" or dc.num(tab, "line_count") == 0:
        return tab
    if dc.num(tab, "paid_cents") < dc.num(tab, "total_cents"):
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
            "change_cents": dc.num(tab, "paid_cents") - dc.num(tab, "total_cents"),
        },
    )
    return get_tab(store.conn, str(tab["code"]))


def open_tab(
    store: Store,
    actor: str,
    *,
    code: str,
    venue_code: str,
    guest_name: str,
    covers: int,
    table_label: str = "",
    reservation_code: str | None = None,
    tax_bps: int = vocab.DEFAULT_TAX_BPS,
    opened_at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "tab code")
    clean_guest = validation.require_text(guest_name, "guest_name", max_length=160)
    clean_covers = validation.require_int(covers, "covers", minimum=1, maximum=vocab.MAX_COVERS)
    clean_tax = validation.require_int(tax_bps, "tax_bps", minimum=0, maximum=vocab.MAX_TAX_BPS)
    opened = dc.moment(opened_at, "opened_at")
    with store.write_transaction():
        venue = get_venue(store.conn, venue_code)
        if venue["status"] != "open":
            raise ConflictError(
                f"venue {venue['code']} is {venue['status']} and opens no tabs",
                code="venue_not_open",
            )
        if clean_covers > dc.num(venue, "seats"):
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
        records.ensure_code_available(
            store.conn, "dining_tabs", clean_code, "dining tab", "duplicate_tab_code"
        )
        store.insert_register(
            actor,
            "dining_tab",
            "INSERT INTO dining_tabs(code, venue_id, reservation_id, guest_name, "
            "table_label, covers, status, tax_bps, tip_cents, opened_at, "
            "void_reason, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'open', ?, 0, ?, '', ?, ?, ?)",
            (
                clean_code,
                records.record_id(venue),
                reservation_pk,
                clean_guest,
                validation.optional_text(table_label, "table_label", max_length=40),
                clean_covers,
                clean_tax,
                timeutil.format_datetime(opened),
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
    return get_tab(store.conn, clean_code)


def list_tabs(
    conn: sqlite3.Connection,
    *,
    venue_code: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.TAB_STATUSES)
    venue_pk = records.record_id(get_venue(conn, venue_code)) if venue_code else None
    start_day, end_day = dc.date_range(from_on, to_on)
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _TAB_SELECT + "WHERE (? IS NULL OR t.venue_id = ?) AND (? IS NULL OR t.status = ?) "
        "AND (? IS NULL OR date(t.opened_at) >= ?) "
        "AND (? IS NULL OR date(t.opened_at) <= ?) "
        "AND (? IS NULL OR t.code LIKE ? ESCAPE '\\' "
        "OR t.guest_name LIKE ? ESCAPE '\\' OR t.table_label LIKE ? ESCAPE '\\') "
        "ORDER BY t.opened_at, t.code",
        (
            venue_pk,
            venue_pk,
            clean_status,
            clean_status,
            timeutil.format_date(start_day) if start_day else None,
            timeutil.format_date(start_day) if start_day else None,
            timeutil.format_date(end_day) if end_day else None,
            timeutil.format_date(end_day) if end_day else None,
            pattern,
            pattern,
            pattern,
            pattern,
        ),
    ).fetchall()
    return [_tab_dict(row) for row in rows]


def tab_lines(conn: sqlite3.Connection, tab_pk: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT l.*, t.code AS tab_code FROM dining_tab_lines l "
        "JOIN dining_tabs t ON t.id = l.tab_id WHERE l.tab_id = ? ORDER BY l.id",
        (tab_pk,),
    ).fetchall()
    return [records.row_dict(row, _LINE_FIELDS) for row in rows]


def tab_adjustments(conn: sqlite3.Connection, tab_pk: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT a.*, t.code AS tab_code FROM dining_tab_adjustments a "
        "JOIN dining_tabs t ON t.id = a.tab_id WHERE a.tab_id = ? ORDER BY a.id",
        (tab_pk,),
    ).fetchall()
    return [records.row_dict(row, _ADJUSTMENT_FIELDS) for row in rows]


def tab_payments(conn: sqlite3.Connection, tab_pk: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT p.*, t.code AS tab_code FROM dining_tab_payments p "
        "JOIN dining_tabs t ON t.id = p.tab_id WHERE p.tab_id = ? ORDER BY p.id",
        (tab_pk,),
    ).fetchall()
    return [records.row_dict(row, _PAYMENT_FIELDS) for row in rows]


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
        quantity, "quantity", minimum=1, maximum=vocab.MAX_LINE_QUANTITY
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
        unit_price = dc.num(item, "price_cents")
        existing = store.conn.execute(
            "SELECT id, quantity FROM dining_tab_lines "
            "WHERE tab_id = ? AND item_id = ? AND unit_price_cents = ?",
            (tab["id"], item["id"], unit_price),
        ).fetchone()
        if existing is not None:
            new_quantity = int(existing["quantity"]) + clean_quantity
            if new_quantity > vocab.MAX_LINE_QUANTITY:
                raise ValidationError(
                    f"line quantity {new_quantity} exceeds {vocab.MAX_LINE_QUANTITY}",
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
