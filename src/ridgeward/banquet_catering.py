"""Banquet catering: per-head menu upgrades and tastings.

A menu line upgrades one course -- starter, main, dessert,
drinks, late night -- at an exact per-head price, so its total
is per-head times the booking's exact guest count and moves
with that count. Adding a line re-derives the booking's menu
and total cents in the same write transaction, audited on the
booking, so the deposit schedule always prices the menu the
client actually chose. A tasting records the couple or client
sampling that menu before the event: exact attendees, exact
fee, and an outcome the kitchen answers to. Neither attaches
to a completed or cancelled booking.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.banquet_booking_changes import require_live_booking
from ridgeward.banquet_bookings import get_booking
from ridgeward.banquet_common import (
    booking_money,
)
from ridgeward.dining_common import (
    clean_name,
    clean_notes,
)
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_banquet import (
    MAX_MENU_UPGRADE_CENTS,
    MAX_TASTING_ATTENDEES,
    MAX_TASTING_FEE_CENTS,
    MENU_COURSES,
    TASTING_OUTCOMES,
)

_MENU_FIELDS_TEXT = "id booking_code course name per_head_cents guests total_cents notes"
_MENU_FIELDS: tuple[str, ...] = tuple(_MENU_FIELDS_TEXT.split())
_TASTING_FIELDS_TEXT = "id booking_code scheduled_on attendees fee_cents outcome notes"
_TASTING_FIELDS: tuple[str, ...] = tuple(_TASTING_FIELDS_TEXT.split())


def list_menu_lines(conn: sqlite3.Connection, *, booking_code: str) -> list[dict[str, object]]:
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
    clean_line_name = clean_name(name)
    per_head = validation.require_int(
        per_head_cents, "per_head_cents", minimum=0, maximum=MAX_MENU_UPGRADE_CENTS
    )
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        require_live_booking(booking, "take menu upgrades")
        guests = num(booking, "guests")
        line_total = per_head * guests
        stamp = timeutil.now_stamp()
        line_id = store.insert_audited(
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
                clean_notes(notes),
                stamp,
                stamp,
            ),
            {"booking_code": booking["code"], "course": clean_course, "total_cents": line_total},
        )
        menu_cents = num(booking, "menu_cents") + line_total
        money = booking_money(
            num(booking, "rental_cents"), num(booking, "per_head_cents"), guests, menu_cents
        )
        store.execute_audited(
            actor,
            "update",
            "banquet_booking",
            records.record_id(booking),
            "UPDATE banquet_bookings SET menu_cents = ?, total_cents = ?, "
            "updated_at = ? WHERE id = ?",
            (menu_cents, money["total_cents"], stamp, records.record_id(booking)),
            {
                "code": booking["code"],
                "menu_cents": menu_cents,
                "total_cents": money["total_cents"],
            },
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


def list_tastings(conn: sqlite3.Connection, *, booking_code: str) -> list[dict[str, object]]:
    """Every tasting recorded for one booking, oldest first."""
    booking = get_booking(conn, booking_code)
    rows = conn.execute(
        "SELECT t.*, b.code AS booking_code FROM banquet_tastings t "
        "JOIN banquet_bookings b ON b.id = t.booking_id "
        "WHERE t.booking_id = ? ORDER BY t.scheduled_on, t.id",
        (records.record_id(booking),),
    ).fetchall()
    return [records.row_dict(row, _TASTING_FIELDS) for row in rows]


def add_tasting(
    store: Store,
    actor: str,
    *,
    booking_code: str,
    scheduled_on: str,
    attendees: int,
    fee_cents: int = 0,
    outcome: str = "pending",
    notes: str = "",
) -> dict[str, object]:
    """Record a menu tasting held before the event day.

    A tasting on or after the event date samples nothing the
    kitchen can still change, so it refuses; the fee is exact
    cents recorded beside the booking, never folded silently
    into the invoice total.
    """
    tasting_date = timeutil.parse_date(scheduled_on, "scheduled_on")
    attendee_count = validation.require_int(
        attendees, "attendees", minimum=1, maximum=MAX_TASTING_ATTENDEES
    )
    fee = validation.require_int(fee_cents, "fee_cents", minimum=0, maximum=MAX_TASTING_FEE_CENTS)
    clean_outcome = validation.require_choice(outcome, "outcome", TASTING_OUTCOMES)
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        require_live_booking(booking, "take tastings")
        event_date = timeutil.parse_stored_datetime(str(booking["starts_at"])).date()
        if tasting_date >= event_date:
            raise ConflictError(
                f"tasting {timeutil.format_date(tasting_date)} is not before "
                f"the {timeutil.format_date(event_date)} event",
                code="tasting_not_before_event",
            )
        stamp = timeutil.now_stamp()
        tasting_id = store.insert_audited(
            actor,
            "create",
            "banquet_tasting",
            "INSERT INTO banquet_tastings(booking_id, scheduled_on, attendees, "
            "fee_cents, outcome, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(booking),
                timeutil.format_date(tasting_date),
                attendee_count,
                fee,
                clean_outcome,
                clean_notes(notes),
                stamp,
                stamp,
            ),
            {"booking_code": booking["code"], "outcome": clean_outcome, "fee_cents": fee},
        )
    return {
        "id": tasting_id,
        "booking_code": booking_code,
        "scheduled_on": timeutil.format_date(tasting_date),
        "attendees": attendee_count,
        "fee_cents": fee,
        "outcome": clean_outcome,
        "days_before_event": (event_date - tasting_date).days,
    }
