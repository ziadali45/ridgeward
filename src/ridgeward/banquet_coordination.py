"""Banquet coordination: timeline milestones.

Vendors live in ``banquet_vendors``. Milestones are the
timeline: contract,
deposit, final menu, headcount, seating, vendor final,
rehearsal, final payment, each due on an exact date and
completed only by recording when. An incomplete milestone past
its due date on a live booking is attention in every report.
"""

from __future__ import annotations

from sqlite3 import Connection, Row

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.banquet_booking_changes import require_live_booking
from ridgeward.banquet_bookings import get_booking
from ridgeward.banquet_common import register
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.vocab_banquet import MILESTONE_KINDS

_MILESTONE_SELECT = (
    "SELECT ms.*, b.code AS booking_code, b.client_name AS client_name, "
    "b.status AS booking_status, c.code AS coordinator_code "
    "FROM banquet_milestones ms "
    "JOIN banquet_bookings b ON b.id = ms.booking_id "
    "LEFT JOIN banquet_coordinators c ON c.id = b.coordinator_id "
)
_MILESTONE_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code booking_code client_name booking_status coordinator_code "
    "kind title due_on completed_at notes"
)


def _milestone_dict(row: Row) -> dict[str, object]:
    milestone = records.row_dict(row, _MILESTONE_FIELDS)
    milestone["completed"] = milestone["completed_at"] is not None
    return milestone


get_milestone = dc.mapped_getter(
    _MILESTONE_SELECT + "WHERE ms.code = ?",
    "banquet milestone",
    "milestone_not_found",
    _milestone_dict,
)


def list_milestones(conn: Connection, *, booking_code: str) -> list[dict[str, object]]:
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
            columns="code booking_id kind title due_on notes",
            values=(
                clean_code,
                records.record_id(booking),
                clean_kind,
                dc.clean_name(title, "title"),
                timeutil.format_date(due_date),
                dc.clean_notes(notes),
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
    completed_at = dc.moment(at, "at")
    with store.write_transaction():
        milestone = get_milestone(store.conn, milestone_code)
        if milestone["completed_at"] is not None:
            raise ConflictError(
                f"milestone {milestone['code']} already completed at {milestone['completed_at']}",
                code="milestone_already_completed",
            )
        updates: dict[str, object] = {"completed_at": timeutil.format_datetime(completed_at)}
        if notes is not None:
            updates["notes"] = dc.clean_notes(notes)
        dc.audited_update(
            store,
            actor,
            table="banquet_milestones",
            entity="banquet_milestone",
            record=milestone,
            updates=updates,
            detail={
                "code": milestone["code"],
                "booking_code": milestone["booking_code"],
                "completed_at": updates["completed_at"],
            },
        )
    settled = get_milestone(store.conn, milestone_code)
    due_date = timeutil.parse_stored_date(str(settled["due_on"]))
    settled["days_late"] = max(0, (completed_at.date() - due_date).days)
    return settled
