"""Banquet catering: per-head menu upgrades.

A menu line upgrades one course -- starter, main, dessert,
drinks, late night -- at an exact per-head price, so its total
is per-head times the booking's exact guest count and moves
with that count. Adding a line re-derives the booking's menu
and total cents in the same write transaction, audited on the
booking, so the deposit schedule always prices the menu the
client actually chose. Menu lines never attach to a completed
or cancelled booking; tastings live in ``banquet_tastings``.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.banquet_booking_changes import require_live_booking
from ridgeward.banquet_bookings import get_booking
from ridgeward.banquet_common import booking_money
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_banquet import (
    MAX_MENU_UPGRADE_CENTS,
    MENU_COURSES,
)

_MENU_FIELDS: tuple[str, ...] = records.field_tuple(
    "id booking_code course name per_head_cents guests total_cents notes"
)


def list_menu_lines(conn: records.Connection, *, booking_code: str) -> list[dict[str, object]]:
    """Every menu upgrade line on one booking, by course then id."""
    booking = get_booking(conn, booking_code)
    rows = conn.execute(
        "SELECT ml.*, b.code AS booking_code FROM banquet_menu_lines ml "
        "JOIN banquet_bookings b ON b.id = ml.booking_id "
        "WHERE ml.booking_id = ? ORDER BY ml.course, ml.id",
        (records.record_id(booking),),
    ).fetchall()
    return [records.row_dict(row, _MENU_FIELDS) for row in rows]


def add_menu_line(
    store: Store,
    actor: str,
    *,
    booking_code: str,
    course: str,
    name: str,
    per_head_cents: int,
    notes: str = "",
) -> dict[str, object]:
    """Ring a per-head upgrade onto a live booking, exact cents."""
    clean_course = validation.require_choice(course, "course", MENU_COURSES)
    clean_line_name = dc.clean_name(name)
    per_head = validation.require_int(
        per_head_cents, "per_head_cents", minimum=0, maximum=MAX_MENU_UPGRADE_CENTS
    )
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        require_live_booking(booking, "take menu upgrades")
        guests = num(booking, "guests")
        line_total = per_head * guests
        stamp = timeutil.now_stamp()
        line_id = store.insert_stamped(
            actor,
            "create",
            "banquet_menu_line",
            "INSERT INTO banquet_menu_lines(booking_id, course, name, "
            "per_head_cents, guests, total_cents, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(booking),
                clean_course,
                clean_line_name,
                per_head,
                guests,
                line_total,
                dc.clean_notes(notes),
            ),
            {"booking_code": booking["code"], "course": clean_course, "total_cents": line_total},
            stamp=stamp,
        )
        menu_cents = num(booking, "menu_cents") + line_total
        money = booking_money(
            num(booking, "rental_cents"), num(booking, "per_head_cents"), guests, menu_cents
        )
        store.update_stamped(
            actor,
            "update",
            "banquet_booking",
            records.record_id(booking),
            "UPDATE banquet_bookings SET menu_cents = ?, total_cents = ?, "
            "updated_at = ? WHERE id = ?",
            (menu_cents, money["total_cents"]),
            {
                "code": booking["code"],
                "menu_cents": menu_cents,
                "total_cents": money["total_cents"],
            },
            stamp=stamp,
        )
    settled = get_booking(store.conn, booking_code)
    return {
        "id": line_id,
        "booking_code": booking_code,
        "course": clean_course,
        "name": clean_line_name,
        "per_head_cents": per_head,
        "guests": guests,
        "total_cents": line_total,
        "menu_cents": settled["menu_cents"],
        "booking_total_cents": settled["total_cents"],
        "balance_cents": settled["balance_cents"],
    }
