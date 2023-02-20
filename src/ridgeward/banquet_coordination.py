"""Banquet coordination: vendors and timeline milestones.

The coordinator owns two lists per event. Vendors -- florist,
photographer, videographer, DJ, band, cake, officiant,
rentals, transport, decor -- carry an exact-cent fee and a
booked/confirmed status; their fees are the client's contracts
beside the house invoice, summed on the booking view but never
folded into its total. Milestones are the timeline: contract,
deposit, final menu, headcount, seating, vendor final,
rehearsal, final payment, each due on an exact date and
completed only by recording when. An incomplete milestone past
its due date on a live booking is attention in every report.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.banquet_booking_changes import require_live_booking
from ridgeward.banquet_bookings import get_booking
from ridgeward.banquet_common import clean_name, clean_notes, moment, register
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.vocab_banquet import (
    MAX_VENDOR_FEE_CENTS,
    MILESTONE_KINDS,
    VENDOR_KINDS,
    VENDOR_STATUSES,
)

_VENDOR_FIELDS_TEXT = "id booking_code kind name contact fee_cents status notes"
_VENDOR_FIELDS: tuple[str, ...] = tuple(_VENDOR_FIELDS_TEXT.split())
_MILESTONE_SELECT = (
    "SELECT ms.*, b.code AS booking_code, b.client_name AS client_name, "
    "b.status AS booking_status, c.code AS coordinator_code "
    "FROM banquet_milestones ms "
    "JOIN banquet_bookings b ON b.id = ms.booking_id "
    "LEFT JOIN banquet_coordinators c ON c.id = b.coordinator_id "
)
_MILESTONE_FIELDS_TEXT = (
    "id code booking_code client_name booking_status coordinator_code "
    "kind title due_on completed_at notes"
)
_MILESTONE_FIELDS: tuple[str, ...] = tuple(_MILESTONE_FIELDS_TEXT.split())


def _milestone_dict(row: sqlite3.Row) -> dict[str, object]:
    milestone = records.row_dict(row, _MILESTONE_FIELDS)
    milestone["completed"] = milestone["completed_at"] is not None
    return milestone


get_milestone = mapped_getter(
    _MILESTONE_SELECT + "WHERE ms.code = ?",
    "banquet milestone",
    "milestone_not_found",
    _milestone_dict,
)


def list_vendors(conn: sqlite3.Connection, *, booking_code: str) -> list[dict[str, object]]:
    """Every vendor coordinated for one booking, by kind then id."""
    booking = get_booking(conn, booking_code)
    rows = conn.execute(
        "SELECT v.*, b.code AS booking_code FROM banquet_vendors v "
        "JOIN banquet_bookings b ON b.id = v.booking_id "
        "WHERE v.booking_id = ? ORDER BY v.kind, v.id",
        (records.record_id(booking),),
    ).fetchall()
    return [records.row_dict(row, _VENDOR_FIELDS) for row in rows]


def add_vendor(
    store: Store,
    actor: str,
    *,
    booking_code: str,
    kind: str,
    name: str,
    fee_cents: int,
    status: str = "booked",
    contact: str = "",
    notes: str = "",
) -> dict[str, object]:
    """Coordinate one vendor for a live booking at an exact fee."""
    clean_kind = validation.require_choice(kind, "kind", VENDOR_KINDS)
    clean_status = validation.require_choice(status, "status", VENDOR_STATUSES)
    fee = validation.require_int(fee_cents, "fee_cents", minimum=0, maximum=MAX_VENDOR_FEE_CENTS)
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        require_live_booking(booking, "take vendors")
        stamp = timeutil.now_stamp()
        vendor_id = store.insert_audited(
            actor,
            "create",
            "banquet_vendor",
            "INSERT INTO banquet_vendors(booking_id, kind, name, contact, "
            "fee_cents, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(booking),
                clean_kind,
                clean_name(name),
                validation.optional_text(contact, "contact", max_length=120),
                fee,
                clean_status,
                clean_notes(notes),
                stamp,
                stamp,
            ),
            {"booking_code": booking["code"], "kind": clean_kind, "fee_cents": fee},
        )
    settled = get_booking(store.conn, booking_code)
    return {
        "id": vendor_id,
        "booking_code": booking_code,
        "kind": clean_kind,
        "name": clean_name(name),
        "fee_cents": fee,
        "status": clean_status,
        "vendors_count": settled["vendors_count"],
        "vendor_fees_cents": settled["vendor_fees_cents"],
    }


def list_milestones(conn: sqlite3.Connection, *, booking_code: str) -> list[dict[str, object]]:
    """The timeline for one booking, by due date then code."""
    booking = get_booking(conn, booking_code)
    rows = conn.execute(
        _MILESTONE_SELECT + "WHERE ms.booking_id = ? ORDER BY ms.due_on, ms.code",
        (records.record_id(booking),),
    ).fetchall()
    return [_milestone_dict(row) for row in rows]


def add_milestone(
    store: Store,
    actor: str,
    *,
    code: str,
    booking_code: str,
    kind: str,
    title: str,
    due_on: str,
    notes: str = "",
) -> dict[str, object]:
    """Put one dated step on a live booking's timeline.

    A milestone due after the event day coordinates nothing,
    so it refuses; the event day itself (a rehearsal the
    morning of, a final payment at the door) is allowed.
    """
    clean_code = validation.require_code(code, "milestone code")
    clean_kind = validation.require_choice(kind, "kind", MILESTONE_KINDS)
    due_date = timeutil.parse_date(due_on, "due_on")
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        require_live_booking(booking, "take milestones")
        event_date = timeutil.parse_stored_datetime(str(booking["starts_at"])).date()
        if due_date > event_date:
            raise ConflictError(
                f"milestone due {timeutil.format_date(due_date)} is after "
                f"the {timeutil.format_date(event_date)} event",
                code="milestone_after_event",
            )
        register(
            store,
            actor,
            "milestone",
            clean_code,
            sql=(
                "INSERT INTO banquet_milestones(code, booking_id, kind, title, "
                "due_on, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(booking),
                clean_kind,
                clean_name(title, "title"),
                timeutil.format_date(due_date),
                clean_notes(notes),
            ),
        )
    milestone = get_milestone(store.conn, clean_code)
    milestone["days_before_event"] = (event_date - due_date).days
    return milestone


def complete_milestone(
    store: Store,
    actor: str,
    milestone_code: str,
    *,
    at: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Record a timeline step done, exactly when, audited.

    Completing twice refuses: the first recorded moment is the
    history the coordinator answers to, never overwritten.
    """
    completed_at = moment(at, "at")
    with store.write_transaction():
        milestone = get_milestone(store.conn, milestone_code)
        if milestone["completed_at"] is not None:
            raise ConflictError(
                f"milestone {milestone['code']} already completed "
                f"at {milestone['completed_at']}",
                code="milestone_already_completed",
            )
        updates: dict[str, object] = {
            "completed_at": timeutil.format_datetime(completed_at),
        }
        if notes is not None:
            updates["notes"] = clean_notes(notes)
        assignments = ", ".join(f"{key} = ?" for key in updates)
        store.execute_audited(
            actor,
            "update",
            "banquet_milestone",
            records.record_id(milestone),
            f"UPDATE banquet_milestones SET {assignments}, updated_at = ? WHERE id = ?",
            (*updates.values(), timeutil.now_stamp(), records.record_id(milestone)),
            {
                "code": milestone["code"],
                "booking_code": milestone["booking_code"],
                "completed_at": updates["completed_at"],
            },
        )
    settled = get_milestone(store.conn, milestone_code)
    due_date = timeutil.parse_stored_date(str(settled["due_on"]))
    settled["days_late"] = max(0, (completed_at.date() - due_date).days)
    return settled
